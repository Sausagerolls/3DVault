"""Background worker: file processing queue, inbox watcher, trash purge, library rescan."""

import logging
import os
import shutil
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

from .config import settings
from .db import create_schema, init_engine, session_scope
from . import storage
from .library import SIDECAR, file_path, purge_files, read_sidecar, thumb_path
from .models import File, Job, Model, Setting, UploadBatch, User, utcnow
from .seed import seed_defaults

log = logging.getLogger("vault.worker")
FILE_TIMEOUT = int(os.environ.get("VAULT_FILE_TIMEOUT", "900"))
DUPLICATES_DIR = "_duplicates"


def claim_job() -> tuple[int, str, dict] | None:
    with session_scope() as db:
        job = db.query(Job).filter(Job.status == "queued").order_by(Job.id).first()
        if job is None:
            return None
        job.status = "running"
        job.attempts += 1
        return job.id, job.kind, dict(job.payload)


def finish_job(job_id: int, error: str = "") -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is None:
            return
        job.status = "error" if error else "done"
        job.error = error[:4000]
        job.finished_at = utcnow()


def requeue_job(job_id: int) -> None:
    """Put a job back to run later: it needed the library while its drive was unplugged or
    the library was being moved."""
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is not None:
            job.status = "queued"
            job.attempts = max(0, job.attempts - 1)


def run_job(kind: str, payload: dict) -> None:
    from . import services

    if kind == "process_file":
        fid = payload["file_id"]
        storage.require_library(write=True)
        try:
            subprocess.run(
                [sys.executable, "-m", "app.tasks", "process_file", str(fid)],
                check=True,
                timeout=FILE_TIMEOUT,
                capture_output=True,
                cwd=Path(__file__).parent.parent,
            )
            err = ""
        except subprocess.TimeoutExpired:
            err = f"Processing timed out after {FILE_TIMEOUT}s"
        except subprocess.CalledProcessError as e:
            # The drive went away while it ran: try again once it's back, rather than mark the file broken.
            if b"LibraryOffline" in (e.stderr or b""):
                raise storage.LibraryOffline(storage.offline_message()) from e
            if e.returncode in (-9, 137):
                err = "Ran out of memory building the 3D preview"
            else:
                last = (e.stderr or b"").decode(errors="replace").strip().splitlines()[-1:]
                err = f"Processing failed: {last[0] if last else f'exit code {e.returncode}'}"
        with session_scope() as db:
            f = db.get(File, fid)
            if f is None:
                return
            if err:
                f.status, f.error = "error", err
                # Embedded slicer/G-code thumbnails are cheap to extract, so still give it a cover.
                if not f.has_thumb:
                    try:
                        from .formats import embedded_thumbnail
                        from .mesh import image_thumbnail

                        data = embedded_thumbnail(file_path(f))
                        if data:
                            image_thumbnail(data, thumb_path(f.id))
                            f.has_thumb = True
                            f.status = "ready"
                    except Exception:
                        pass
            services.refresh_model(db, f.model)
        if err:
            raise RuntimeError(err)
    elif kind == "import_url":
        from .urlmeta import fetch

        with session_scope() as db:
            model = db.get(Model, payload["model_id"])
            token = (db.get(Setting, "thingiverse_token") or Setting(value="")).value
            if model is None:
                return
            meta = fetch(payload["url"], token)
            services.apply_url_meta(db, model, meta, overwrite=payload.get("overwrite", False))
    elif kind == "apply_rules":
        with session_scope() as db:
            q = db.query(Model).filter(Model.deleted_at.is_(None))
            if payload.get("untriaged_only", True):
                q = q.filter(Model.untriaged.is_(True))
            for model in q:
                services.apply_rules(db, model)
                services.refresh_model(db, model)
    elif kind == "rescan":
        rescan_library()
    elif kind == "slice":
        run_slice(payload["slice_id"])
    else:
        raise ValueError(f"Unknown job kind {kind}")


def run_slice(slice_id: int) -> None:
    """Slice with OrcaSlicer and add the .gcode.3mf to the model, named after printer and process."""
    import tempfile

    from . import prepare, services, slicer
    from .models import Machine, SliceTask, User

    with session_scope() as db:
        t = db.get(SliceTask, slice_id)
        if t is None or t.state != "queued":
            return
        files = [db.get(File, i) for i in t.file_ids]
        if any(f is None for f in files):
            t.state, t.error, t.finished_at = "failed", "A file was deleted before slicing", utcnow()
            return
        t.state, t.started_at = "slicing", utcnow()
        inputs = [file_path(f) for f in files]
        paths = {f.id: file_path(f) for f in files}
        machine = db.get(Machine, t.machine_id) if t.machine_id else None
        args = (t.printer_profile, t.process_profile, list(t.filament_profiles), dict(t.overrides))
        label = " - ".join(x for x in (machine.name if machine else t.printer_profile, t.process_profile.split(" @")[0]) if x)
    out = Path(tempfile.mkstemp(dir=settings.staging_dir, suffix=".gcode.3mf")[1])
    layout = args[3].pop("layout", None)
    project = Path(tempfile.mkstemp(dir=settings.staging_dir, suffix=".3mf")[1]) if layout else None
    try:
        if layout:
            # Placed and painted in the 3D editor.
            placed = []
            for item in layout:
                full, light = prepare.object_paths(paths[item["file_id"]], item["file_id"], int(item.get("object") or 0))
                placed.append({**item, "path": full, "light": light})
            prepare.write_project(placed, project)
            slicer.slice_files([project], *args, out, arrange=False)
        else:
            slicer.slice_files(inputs, *args, out)
    except Exception as e:
        out.unlink(missing_ok=True)
        with session_scope() as db:
            t = db.get(SliceTask, slice_id)
            t.state, t.error, t.finished_at = "failed", str(e)[:2000], utcnow()
        log.warning("slice %s failed: %s", slice_id, e)
        return
    finally:
        if project:
            project.unlink(missing_ok=True)
    with session_scope() as db:
        t = db.get(SliceTask, slice_id)
        model = db.get(Model, t.model_id)
        user = db.get(User, t.user_id) if t.user_id else None
        if model is None or model.deleted_at is not None:
            out.unlink(missing_ok=True)
            t.state, t.error, t.finished_at = "failed", "The model was deleted while slicing", utcnow()
            return
        base = files[0].rel_path.rsplit("/", 1)[-1].rsplit(".", 1)[0] if len(t.file_ids) == 1 else model.name
        f = services.add_file(db, model, out, f"sliced/{base} - {label}.gcode.3mf", user)
        services.refresh_model(db, model)
        t.state, t.output_file_id, t.finished_at = "done", f.id, utcnow()
    log.info("slice %s done", slice_id)


# ---------------------------------------------------------------- periodic


def rescan_library() -> None:
    """Sync DB with disk: new folders become models, new/removed files are indexed."""
    from . import services

    from .storage import require_library

    require_library(write=True)
    with session_scope() as db:
        by_slug = {m.slug: m for m in db.query(Model).filter(Model.deleted_at.is_(None))}
        for d in sorted(settings.library_dir.iterdir()):
            if not d.is_dir() or d.name.startswith("."):
                continue
            model = by_slug.get(d.name)
            if model is None:
                side = read_sidecar(d)
                model = Model(name=side.get("name") or d.name, slug=d.name)
                db.add(model)
                db.flush()
                for field in ("description", "source_url", "author", "license", "print_notes"):
                    if side.get(field):
                        setattr(model, field, side[field])
                if side.get("category"):
                    cat = services.get_or_create_category_path(db, side["category"])
                    model.category_id = cat.id if cat else None
                    model.untriaged = False
                model.tags = services.get_or_create_tags(db, side.get("tags") or [])
                if side.get("print_upload"):
                    model.print_upload, model.untriaged = True, False
            known = {f.rel_path: f for f in model.files}
            on_disk = set()
            for p in d.rglob("*"):
                if p.is_file() and p.name != SIDECAR and not p.name.startswith("."):
                    rel = p.relative_to(d).as_posix()
                    on_disk.add(rel)
                    if rel not in known:
                        services.register_in_place(db, model, rel)
            for rel, f in known.items():
                if rel not in on_disk:
                    db.delete(f)
            db.flush()
            db.refresh(model)
            services.refresh_model(db, model)


def purge_trash() -> None:
    cutoff = utcnow() - timedelta(days=settings.trash_days)
    with session_scope() as db:
        for model in db.query(Model).filter(Model.deleted_at.isnot(None), Model.deleted_at < cutoff):
            purge_files(model)
            db.delete(model)
        stale = utcnow() - timedelta(days=2)
        for batch in db.query(UploadBatch).filter(UploadBatch.created_at < stale):
            shutil.rmtree(settings.staging_dir / batch.id, ignore_errors=True)
            db.delete(batch)
        db.query(Job).filter(Job.status == "done", Job.finished_at < utcnow() - timedelta(days=1)).delete()


_inbox_seen: dict[str, tuple[int, float]] = {}


def _tree_signature(p: Path) -> tuple[int, float]:
    if p.is_file():
        st = p.stat()
        return st.st_size, st.st_mtime
    total, newest = 0, 0.0
    for c in p.rglob("*"):
        if c.is_file():
            st = c.stat()
            total += st.st_size
            newest = max(newest, st.st_mtime)
    return total, newest


def scan_inbox() -> None:
    """Import top-level inbox entries once they have stopped changing between two polls."""
    from .importer import commit_batch, new_batch, propose_groups, stage_file

    inbox = settings.inbox_dir
    if not inbox.is_dir():
        return
    ready = []
    for entry in sorted(inbox.iterdir()):
        if entry.name.startswith((".", "@", "_")):  # hidden, Synology @eaDir, _duplicates
            continue
        sig = _tree_signature(entry)
        if sig[0] == 0:
            continue
        if _inbox_seen.get(entry.name) == sig and time.time() - sig[1] > 20:
            ready.append(entry)
        else:
            _inbox_seen[entry.name] = sig
    if not ready:
        return
    with session_scope() as db:
        owner = db.query(User).filter(User.role == "admin").order_by(User.id).first()
        if owner is None:
            return
        batch = new_batch(db, owner, source="inbox")
        for entry in ready:
            files = [entry] if entry.is_file() else sorted(c for c in entry.rglob("*") if c.is_file())
            for f in files:
                rel = f.relative_to(inbox).as_posix()
                tmp = settings.staging_dir / batch.id / f".in-{os.urandom(6).hex()}"
                shutil.move(str(f), tmp)
                stage_file(db, batch, tmp, rel)
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            _inbox_seen.pop(entry.name, None)
        # Exact duplicates of files already in the library are set aside, never deleted.
        dups = {e["id"]: e for e in batch.files if e.get("dup_model_id")}
        for e in dups.values():
            dest = inbox / DUPLICATES_DIR / e["path"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(settings.staging_dir / batch.id / e["id"]), dest)
        groups = propose_groups([e for e in batch.files if e["id"] not in dups])
        created = commit_batch(db, batch, groups, owner)
        log.info("Inbox imported %d model(s), %d duplicate file(s) moved to %s", len(created), len(dups), DUPLICATES_DIR)


def fix_plate_thumbnails() -> None:
    """Once: sliced 3MFs used to show plate 1's picture whichever plate they were sliced for.
    Take the picture of the sliced plate again for those sliced for another plate."""
    import re
    import zipfile

    from .formats import embedded_thumbnail
    from .mesh import image_thumbnail

    key = "fixed_plate_thumbnails"
    with session_scope() as db:
        if db.get(Setting, key) is not None:
            return
        files = db.query(File).filter(File.ext == "3mf", File.has_thumb.is_(True)).all()
        fixed = 0
        for f in files:
            path = file_path(f)
            try:
                with zipfile.ZipFile(path) as z:
                    plates = sorted(
                        int(m.group(1)) for n in z.namelist()
                        if (m := re.fullmatch(r"metadata/plate_(\d+)\.gcode", n.lower().lstrip("/")))
                    )
                if not plates or plates[0] == 1:
                    continue
                data = embedded_thumbnail(path)
                if data:
                    image_thumbnail(data, thumb_path(f.id))
                    fixed += 1
            except Exception as e:
                log.warning("couldn't redo the picture of file %s: %s", f.id, e)
        db.add(Setting(key=key, value="1"))
        log.info("Took the sliced plate's picture again for %d file(s)", fixed)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s worker %(levelname)s %(message)s")
    try:
        os.nice(10)
    except OSError:
        pass
    init_engine()
    create_schema()
    seed_defaults()
    if storage.online():
        try:
            fix_plate_thumbnails()
        except Exception:
            log.exception("Fixing plate pictures failed")
    with session_scope() as db:
        db.query(Job).filter(Job.status == "running").update({"status": "queued"})
    last_inbox = last_purge = 0.0
    log.info("Worker started")
    while True:
        # While the library's drive is unplugged, or the library is being moved, nothing is
        # imported, purged or processed. Queued jobs wait.
        if not storage.online() or storage.moving():
            time.sleep(5)
            continue
        now = time.time()
        if now - last_inbox > settings.inbox_poll_seconds:
            last_inbox = now
            try:
                scan_inbox()
            except Exception:
                log.exception("Inbox scan failed")
        if now - last_purge > 3600:
            last_purge = now
            try:
                purge_trash()
            except Exception:
                log.exception("Trash purge failed")
        job = claim_job()
        if job is None:
            time.sleep(2)
            continue
        job_id, kind, payload = job
        try:
            run_job(kind, payload)
            finish_job(job_id)
        except storage.LibraryOffline:
            requeue_job(job_id)
            log.info("Job %s %s waits: the library can't be changed right now", job_id, kind)
        except Exception as e:
            log.warning("Job %s %s failed: %s", job_id, kind, e)
            finish_job(job_id, str(e))


if __name__ == "__main__":
    main()

"""Print manager: keeps a driver per printer, tracks live status and runs the per-printer queue.

Runs inside the API process on background threads, because API calls such as pause and
camera snapshots need the same live connections.
"""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import homeassistant, nightmode, notify, platecycler, spools, storage
from .db import session_scope
from .drivers import DRIVERS, Driver, DriverError, MachineConfig, PrintRequest, Status
from .library import file_path
from .models import File, Machine, PrintJob, UserModel, utcnow
from .secretbox import unseal

log = logging.getLogger("vault.print")

POLL_SECONDS = 2.0
ACTIVE = ("uploading", "printing", "paused")
ENDED = ("finished", "failed", "cancelled")


# Waiting jobs in the order they print.
QUEUE_ORDER = (PrintJob.position.is_(None), PrintJob.position, PrintJob.id)


class PrintManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._drivers: dict[int, tuple[Driver, tuple]] = {}
        self._status: dict[int, Status] = {}
        self._sending: set[int] = set()
        # Jobs the printer has been seen running. Until then an idle or finished printer is the
        # state before our job started, not the end of it.
        self._seen: set[int] = set()
        self._wake = threading.Event()
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="printer")
        self._thread: threading.Thread | None = None

    # ---------------------------------------------------------------- lifecycle

    def start(self) -> None:
        if self._thread:
            return
        with session_scope() as db:
            self._seen.update(j.id for j in db.query(PrintJob).filter(PrintJob.state.in_(("printing", "paused"))))
            # An upload interrupted by a restart never reached the printer.
            for j in db.query(PrintJob).filter(PrintJob.state == "uploading"):
                j.state, j.error, j.finished_at = "failed", "Server restarted while sending the file", utcnow()
        self._thread = threading.Thread(target=self._run, name="print-manager", daemon=True)
        self._thread.start()

    def wake(self) -> None:
        """Run the loop now, for example after a job is queued or the bed is cleared."""
        self._wake.set()

    def _run(self) -> None:
        while True:
            try:
                self._cycle()
            except Exception:
                log.exception("print manager cycle failed")
            self._wake.wait(POLL_SECONDS)
            self._wake.clear()

    # ---------------------------------------------------------------- drivers

    def _sync_drivers(self, machines: list[Machine]) -> None:
        wanted = {}
        for m in machines:
            if m.enabled and m.kind in DRIVERS:
                wanted[m.id] = (m.kind, m.host, m.serial, m.secret, m.name)
        with self._lock:
            for mid in list(self._drivers):
                if self._drivers[mid][1] != wanted.get(mid):
                    driver = self._drivers.pop(mid)[0]
                    self._status.pop(mid, None)
                    self._pool.submit(driver.stop)
            for mid, sig in wanted.items():
                if mid in self._drivers:
                    continue
                kind, host, serial, secret, name = sig
                driver = DRIVERS[kind](MachineConfig(mid, name, kind, host, serial, unseal(secret)))
                self._drivers[mid] = (driver, sig)
                self._pool.submit(self._start_driver, mid, driver)

    def _start_driver(self, mid: int, driver: Driver) -> None:
        try:
            driver.start()
        except Exception as e:
            log.warning("printer %s failed to connect: %s", mid, e)

    def driver(self, machine_id: int) -> Driver:
        with self._lock:
            entry = self._drivers.get(machine_id)
        if entry is None:
            raise DriverError("Printer is disabled or not connected yet")
        return entry[0]

    def status(self, machine_id: int) -> Status:
        with self._lock:
            s = self._status.get(machine_id)
            connected = machine_id in self._drivers
        if s is None:
            return Status(state="offline", message="Connecting…" if connected else "Disabled")
        return s

    def _poll(self, mid: int, driver: Driver) -> None:
        try:
            s = driver.status()
        except Exception as e:
            s = Status(state="offline", message=str(e) or e.__class__.__name__)
        with self._lock:
            if mid not in self._drivers or self._drivers[mid][0] is not driver:
                return
            before = self._status.get(mid)
            self._status[mid] = s
        # Kept in the log, so what a printer reported can be looked at after the fact.
        new = [a for a in s.alerts if a["code"] not in {b["code"] for b in (before.alerts if before else [])}]
        for a in new:
            log.warning("printer %s (%s) reports %s %s: %s", mid, s.state, a["severity"], a["code"], a["text"] or "no description")
        if before is None or before.state != s.state:
            log.info("printer %s is %s", mid, s.state)
        if s.state != "offline" and (before is None or before.state == "offline" or before.ams_trays != s.ams_trays):
            log.info("printer %s AMS slots: %s", mid, ", ".join(map(str, s.ams_trays)) if s.ams_trays else "none reported")
        if before and before.message != s.message and s.message:
            log.info("printer %s (%s): %s", mid, s.state, s.message)

    # ---------------------------------------------------------------- loop

    def _cycle(self) -> None:
        with session_scope() as db:
            machines = db.query(Machine).all()
            self._sync_drivers(machines)
        with self._lock:
            drivers = {mid: d for mid, (d, _) in self._drivers.items()}
        futures = [self._pool.submit(self._poll, mid, d) for mid, d in drivers.items()]
        for f in futures:
            try:
                f.result(timeout=15)
            except Exception:
                pass
        with session_scope() as db:
            for m in db.query(Machine).filter(Machine.enabled.is_(True)):
                if m.id in drivers:
                    self._reconcile(db, m, self.status(m.id))
                    if m.night_mode or m.night_job is not None:
                        running = (
                            db.query(PrintJob)
                            .filter(PrintJob.machine_id == m.id, PrintJob.state.in_(("printing", "paused")))
                            .order_by(PrintJob.id)
                            .first()
                        )
                        try:
                            nightmode.apply(m, self.status(m.id), running, drivers[m.id])
                        except Exception:
                            log.exception("night mode failed on printer %s", m.id)
        with session_scope() as db:
            homeassistant.run_auto_off(db, self._nozzle)

    def _nozzle(self, machine_id: int) -> float | None:
        s = self.status(machine_id)
        return s.nozzle.temp if s.state != "offline" else None

    def _reconcile(self, db, machine: Machine, s: Status) -> None:
        active = (
            db.query(PrintJob)
            .filter(PrintJob.machine_id == machine.id, PrintJob.state.in_(ACTIVE))
            .order_by(PrintJob.id)
            .first()
        )
        if active and active.state in ("printing", "paused"):
            if s.state in ("preparing", "printing", "paused"):
                self._seen.add(active.id)
                was = active.state
                active.state = "paused" if s.state == "paused" else "printing"
                if active.state == "paused" and was != "paused":
                    notify.job_event(active, "paused", _reason(s))
                active.progress = s.progress
                active.layer, active.total_layers, active.remaining_s = s.layer, s.total_layers, s.remaining_s
            elif active.id in self._seen and s.state in ("finished", "failed", "idle"):
                outcome = {"finished": "finished", "failed": "failed"}.get(s.state, "cancelled")
                if outcome == "finished":
                    active.progress = 100
                self.end_job(db, active, outcome, s.message if outcome == "failed" else "")
            return
        if active is None and s.state in ("preparing", "printing", "paused"):
            with self._lock:
                if machine.id in self._sending:
                    return
            self._adopt(db, machine, s)
            return
        # A printer stays "failed" after a failed or cancelled print until it starts another,
        # so once the bed is cleared that counts as ready too.
        # Waiting to be switched off after its print: nothing more is started.
        if active is None and machine.power_off_after:
            return
        if (active is None and machine.needs_clear and machine.swap_pending and machine.plate_cycler
                and machine.cycler_left > 0 and s.state in ("idle", "finished")):
            self._start_swap(db, machine)
            return
        if active is None and not machine.needs_clear and s.state in ("idle", "finished", "failed"):
            # Queued prints wait while the library's drive is unplugged.
            if not storage.online():
                return
            with self._lock:
                if machine.id in self._sending:
                    return
            nxt = (
                db.query(PrintJob)
                .filter(PrintJob.machine_id == machine.id, PrintJob.state == "queued")
                .order_by(*QUEUE_ORDER)
                .first()
            )
            if nxt:
                nxt.state, nxt.started_at, nxt.error = "uploading", utcnow(), ""
                db.flush()
                with self._lock:
                    self._sending.add(machine.id)
                self._pool.submit(self._send, machine.id, nxt.id)

    def _start_swap(self, db, machine: Machine) -> None:
        """Swap the used plate for a fresh one, once the next print is waiting."""
        with self._lock:
            if machine.id in self._sending:
                return
        waiting = db.query(PrintJob).filter(PrintJob.machine_id == machine.id, PrintJob.state == "queued").first()
        if waiting is None:
            return
        job = PrintJob(
            machine_id=machine.id, model_name="Plate swap", file_name="", plate=1,
            options={"plate_swap_job": True}, state="uploading", started_at=utcnow(),
        )
        job.machine = machine
        db.add(job)
        db.flush()
        with self._lock:
            self._sending.add(machine.id)
        log.info("swapping the plate on printer %s before the next print (job %s)", machine.id, job.id)
        self._pool.submit(self._send, machine.id, job.id)

    def _adopt(self, db, machine: Machine, s: Status) -> None:
        """Record a print started outside 3DVault (on the printer, in a slicer or a phone app)
        as a job, so it shows progress and history and sends alerts like any other print."""
        name = Path(s.file).name if s.file else ""
        f = None
        if name:
            # The printer keeps the uploaded file name, so match it to a library file if there is one.
            base = name[: -len(".gcode.3mf")] if name.endswith(".gcode.3mf") else Path(name).stem
            for cand in db.query(File).filter(File.rel_path.like(f"%{base}%")).limit(50):
                if Path(cand.rel_path).name == name or remote_name(cand.rel_path) == name:
                    f = cand
                    break
        job = PrintJob(
            machine_id=machine.id,
            model_id=f.model_id if f else None,
            file_id=f.id if f else None,
            model_name=f.model.name if f else _display_name(name) or "Print",
            file_name=f.rel_path if f else name,
            options={"external": True},
            state="paused" if s.state == "paused" else "printing",
            progress=s.progress,
            layer=s.layer, total_layers=s.total_layers, remaining_s=s.remaining_s,
            started_at=utcnow(),
        )
        job.machine = machine
        db.add(job)
        db.flush()
        self._seen.add(job.id)
        log.info("recorded print %s started outside 3DVault on printer %s as job %s", name, machine.id, job.id)
        notify.job_event(job, "started")
        if f is None:
            # Its file gives the filament it uses: fetch it from the printer, in the background
            # as a long print's file can take minutes to copy.
            threading.Thread(target=self._fetch_external, args=(machine.id, job.id), daemon=True).start()

    def _fetch_external(self, machine_id: int, job_id: int) -> None:
        """Copy the file of a print started outside 3DVault from the printer into Print Uploads,
        and attach it to the job, so the job's filament, picture and layers are known."""
        import tempfile

        from .api_print import _file_print_info
        from .api_printhost import _store
        from .config import settings
        from .models import User

        try:
            driver = self.driver(machine_id)
            tmp_dir = Path(tempfile.mkdtemp(dir=settings.staging_dir))
            try:
                path = driver.fetch_current_file(tmp_dir)
                if path is None:
                    return
                with session_scope() as db:
                    job = db.get(PrintJob, job_id)
                    if job is None or job.file_id is not None:
                        return
                    user = job.user or db.query(User).filter(User.role == "admin").order_by(User.id).first()
                    if user is None:
                        return
                    name = path.name
                    stem = name[: -len(".gcode.3mf")] if name.lower().endswith(".gcode.3mf") else Path(name).stem
                    f = _store(db, path, name, stem, user)
                    plates = _file_print_info(db, f).get("plates") or []
                    job.file_id, job.model_id, job.file_name = f.id, f.model_id, f.rel_path
                    if plates:
                        job.plate = plates[0]["index"]
                    mapping = _guess_ams_mapping(plates[0] if plates else {}, self.status(machine_id))
                    if mapping:
                        job.options = {**(job.options or {}), "ams_mapping": mapping}
                    machine = db.get(Machine, machine_id)
                    if machine is not None and job.state in ("finished", "failed", "cancelled") and not job.filament_g:
                        # It ended before the file arrived: count its filament now.
                        job.options = {k: v for k, v in (job.options or {}).items() if not k.startswith("spool_from")}
                        spools.use_filament(db, machine, job, job.state)
                    log.info("fetched %s from printer %s for job %s", name, machine_id, job_id)
            finally:
                import shutil

                shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception as e:
            log.warning("couldn't fetch the file of job %s from printer %s: %s", job_id, machine_id, e)

    def end_job(self, db, job: PrintJob, outcome: str, error: str = "") -> None:
        job.state, job.finished_at, job.error = outcome, utcnow(), error
        if outcome in ("finished", "failed"):
            job.remaining_s = 0
        self._seen.discard(job.id)
        machine = db.get(Machine, job.machine_id)
        if (job.options or {}).get("plate_swap_job"):
            if machine:
                machine.swap_pending = False
                if outcome == "finished":
                    # A fresh plate is on the bed, so the queue carries on.
                    machine.needs_clear = False
                    machine.cycler_left = max(0, machine.cycler_left - 1)
            log.info("plate swap job %s on printer %s %s", job.id, job.machine_id, outcome)
            if outcome == "failed":
                notify.job_event(job, outcome)
            return
        if machine:
            spools.use_filament(db, machine, job, outcome)
        if machine and outcome in ("finished", "failed", "cancelled") and job.started_at:
            machine.needs_clear = True
            # Only a finished print is swapped away; a failed one may have left a mess to check.
            machine.swap_pending = outcome == "finished" and machine.plate_cycler
            homeassistant.print_ended(db, machine)
        # A finished or failed print sets the sender's print status on the model.
        if outcome in ("finished", "failed") and job.user_id and job.model_id:
            um = db.get(UserModel, (job.user_id, job.model_id))
            if um is None:
                um = UserModel(user_id=job.user_id, model_id=job.model_id)
                db.add(um)
            um.status = "printed" if outcome == "finished" else "failed"
        log.info("print job %s on printer %s %s", job.id, job.machine_id, outcome)
        if job.started_at and outcome in ("finished", "failed"):
            notify.job_event(job, outcome)

    def _send(self, machine_id: int, job_id: int) -> None:
        error = ""
        swap_file: Path | None = None
        is_swap = False
        try:
            with session_scope() as db:
                job = db.get(PrintJob, job_id)
                is_swap = bool(job and (job.options or {}).get("plate_swap_job"))
                if is_swap:
                    machine = db.get(Machine, machine_id)
                    driver_cls = DRIVERS.get(machine.kind) if machine else None
                    try:
                        swap_file, name = platecycler.swap_file(
                            machine.cycler_gcode, machine.cycler_cool_minutes, set(driver_cls.formats) if driver_cls else set())
                    except platecycler.CyclerError as e:
                        raise DriverError(str(e)) from e
                    # Nothing that probes or calibrates: there's a finished print on the bed.
                    req = PrintRequest(path=swap_file, remote_name=name, plate=1, ams_mapping=[], options={
                        "bed_levelling": False, "timelapse": False, "flow_cali": False, "vibration_cali": False})
                else:
                    f = db.get(File, job.file_id) if job and job.file_id else None
                    if f is None:
                        raise DriverError("The file was deleted")
                    req = PrintRequest(
                        path=file_path(f),
                        remote_name=remote_name(f.rel_path),
                        plate=job.plate,
                        ams_mapping=list(job.options.get("ams_mapping") or []),
                        options=dict(job.options),
                    )
            self.driver(machine_id).send(req)
        except DriverError as e:
            error = str(e)
        except Exception as e:
            log.exception("sending job %s failed", job_id)
            error = f"Could not send to the printer: {e}"
        finally:
            with self._lock:
                self._sending.discard(machine_id)
            if swap_file:
                swap_file.unlink(missing_ok=True)
        with session_scope() as db:
            job = db.get(PrintJob, job_id)
            if job is None or job.state != "uploading":
                return
            if error:
                job.state, job.error, job.finished_at = "failed", error, utcnow()
                job.started_at = None  # never reached the bed, so it doesn't need clearing
                if is_swap:
                    # Don't keep trying: the bed still needs someone to look at it.
                    machine = db.get(Machine, machine_id)
                    if machine:
                        machine.swap_pending = False
                    notify.job_event(job, "failed")
            else:
                job.state = "printing"
                if not is_swap:
                    notify.job_event(job, "started")
        self.wake()


def _reason(s: Status) -> str:
    """What the printer says is wrong: its most serious alert, or its message."""
    for severity in ("error", "warning"):
        for a in s.alerts:
            if a.get("severity") == severity:
                return a["text"] or f"Printer code {a['code']}."
    return s.message


def _guess_ams_mapping(plate: dict, status: Status) -> list[int]:
    """For a print started outside 3DVault, which AMS slot each of its filaments probably came
    from: the one slot loaded with the same material and colour. -1 where that isn't clear."""
    trays = [a for a in status.ams if a.type]
    if not trays:
        return []
    mapping: list[int] = []
    for fil in sorted(plate.get("filaments") or [], key=lambda x: int(x.get("id") or 0)):
        k = int(fil.get("id") or 0)
        if k < 1:
            continue
        while len(mapping) < k:
            mapping.append(-1)
        colour = str(fil.get("color") or "").lstrip("#").upper()[:6]
        kind = spools.base_material(str(fil.get("type") or ""))
        same = [a for a in trays if spools.base_material(a.type) == kind and a.color.lstrip("#").upper()[:6] == colour]
        if len(same) == 1:
            mapping[k - 1] = same[0].unit * 4 + same[0].slot
    return mapping if any(t >= 0 for t in mapping) else []


def _display_name(file_name: str) -> str:
    """A readable title from a printer file name like "Benchy.stl.gcode.3mf"."""
    n = file_name
    for ext in (".3mf", ".gcode", ".stl", ".step", ".stp", ".obj"):
        if n.lower().endswith(ext):
            n = n[: -len(ext)]
    return n.replace("_", " ").strip()


def remote_name(rel_path: str) -> str:
    """File name to store on the printer: the base name with characters printers dislike removed."""
    name = Path(rel_path).name
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
    return safe or "print.gcode"


manager = PrintManager()

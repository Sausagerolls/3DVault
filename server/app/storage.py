"""Where the library lives: the folder the server was started with, or a plugged-in drive.

In the Home Assistant add-on, Home Assistant OS mounts USB drives under /media/<name>. An admin
picks one on the Storage page and 3DVault copies the library and inbox to <drive>/3dvault,
checks every file, and switches over. The old copy is kept until the admin deletes it.

The chosen drive is recorded in <data>/storage.json and recognised by a small file at its top,
.3dvault-drive, holding a random id. That way a renamed drive is still found, and an unplugged
drive (or an empty folder left where it was mounted) is never mistaken for an empty library:
while the drive is missing nothing is written to the library, so nothing lands on the internal
storage by mistake, and nothing is marked missing or deleted.

The API and the worker are separate processes. Both read storage.json (cached by its mtime), so
a switch takes effect in both without a restart. While the last pass of a move runs, a
"moving" file in the data folder holds back writes to the library in both processes.
"""

import hashlib
import json
import logging
import os
import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import settings

log = logging.getLogger(__name__)

DRIVE_MARKER = ".3dvault-drive"
# Put in a library folder this server copied to, so a later move may write over it.
COPY_MARKER = ".3dvault-copy"
FOLDER = "3dvault"


class LibraryOffline(Exception):
    """The library can't be used right now: its drive is unplugged, or it's being moved."""


def media_root() -> Path:
    return Path(os.environ.get("VAULT_MEDIA_ROOT", "/media"))


def available() -> bool:
    """The Storage page is offered in the Home Assistant add-on, or when a media folder is set."""
    return bool(os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("VAULT_MEDIA_ROOT"))


def _state_path() -> Path:
    return settings.data_dir / "storage.json"


def _moving_path() -> Path:
    return settings.data_dir / "storage-moving"


_state_cache: tuple[float, dict] = (-1.0, {})


def state() -> dict:
    """The saved choice: {} for the internal folder, or {"drive_id", "label", "mount", "old": {...}}."""
    global _state_cache
    p = _state_path()
    try:
        mtime = p.stat().st_mtime
    except FileNotFoundError:
        _state_cache = (-1.0, {})
        return {}
    if mtime != _state_cache[0]:
        try:
            _state_cache = (mtime, json.loads(p.read_text()))
        except (OSError, ValueError):
            log.warning("storage.json is unreadable; using the internal library folder")
            _state_cache = (mtime, {})
    return _state_cache[1]


def _save_state(data: dict) -> None:
    p = _state_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, p)


def read_marker(mount: Path) -> str | None:
    try:
        return json.loads((mount / DRIVE_MARKER).read_text()).get("id")
    except (OSError, ValueError, AttributeError):
        return None


_mount_cache: dict[str, tuple[float, Path | None]] = {}


def find_drive(drive_id: str, hint: str | None = None) -> Path | None:
    """The mount point of the drive with this id, checking the last known place first."""
    now = time.monotonic()
    cached = _mount_cache.get(drive_id)
    if cached and now - cached[0] < 3:
        return cached[1]
    found = None
    candidates = [Path(hint)] if hint else []
    try:
        candidates += [d for d in sorted(media_root().iterdir()) if d.is_dir()]
    except OSError:
        pass
    for d in candidates:
        if read_marker(d) == drive_id:
            found = d
            break
    _mount_cache[drive_id] = (now, found)
    return found


def library_dir(default: Path) -> Path:
    st = state()
    if not st.get("drive_id"):
        return default
    mount = find_drive(st["drive_id"], st.get("mount")) or Path(st.get("mount") or "/nonexistent")
    return mount / FOLDER / "library"


def inbox_dir(default: Path) -> Path:
    st = state()
    if not st.get("drive_id"):
        return default
    mount = find_drive(st["drive_id"], st.get("mount")) or Path(st.get("mount") or "/nonexistent")
    return mount / FOLDER / "inbox"


def online() -> bool:
    st = state()
    return not st.get("drive_id") or find_drive(st["drive_id"], st.get("mount")) is not None


def moving() -> bool:
    try:
        # A leftover from a move that was cut short (the add-on stopped) doesn't hold writes forever.
        return time.time() - _moving_path().stat().st_mtime < 3600
    except FileNotFoundError:
        return False


def offline_message() -> str:
    label = state().get("label") or "the library drive"
    return f"The library drive “{label}” isn't connected. Plug it back in to use the library."


def require_library(write: bool = False) -> None:
    """Raise LibraryOffline when the library can't be read, or (with write) changed, right now."""
    if not online():
        raise LibraryOffline(offline_message())
    if write and moving():
        raise LibraryOffline("3DVault is moving the library to another drive. Try again in a few minutes.")


# ---------------------------------------------------------------- drives


@dataclass
class Drive:
    mount: str
    label: str
    fs: str
    total: int
    free: int
    writable: bool
    current: bool
    note: str = ""


def _mounts() -> list[tuple[Path, str]]:
    """Mount points under the media folder, with their file system type."""
    root = media_root()
    out: list[tuple[Path, str]] = []
    try:
        with open("/proc/self/mountinfo") as f:
            for line in f:
                parts = line.split()
                mount = Path(parts[4].replace("\\040", " "))
                fs = parts[parts.index("-") + 1] if "-" in parts else ""
                if mount.parent == root:
                    out.append((mount, fs))
    except OSError:
        pass
    if not out and os.environ.get("VAULT_MEDIA_FAKE_MOUNTS"):
        # Tests on machines without /proc: every folder in the media folder counts as a drive.
        out = [(d, "test") for d in sorted(root.iterdir()) if d.is_dir() and not d.name.startswith(".")]
    return out


def drives() -> list[Drive]:
    st = state()
    current = find_drive(st["drive_id"], st.get("mount")) if st.get("drive_id") else None
    out = []
    for mount, fs in _mounts():
        try:
            v = os.statvfs(mount)
        except OSError:
            continue
        note = ""
        if fs in ("vfat", "msdos"):
            note = "FAT32 can't hold files over 4 GB."
        out.append(Drive(
            mount=str(mount),
            label=mount.name,
            fs=fs,
            total=v.f_blocks * v.f_frsize,
            free=v.f_bavail * v.f_frsize,
            writable=os.access(mount, os.W_OK),
            current=current is not None and mount == current,
            note=note,
        ))
    return out


# ---------------------------------------------------------------- moving


@dataclass
class Move:
    target: str  # a mount point, or "internal"
    label: str
    phase: str = "starting"  # starting | copying | checking | finishing | done | failed
    total_bytes: int = 0
    done_bytes: int = 0
    files: int = 0
    error: str = ""
    started: float = field(default_factory=time.time)

    def out(self) -> dict:
        return {
            "target": self.target, "label": self.label, "phase": self.phase, "total_bytes": self.total_bytes,
            "done_bytes": self.done_bytes, "files": self.files, "error": self.error,
        }


_move: Move | None = None
_move_lock = threading.Lock()


def current_move() -> Move | None:
    return _move


def _tree_size(root: Path) -> tuple[int, int]:
    size = count = 0
    if root.is_dir():
        for p in root.rglob("*"):
            if p.is_file() and not p.is_symlink():
                size += p.stat().st_size
                count += 1
    return size, count


def _to_copy(src_root: Path, dst_root: Path) -> int:
    """Bytes still to copy: files that aren't already the same at the destination."""
    total = 0
    if src_root.is_dir():
        for src in src_root.rglob("*"):
            if src.is_file() and not src.is_symlink() and not _same(src, dst_root / src.relative_to(src_root)):
                total += src.stat().st_size
    return total


def _copy_file(src: Path, dst: Path, move: Move) -> str:
    """Copy one file and return its SHA-256. Times are kept; permissions aren't, as FAT and
    exFAT drives don't have them."""
    h = hashlib.sha256()
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.3dvault-part")
    with open(src, "rb") as fi, open(tmp, "wb") as fo:
        while chunk := fi.read(1024 * 1024):
            h.update(chunk)
            fo.write(chunk)
            move.done_bytes += len(chunk)
        fo.flush()
        os.fsync(fo.fileno())
    st = src.stat()
    os.utime(tmp, (st.st_atime, st.st_mtime))
    os.replace(tmp, dst)
    return h.hexdigest()


def _same(src: Path, dst: Path) -> bool:
    try:
        a, b = src.stat(), dst.stat()
    except FileNotFoundError:
        return False
    # FAT keeps times to 2 seconds.
    return a.st_size == b.st_size and abs(a.st_mtime - b.st_mtime) < 2.1


def _sync(src_root: Path, dst_root: Path, move: Move, copied: dict[Path, str], prune: bool) -> None:
    """Copy new and changed files from src_root to dst_root. With prune, also remove files in
    dst_root that are no longer in src_root, so the copy matches exactly."""
    seen: set[Path] = set()
    if src_root.is_dir():
        for src in sorted(src_root.rglob("*")):
            if src.is_symlink() or not src.is_file():
                continue
            rel = src.relative_to(src_root)
            seen.add(rel)
            dst = dst_root / rel
            if _same(src, dst):
                if not prune:
                    move.done_bytes += src.stat().st_size
            else:
                copied[dst] = _copy_file(src, dst, move)
            if not prune:
                move.files += 1
    if prune and dst_root.is_dir():
        for dst in sorted(dst_root.rglob("*"), reverse=True):
            rel = dst.relative_to(dst_root)
            if dst.is_file() and rel not in seen and dst.name != COPY_MARKER:
                dst.unlink()
                copied.pop(dst, None)
            elif dst.is_dir() and not any(dst.iterdir()):
                dst.rmdir()


def _verify(src_root: Path, dst_root: Path, copied: dict[Path, str]) -> None:
    """Every file is at the destination with the same size, and the copied ones read back the same."""
    if not src_root.is_dir():
        return
    for src in src_root.rglob("*"):
        if src.is_symlink() or not src.is_file():
            continue
        dst = dst_root / src.relative_to(src_root)
        if not dst.is_file() or dst.stat().st_size != src.stat().st_size:
            raise OSError(f"{src.relative_to(src_root)} didn't copy correctly")
    for dst, digest in copied.items():
        h = hashlib.sha256()
        with open(dst, "rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        if h.hexdigest() != digest:
            raise OSError(f"{dst.relative_to(dst_root.parent)} reads back differently from the original")


def _dest_ok(dst_lib: Path, internal_lib: Path) -> bool:
    """A folder may be written over if it's empty, ours from an earlier copy, or the internal folder."""
    if dst_lib == internal_lib or not dst_lib.exists():
        return True
    return (dst_lib / COPY_MARKER).exists() or not any(dst_lib.iterdir())


def start_move(target: str, internal_lib: Path, internal_inbox: Path) -> Move:
    """Start copying the library to a drive (its mount point) or back to the internal folder."""
    global _move
    with _move_lock:
        if _move and _move.phase in ("starting", "copying", "checking", "finishing"):
            raise ValueError("The library is already being moved")
        if not online():
            raise ValueError(offline_message())
        st = state()
        src_lib, src_inbox = settings.library_dir, settings.inbox_dir
        if target == "internal":
            if not st.get("drive_id"):
                raise ValueError("The library is already on the internal storage")
            dst_lib, dst_inbox, label, mount = internal_lib, internal_inbox, "internal storage", None
        else:
            mount = Path(target)
            if mount not in [m for m, _ in _mounts()]:
                raise ValueError("That drive isn't plugged in")
            if not os.access(mount, os.W_OK):
                raise ValueError(f"{mount.name} is read-only")
            if st.get("drive_id") and read_marker(mount) == st["drive_id"]:
                raise ValueError(f"The library is already on {mount.name}")
            dst_lib, dst_inbox, label = mount / FOLDER / "library", mount / FOLDER / "inbox", mount.name
        if not _dest_ok(dst_lib, internal_lib):
            raise ValueError(f"{dst_lib} already has files in it that 3DVault didn't put there. Move or rename that folder first.")
        need = _to_copy(src_lib, dst_lib) + _to_copy(src_inbox, dst_inbox)
        place = mount or internal_lib
        while not place.exists():
            place = place.parent
        free = shutil.disk_usage(place).free
        if need > free * 0.98:
            raise ValueError(f"Not enough space on {label}: the library needs {need / 1e9:.1f} GB and there's {free / 1e9:.1f} GB free")
        _move = Move(target=str(target), label=label)
        threading.Thread(target=_run_move, args=(_move, mount, src_lib, src_inbox, dst_lib, dst_inbox), daemon=True).start()
        return _move


def _jobs_running() -> bool:
    from .db import session_scope
    from .models import Job

    with session_scope() as db:
        return db.query(Job.id).filter(Job.status == "running").first() is not None


def _run_move(move: Move, mount: Path | None, src_lib: Path, src_inbox: Path, dst_lib: Path, dst_inbox: Path) -> None:
    copied: dict[Path, str] = {}
    try:
        move.total_bytes = _tree_size(src_lib)[0] + _tree_size(src_inbox)[0]
        drive_id = None
        if mount is not None:
            drive_id = read_marker(mount)
            if not drive_id:
                drive_id = secrets.token_hex(8)
                (mount / DRIVE_MARKER).write_text(json.dumps({"id": drive_id, "app": "3DVault"}))
        dst_lib.mkdir(parents=True, exist_ok=True)
        if mount is not None:
            (dst_lib / COPY_MARKER).write_text("Copied here by 3DVault.\n")

        # The first pass runs while the library stays in use.
        move.phase = "copying"
        _sync(src_lib, dst_lib, move, copied, prune=False)
        _sync(src_inbox, dst_inbox, move, copied, prune=False)
        # Read every copied file back, still with the library in use, so the pause below is short.
        move.phase = "checking"
        _verify(src_lib, dst_lib, copied)
        _verify(src_inbox, dst_inbox, copied)
        copied = {}

        # The last pass holds back writes, waits for background jobs to finish, then catches up
        # with anything added, changed or removed during the first.
        move.phase = "finishing"
        _moving_path().write_text(str(os.getpid()))
        deadline = time.time() + 600
        while _jobs_running() and time.time() < deadline:
            time.sleep(2)
        time.sleep(2)
        _sync(src_lib, dst_lib, move, copied, prune=True)
        _sync(src_inbox, dst_inbox, move, copied, prune=True)
        _verify(src_lib, dst_lib, copied)
        _verify(src_inbox, dst_inbox, copied)

        old = {"library": str(src_lib), "inbox": str(src_inbox)}
        if mount is None:
            _save_state({"old": old})
        else:
            _save_state({"drive_id": drive_id, "label": mount.name, "mount": str(mount), "old": old})
        _mount_cache.clear()
        move.phase = "done"
        log.info("Library moved to %s", move.label)
    except Exception as e:
        log.exception("Moving the library failed")
        move.phase, move.error = "failed", str(e) or e.__class__.__name__
    finally:
        _moving_path().unlink(missing_ok=True)


def delete_old_copy() -> int:
    """Delete the copy left where the library was before its last move. Returns bytes freed."""
    st = state()
    old = st.get("old") or {}
    if _move and _move.phase in ("starting", "copying", "checking", "finishing"):
        raise ValueError("Wait for the move to finish first")
    # While the drive is unplugged the old copy may be the only one there is.
    if not online():
        raise ValueError("Plug the library drive back in first: while it's unplugged, the old copy may be the only one")
    freed = 0
    current = {settings.library_dir.resolve(), settings.inbox_dir.resolve()}
    for key in ("library", "inbox"):
        p = Path(old.get(key) or "")
        if not old.get(key) or not p.is_dir():
            continue
        rp = p.resolve()
        # Never the folders in use, or anything holding them.
        if any(rp == c or rp in c.parents for c in current):
            raise ValueError("That folder is the one in use")
        freed += _tree_size(p)[0]
        shutil.rmtree(p)
    _save_state({k: v for k, v in st.items() if k != "old"})
    return freed


def forget_drive() -> None:
    """Go back to the internal folder without copying anything, for a drive that's gone for
    good. Whatever is in the internal folder (the copy from before the move, if it wasn't
    deleted) is used; files only on the drive aren't there."""
    if _move and _move.phase in ("starting", "copying", "checking", "finishing"):
        raise ValueError("Wait for the move to finish first")
    if not state().get("drive_id"):
        raise ValueError("The library isn't on a drive")
    if online():
        raise ValueError("The drive is plugged in: use Move Back to Internal Storage instead, which copies the files")
    _save_state({})
    _mount_cache.clear()
    log.warning("Stopped using the library drive; back to the internal folder")


def summary() -> dict:
    st = state()
    old = st.get("old") or {}
    old_bytes = sum(_tree_size(Path(old[k]))[0] for k in ("library", "inbox") if old.get(k) and Path(old[k]).is_dir())
    lib = settings.library_dir
    try:
        usage = shutil.disk_usage(lib) if online() else None
    except OSError:
        usage = None
    return {
        "available": available(),
        "on_drive": bool(st.get("drive_id")),
        "label": st.get("label") or "",
        "online": online(),
        "moving": moving(),
        "library_folder": str(lib),
        "free": usage.free if usage else None,
        "total": usage.total if usage else None,
        "old_copy_bytes": old_bytes if old_bytes else 0,
        "move": _move.out() if _move else None,
    }


def clear_stale_moving() -> None:
    """A move cut short by a restart leaves the moving file; the API process removes it at start."""
    _moving_path().unlink(missing_ok=True)

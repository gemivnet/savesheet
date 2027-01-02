from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import IO


def console_python() -> str:
    """The interpreter this app is running under, in its console form.

    run.pyw starts the app with pythonw.exe, which has no stdout to stream;
    python.exe beside it is the same environment with one.
    """
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.exists():
            exe = console
    return str(exe)


def _on_network_drive(path: Path) -> bool:
    """True if Windows would page this file in over the network (a mapped drive or UNC path)."""
    if os.name != "nt":
        return False
    anchor = path.anchor
    if anchor.startswith("\\\\"):
        return True
    import ctypes
    DRIVE_REMOTE = 4
    return ctypes.windll.kernel32.GetDriveTypeW(anchor) == DRIVE_REMOTE


def local_exe(path: Path) -> Path:
    """A copy of a network-hosted executable on the PC's own disk, refreshed when it changes.

    Windows does not load an .exe into memory when it starts: it maps the file and reads each
    page of code the first time that code runs. For rclone at N:\\workspace\\savesheet that means
    reading from the server's SMB share hours into a run, and if the share stalls the read
    fails and the process dies at once with STATUS_IN_PAGE_ERROR (0xc0000006), which rclone's
    Go runtime reports as "unexpected fault address ... fatal error: fault". That killed
    Files to Google Drive on 2026-11-13 after 2h23m, while the server was swapping. A copy
    on C: cannot go away mid-run. Falls back to the original if the copy fails.
    """
    try:
        if not _on_network_drive(path) or not path.is_file():
            return path
        local_dir = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "savesheet" / "bin"
        local = local_dir / path.name
        src = path.stat()
        if local.is_file():
            dst = local.stat()
            if dst.st_size == src.st_size and int(dst.st_mtime) == int(src.st_mtime):
                return local
        local_dir.mkdir(parents=True, exist_ok=True)
        tmp = local.with_name(local.name + ".tmp")
        shutil.copy2(path, tmp)
        os.replace(tmp, local)
        return local
    except OSError:
        return path


def lock_instance(config_path: Path) -> IO[str] | None:
    """Claim this config for one window; None if another savesheet already has it open.

    Two windows each run their own queue, so the same backup could run twice at once: two
    adbsync or iOS backups writing one folder. Keep the returned file open; Windows drops the
    lock when the process ends, however it ends. The lock file is on the PC, not the share.
    """
    key = hashlib.sha256(str(config_path.resolve()).lower().encode()).hexdigest()[:16]
    f = open(Path(tempfile.gettempdir()) / f"savesheet-{key}.lock", "a")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def resolve_path(path: str, base_dir: Path) -> Path:
    """Resolve a path that may be relative to base_dir, or absolute."""
    p = Path(path)
    if p.is_absolute():
        return p
    return base_dir / p


def is_remote(path: str) -> bool:
    """True for an rclone remote ("drive:", "drive:Folder"), not a folder or a drive letter."""
    return re.match(r"[\w.+@ -]{2,}:", path) is not None


# Freshness is a rolling 24-hour window: a job stays green for a full day after its last
# run, whatever the calendar date (George, 2026-11-12). An earlier version keyed on the
# local calendar date, but that flipped a backup to non-green at midnight - a run at 23:00
# looked stale by 00:30, half an hour later. Closing and reopening the app does not make a
# recent backup stale either; the colour comes from the timestamp, not the session.


def _coerce(dt: datetime | str | None) -> datetime | None:
    """Normalise a history timestamp to an aware datetime, or None if unusable."""
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def age_seconds(dt: datetime | str | None, as_of: datetime | None = None) -> int | None:
    """Seconds from dt to as_of (default: now), or None if there is no usable timestamp."""
    parsed = _coerce(dt)
    if parsed is None:
        return None
    return int(((as_of or datetime.now(timezone.utc)) - parsed).total_seconds())


def is_fresh(dt: datetime | str | None, as_of: datetime | None = None) -> bool:
    """True if dt is within the 24 hours before as_of (default: now) - a rolling window, not
    the calendar date.
    A future timestamp (clock skew) counts as fresh: it has effectively just happened."""
    seconds = age_seconds(dt, as_of)
    if seconds is None:
        return False
    return seconds < 24 * 3600


def relative_time(dt: datetime | str | None) -> str:
    """Return a human-readable relative time string like '2 days ago'."""
    if dt is None:
        return "Never"
    seconds = age_seconds(dt)
    if seconds is None:
        return "Unknown"
    if seconds < 3600:
        return "Just now"  # under an hour, or a future timestamp (clock skew)
    hours = seconds // 3600
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days < 30:
        return f"{days}d ago"
    months = days // 30
    # Gate on days, not months: 360-364 days gives months == 12, which fell through to
    # years == 360 // 365 == 0 and reported "0y ago".
    if days < 365:
        return f"{months}mo ago"
    years = days // 365
    return f"{years}y ago"


def windows_safe(text: str) -> str:
    """text with the characters NTFS refuses in a file name (< > : " / \\ | ? * and control
    characters) replaced by "_", and no trailing dots or spaces. Windows will not create such
    a file, and a copy of this folder on NTFS fails on it."""
    out = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).rstrip(". ")
    return out or "_"


def sanitize_job_id(name: str) -> str:
    """Convert a display name into a valid YAML key / job ID. It ends up in file names
    (logs/<time>_<id>.log), so anything but letters, digits and "_" becomes "_"."""
    s = name.lower().replace(" ", "_").replace("'", "").replace("(", "").replace(")", "").replace("-", "_")
    return re.sub(r"\W", "_", s) or "job"

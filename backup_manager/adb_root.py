"""Fetch files the adb shell may not read, on devices whose firmware ships a root service.

Some handhelds' stock firmware has a service, PServerBinder, that runs a command as root.
Where it exists, root copies each unreadable file into a temporary folder on the device, adb
pulls it to a .part file, its MD5 is checked against root's, and only then does it replace the
local copy. The originals are only ever read. Devices without the service are left alone.
"""
from __future__ import annotations

import hashlib
import os
import shlex
import subprocess
import tempfile
from pathlib import Path

JAR = Path(__file__).resolve().parent.parent / "tools" / "adb-root" / "rootrun.jar"
STAGE = "/data/local/tmp/savesheet-root"
PART = ".adbroot.part"


def _adb(adb: str, *args: str, timeout: int = 900) -> str:
    r = subprocess.run([adb, *args], capture_output=True, timeout=timeout)
    out = r.stdout.decode("utf-8", errors="replace")
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", errors="replace")
        raise OSError(f"adb {args[0]} exit {r.returncode}: {(err or out).strip()[:200]}")
    return out


def available(adb: str) -> bool:
    try:
        out = _adb(adb, "shell", "service check PServerBinder", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return out.strip().endswith(": found")


def stage_script(remote: list[str], encoding: str) -> bytes:
    """Run as root. For file i: copy it to STAGE/i and record "size mtime md5" in STAGE/i.info,
    written last, so a missing or empty .info means that file was not staged."""
    lines = ["umask 022"]
    for i, path in enumerate(remote):
        src, dst = shlex.quote(path), f"{STAGE}/{i}"
        lines.append(f"cat {src} > {dst} && chmod 644 {dst} && "
                     f"echo $(stat -c '%s %Y' {src}) $(md5sum < {dst}) > {dst}.info && chmod 644 {dst}.info")
    lines.append("echo adb-root-done")
    return ("\n".join(lines) + "\n").encode(encoding)


def _fetch_one(adb: str, i: int, local: Path) -> bool:
    """True if a new copy was written, False if the local one was already current."""
    info = _adb(adb, "shell", f"cat {STAGE}/{i}.info").split()
    if len(info) < 3:
        raise OSError(f"root could not copy it ({' '.join(info)[:120]})")
    size, mtime, md5 = int(info[0]), int(info[1]), info[2]
    if local.exists():
        st = local.stat()
        # adbsync's rule (newer on the device wins), plus adb_verify's cut-short rule.
        if st.st_mtime >= mtime - 2 and st.st_size >= size:
            return False
    local.parent.mkdir(parents=True, exist_ok=True)
    part = local.with_name(local.name + PART)
    try:
        _adb(adb, "pull", f"{STAGE}/{i}", str(part))
        data = part.read_bytes()
        if len(data) != size or hashlib.md5(data).hexdigest() != md5:
            raise OSError("the copy does not match the device's file")
        os.utime(part, (mtime, mtime))
        os.replace(part, local)
    finally:
        part.unlink(missing_ok=True)
    return True


def fetch(adb: str, files: list[tuple[str, Path]], encoding: str) -> dict[str, str]:
    """Copy each (remote, local). Returns {remote: reason} for those that failed."""
    remote = [r for r, _ in files]
    failed: dict[str, str] = {}
    try:
        _adb(adb, "shell", f"rm -rf {STAGE} && mkdir -m 755 {STAGE}")
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "stage.sh"
            script.write_bytes(stage_script(remote, encoding))
            _adb(adb, "push", str(script), f"{STAGE}/stage.sh")
        _adb(adb, "push", str(JAR), f"{STAGE}/rootrun.jar")
        out = _adb(adb, "shell", f"CLASSPATH={STAGE}/rootrun.jar app_process / RootRun 'sh {STAGE}/stage.sh 2>/dev/null'")
        if "adb-root-done" not in out:
            raise OSError(f"root script did not finish: {out.strip()[:200]}")
        for i, (r, local) in enumerate(files):
            try:
                state = "copied" if _fetch_one(adb, i, local) else "already current"
                print(f"[adb-root] {state}: {r}", flush=True)
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                failed[r] = str(e)
    except (OSError, subprocess.SubprocessError) as e:
        failed = {r: str(e) for r in remote}
    finally:
        try:
            _adb(adb, "shell", f"rm -rf {STAGE}", timeout=60)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"[adb-root] could not remove {STAGE} from the device: {e}", flush=True)
    return failed

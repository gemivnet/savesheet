"""Runs an adbsync job: leave out the files adb cannot read, pull, verify, then fail if any
file was left out.

BetterADBSync stops the whole sync at the first `adb pull` that fails, and it never says
why: it runs adb with stderr thrown away and logs only "Non-zero exit code from adb pull".
One file the shell user is not allowed to open is enough. On 2026-12-02 the Retroid's
DuckStation savestates were mode 0600 (owner only), adb answered "remote open failed:
Permission denied", and every run died a few files into the copy. Each death also cost
something: adbsync deletes the old copy of a changed file before it pulls the new one, so
the first failed run removed 53 older copies it never got to replace, and each failed pull
left a 0-byte file whose fresh mtime means adbsync never retries it.

So before the pull this lists every file under the source that the adb shell cannot read
(`[ -r ]` on the device, which is the same check `adb pull` hits) and passes each one to
adbsync as an extra exclude, so the rest of the device is copied. Files the job's own
excludes already cover are ignored. Then adb_verify runs as before, and adb_root fetches the
left-out files on devices whose firmware ships a root service. If anything is still left
out the job still ends failed, naming each file: those files are not backed up, and a
green job would hide that.

    python -m backup_manager.adb_pull --adbsync ADBSYNC --adb ADB --source /storage/emulated/0/
        --dest G:\\Files\\Backups\\Phone [--exclude PATTERN ...] [--adb-encoding utf-8]
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys

from . import adb_root, adb_verify


def unreadable_files(adb: str, source: str, encoding: str) -> list[str]:
    """Remote paths of the regular files under source that the adb shell cannot open."""
    # Same find | xargs -n 100 shape as adb_verify, for the same reason (toybox find's
    # -exec + overflows the argument limit on a big tree). printf, not echo: a name can
    # start with "-".
    cmd = (f"find {shlex.quote(source.rstrip('/') + '/')} -type f -print0 2>/dev/null"
           " | xargs -0 -n 100 sh -c 'for f; do [ -r \"$f\" ] || printf \"%s\\n\" \"$f\"; done' sh"
           "; echo adb-pull-scan-done")
    proc = subprocess.run([adb, "shell", cmd], capture_output=True)
    lines = proc.stdout.decode(encoding, errors="replace").replace("\r", "").split("\n")
    # The marker only prints if the device ran the whole pipeline; without it (adb lost the
    # device, no device) an empty list would wrongly mean "everything is readable".
    if proc.returncode != 0 or "adb-pull-scan-done" not in lines:
        raise RuntimeError(f"adb shell exit {proc.returncode}: "
                           f"{proc.stderr.decode(encoding, errors='replace').strip()[:300]}")
    return [ln for ln in lines if ln and ln != "adb-pull-scan-done"]


def fnmatch_literal(text: str) -> str:
    """text as an fnmatch pattern that matches only itself."""
    return re.sub(r"([\[*?])", r"[\1]", text)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--adbsync", required=True)
    ap.add_argument("--adb", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--adb-encoding", default="utf-8")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    try:
        unreadable = unreadable_files(a.adb, a.source, a.adb_encoding)
    except (OSError, RuntimeError) as e:
        print(f"[adb-pull] ERROR: could not check the device for unreadable files: {e}", flush=True)
        return 1
    root = adb_verify.local_root(a.source, a.dest)
    patterns = [os.path.normpath(os.path.join(str(root), p)) for p in a.exclude]
    prefix = a.source.rstrip("/") + "/"
    skipped: list[str] = []
    for rpath in unreadable:
        if not rpath.startswith(prefix):
            continue
        rel = rpath[len(prefix):].lstrip("/")
        if adb_verify.excluded(root.joinpath(*rel.split("/")), root, patterns):
            continue
        skipped.append(rel)
    if skipped:
        print(f"[adb-pull] {len(skipped)} file(s) adb is not allowed to read; leaving them out "
              "so the rest is copied:", flush=True)
        for rel in skipped:
            print(f"[adb-pull]   {prefix}{rel}", flush=True)

    excludes = a.exclude + [fnmatch_literal(rel) for rel in skipped]
    cmd = [a.adbsync, "--adb-bin", a.adb, "--adb-encoding", a.adb_encoding]
    for p in excludes:
        cmd += ["--exclude", p]
    cmd += ["pull", a.source, a.dest]
    print("> " + subprocess.list2cmdline(cmd), flush=True)
    code = subprocess.call(cmd)
    if code != 0:
        print(f"[adb-pull] adbsync exit code {code}", flush=True)
        return code

    verify = ["--adb", a.adb, "--source", a.source, "--dest", a.dest, "--adb-encoding", a.adb_encoding]
    for p in excludes:  # an unreadable file can't be re-pulled either
        verify += ["--exclude", p]
    print("> adb_verify", flush=True)
    sys.stdout.flush()
    code = adb_verify.main(verify)
    sys.stdout.flush()
    if code != 0:
        return code

    if skipped and adb_root.available(a.adb):
        files = [(prefix + rel, root.joinpath(*rel.split("/"))) for rel in skipped]
        print(f"[adb-pull] fetching {len(files)} file(s) through the device's root service", flush=True)
        failed = adb_root.fetch(a.adb, files, a.adb_encoding)
        for remote, reason in failed.items():
            print(f"[adb-root] FAILED {remote}: {reason}", flush=True)
        skipped = [rel for rel in skipped if prefix + rel in failed]

    if skipped:
        print(f"[adb-pull] FAILED: {len(skipped)} file(s) were not backed up because adb cannot "
              "read them (owner-only permissions on the device):", flush=True)
        for rel in skipped:
            print(f"[adb-pull]   {prefix}{rel}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

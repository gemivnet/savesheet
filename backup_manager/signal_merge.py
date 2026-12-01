"""Keep every Signal message ever exported: merge each new sigtop transcript with the old one.

George, 2026-11-29: "it should never delete". sigtop exports a conversation as whatever
Signal Desktop still holds, and Signal forgets disappearing messages when their timer runs
out. sigtop_export.ps1 used to move each fresh transcript over the previous one, so a
4-week timer meant every run silently dropped the oldest messages, and anything older
than the timer was gone for good whenever two runs were more than four weeks apart.

This runs between sigtop writing the staging directory and the script moving it into
place. For each staged transcript it takes the transcript already in the destination (and,
optionally, older versions of it kept by the NAS mirror's rclone --suffix as
"<name>.YYYYMMDD-HHMMSS.txt") and folds in every message the new export no longer has.

* A message is identified by its header lines - From, Type and Sent. The same message in
  both files is taken from the NEW export, so edits and reactions added since still land.
  Where several messages share those lines, their content tells them apart.
* A message only in an older copy is kept and put back in time order (by its Sent line).
* Nothing that was in either file is dropped. A message "deleted for everyone" therefore
  also stays - that is the point of an archive.
* The staged file is rewritten in place; the script then moves it as before. If this exits
  non-zero the script leaves the existing transcripts untouched.

    python -m backup_manager.signal_merge --staging <dir> --dest <dir> [--history <dir>]

Run by sigtop_export.ps1 (job signal_desktop). Changing behaviour here: describe it in
that script's header too. The script is fingerprinted for this job alone, so it shows
Re-run; bumping JOB_LOGIC_VERSION["script"] would flag every script job, Glacier included.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

# A block starts after a blank line with its first header. "From:" is absent for
# notifications (keychange, group-v2-change, call-history), which start at "Type:".
_BLOCK_SPLIT = re.compile(r"\n\n(?=(?:From|Type): )")
_HEADER = re.compile(r"^(From|Type|Sent): (.*)$")
_HISTORY_SUFFIX = re.compile(r"\.\d{8}-\d{6}$")


def split_transcript(text: str) -> tuple[str, list[str]]:
    """(preamble, blocks). The preamble is the "Conversation: ..." line(s) before the first
    message. Text is expected with \\n line endings."""
    body = text.rstrip("\n")
    parts = _BLOCK_SPLIT.split(body)
    first = parts[0]
    if _HEADER.match(first.split("\n", 1)[0]) and not first.startswith("Conversation:"):
        return "", parts
    return first, parts[1:]


def block_key(block: str) -> str:
    """From/Type/Sent header lines identify a message across exports. A block without a Sent
    line (should not happen) is keyed on its whole text, so it is never merged wrongly."""
    head = {}
    for line in block.split("\n"):
        m = _HEADER.match(line)
        if not m:
            break
        head.setdefault(m.group(1), m.group(2))
    if "Sent" not in head:
        return "text:" + block
    return "\x1f".join((head.get("From", ""), head.get("Type", ""), head["Sent"]))


def block_time(block: str) -> datetime | None:
    for line in block.split("\n"):
        if line.startswith("Sent: "):
            try:
                return parsedate_to_datetime(line[6:].strip())
            except (TypeError, ValueError):
                return None
        if not _HEADER.match(line) and not line.startswith(("Received:", "Attachment:", "Reaction:")):
            break
    return None


def block_content(block: str) -> str:
    """The block without the header lines that change after sending (reactions, edit marker)."""
    head, sep, body = block.partition("\n\n")
    return "\n".join(h for h in head.split("\n") if not h.startswith(("Reaction:", "Edited:"))) + sep + body


def missing_blocks(new_blocks: list[str], old_files: list[list[str]]) -> list[str]:
    """The blocks of the old copies that the new export no longer has.

    A key (From, Type, Sent) usually belongs to one message, so a changed body under it is an
    edit and the new copy wins. Forwards and quick bursts give different messages the same
    key; once any copy shows a key twice, its messages are matched by content instead."""
    crowded = set()
    for blocks in [new_blocks, *old_files]:
        counts = Counter(block_key(b) for b in blocks)
        crowded.update(k for k, n in counts.items() if n > 1)

    have: dict[str, list[str]] = defaultdict(list)
    for b in new_blocks:
        have[block_key(b)].append(block_content(b))

    extra: list[str] = []
    for blocks in old_files:
        # Each message already held answers for only one block of this copy.
        unmatched = {k: list(have.get(k, ())) for k in crowded}
        for b in blocks:
            k = block_key(b)
            if k in crowded:
                content = block_content(b)
                if content in unmatched[k]:
                    unmatched[k].remove(content)
                    continue
            elif k in have:
                continue
            have[k].append(block_content(b))
            extra.append(b)
    return extra


def merge(new_text: str, old_texts: list[str]) -> tuple[str, int]:
    """Merge old transcripts into the new one. Returns (merged text, messages restored)."""
    preamble, new_blocks = split_transcript(new_text)
    extra = missing_blocks(new_blocks, [split_transcript(old)[1] for old in old_texts])
    if not extra:
        return new_text, 0

    # Insert each restored block before the first new block that is later than it, keeping
    # the new export's own order intact. Blocks with no usable time go at the end.
    restored = sorted(extra, key=lambda b: (block_time(b) is None, block_time(b) or datetime.min))
    out: list[str] = []
    i = 0
    for b in new_blocks:
        t = block_time(b)
        while i < len(restored):
            rt = block_time(restored[i])
            if rt is None or t is None or rt > t:
                break
            out.append(restored[i])
            i += 1
        out.append(b)
    out.extend(restored[i:])
    text = "\n\n".join(([preamble] if preamble else []) + out) + "\n"
    return text, len(restored)


def _read(path: Path) -> tuple[str, str]:
    raw = path.read_bytes().decode("utf-8")  # not read_text: it would fold \r\n away unseen
    eol = "\r\n" if "\r\n" in raw else "\n"
    return raw.replace("\r\n", "\n"), eol


def history_versions(history: Path | None, name: str) -> list[Path]:
    """Older copies of transcript NAME kept as "<stem>.YYYYMMDD-HHMMSS<ext>"."""
    if not history or not history.is_dir():
        return []
    stem, ext = Path(name).stem, Path(name).suffix
    found = []
    for p in history.iterdir():
        if p.suffix == ext and p.stem.startswith(stem) and _HISTORY_SUFFIX.fullmatch(p.stem[len(stem):]):
            found.append(p)
    return sorted(found)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--staging", required=True, type=Path, help="fresh sigtop transcripts (rewritten in place)")
    ap.add_argument("--dest", required=True, type=Path, help="transcripts from the previous run")
    ap.add_argument("--history", type=Path, help="optional dir of older '<name>.YYYYMMDD-HHMMSS.txt' copies")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if a.history and not a.history.is_dir():
        print(f"history directory not reachable, merging without it: {a.history}")
        a.history = None

    total = 0
    for staged in sorted(a.staging.iterdir()):
        if not staged.is_file():
            continue
        olds = [p for p in [a.dest / staged.name] if p.is_file()] + history_versions(a.history, staged.name)
        if not olds:
            continue
        new_text, eol = _read(staged)
        merged, n = merge(new_text, [_read(p)[0] for p in olds])
        if n:
            staged.write_text(merged.replace("\n", eol), encoding="utf-8", newline="")
            print(f"{staged.name}: kept {n} message(s) Signal no longer has")
            total += n
    print(f"signal_merge: {total} message(s) carried over from earlier exports")
    return 0


if __name__ == "__main__":
    sys.exit(main())

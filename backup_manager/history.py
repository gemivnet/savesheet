from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


@dataclass
class JobHistory:
    last_success: str | None = None
    last_attempt: str | None = None
    last_status: str = "never"  # success | failed | never
    last_duration_seconds: int = 0
    # Set while a run is going and cleared when it ends. Still there when the app starts: that
    # run was cut off (a crash, a power cut, Windows restarting) and never got to say so.
    running_since: str | None = None


class HistoryManager:
    def __init__(self, history_path: Path):
        self.history_path = history_path
        self._lock = threading.Lock()
        self._data: dict[str, JobHistory] = {}

    def load(self) -> None:
        with self._lock:
            if not self.history_path.exists():
                self._data = {}
                return
            try:
                with open(self.history_path, "r", encoding="utf-8") as f:
                    raw = yaml.safe_load(f) or {}
            except yaml.YAMLError:
                raw = {}
            if not isinstance(raw, dict):
                raw = {}
            self._data = self._parse(raw)
            for entry in self._data.values():
                if entry.running_since:
                    entry.last_attempt, entry.last_status = entry.running_since, "failed"
                    entry.last_duration_seconds, entry.running_since = 0, None

    @staticmethod
    def _parse(raw: dict[str, Any]) -> dict[str, JobHistory]:
        data = {}
        for job_id, entry in raw.items():
            if not isinstance(entry, dict):
                continue  # damaged entry: skip it, keep the app starting
            data[job_id] = JobHistory(
                last_success=entry.get("last_success"),
                last_attempt=entry.get("last_attempt"),
                last_status=entry.get("last_status", "never"),
                last_duration_seconds=entry.get("last_duration_seconds", 0),
                running_since=entry.get("running_since"),
            )
        return data

    def _take_newer_from_disk(self) -> None:
        """Another savesheet window may have written the file since this one read it. Saving only
        what is in memory put a failure recorded there back to the older success held here."""
        try:
            raw = yaml.safe_load(self.history_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, yaml.YAMLError):
            return
        for job_id, theirs in self._parse(raw if isinstance(raw, dict) else {}).items():
            mine = self._data.get(job_id)
            if mine is None or str(theirs.last_attempt or "") > str(mine.last_attempt or ""):
                self._data[job_id] = theirs

    def start(self, job_id: str) -> None:
        """Note that a run began, so one that never ends is not mistaken for no run at all."""
        with self._lock:
            self._take_newer_from_disk()
            entry = self._data.setdefault(job_id, JobHistory())
            entry.running_since = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self._save()

    def get(self, job_id: str) -> JobHistory:
        with self._lock:
            return self._data.get(job_id, JobHistory())

    def record(self, job_id: str, status: str, duration_seconds: int) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            self._take_newer_from_disk()
            entry = self._data.get(job_id, JobHistory())
            entry.running_since = None
            entry.last_attempt = now
            entry.last_status = status
            entry.last_duration_seconds = duration_seconds
            if status == "success":
                entry.last_success = now
            self._data[job_id] = entry
            self._save()

    def _save(self) -> None:
        out: dict[str, Any] = {}
        for job_id, entry in self._data.items():
            d: dict[str, Any] = {}
            if entry.last_success:
                d["last_success"] = entry.last_success
            if entry.last_attempt:
                d["last_attempt"] = entry.last_attempt
            d["last_status"] = entry.last_status
            d["last_duration_seconds"] = entry.last_duration_seconds
            if entry.running_since:
                d["running_since"] = entry.running_since
            out[job_id] = d
        # Written beside it and swapped in. The file lives on a network share, and writing it
        # in place meant a connection lost mid-write left it cut off: every job's history gone,
        # and a file the next start could not load.
        tmp = self.history_path.with_name(self.history_path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.dump(out, f, default_flow_style=False, sort_keys=False)
        os.replace(tmp, self.history_path)

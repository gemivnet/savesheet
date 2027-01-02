from __future__ import annotations

import tkinter as tk
from pathlib import Path

from .config import ConfigManager, Job
from .executor import JobExecutor
from .fingerprint import FingerprintStore, job_fingerprint
from .history import HistoryManager
from .ui import theme


class App:
    def __init__(self, config_path: Path):
        self.base_dir = config_path.parent
        self.config_mgr = ConfigManager(config_path)
        self.config_mgr.load()

        self.history_mgr = HistoryManager(self.base_dir / "backup_history.yaml")
        self.history_mgr.load()
        # Fingerprint of each job's last successful run; a job edited since shows "Re-run".
        self.fingerprints = FingerprintStore(self.base_dir / "backup_fingerprints.yaml")
        self.fingerprints.load()
        self._run_fingerprints: dict[str, str] = {}

        self.log_dir = self.base_dir / "logs"

        self.root = tk.Tk()
        self.root.title("Backup Manager")
        theme.apply(self.root)

        self.executor = JobExecutor(
            tools=self.config_mgr.tools,
            base_dir=self.base_dir,
            on_output=self._on_output,
            on_complete=self._on_complete,
            log_dir=self.log_dir,
            # A lambda, not .jobs.get: ConfigManager.load() replaces the dict.
            job_lookup=lambda job_id: self.config_mgr.jobs.get(job_id),
        )

        from .ui.main_frame import MainFrame
        self.main_frame = MainFrame(self.root, self)
        for problem in self.config_mgr.problems:
            self.main_frame.append_log(f"[WARN] {self.config_mgr.config_path.name}: {problem}\n")
        width = max(750, self.main_frame.width_needed())
        self.root.geometry(f"{width}x650")
        self.root.minsize(width, 450)
        # Tk's default for the close button is destroy(): the app quit at once mid-backup.
        self.root.protocol("WM_DELETE_WINDOW", self.main_frame.on_close)

    def _on_output(self, text: str) -> None:
        self.root.after(0, self.main_frame.append_log, text)

    def _on_complete(self, job_id: str, status: str, duration: int) -> None:
        try:
            self.history_mgr.record(job_id, status, duration)
        except OSError as e:
            # The in-memory history has it and the next save writes it. Raising here used to
            # be caught by the executor as a job error: a backup that had finished showed
            # [ERROR], and the window never heard the job had ended, so it stayed "Running..."
            # and the queue stopped.
            self._on_output(f"[WARN] Could not save the backup history ({e}); "
                            f"this run is recorded when the next one is.\n")
        # The fingerprint taken when the run started: the job as it actually ran.
        fp = self._run_fingerprints.pop(job_id, None)
        if status == "success" and fp:
            try:
                self.fingerprints.set(job_id, fp)
            except OSError as e:
                self._on_output(f"[WARN] Could not record the job's fingerprint: {e}\n")
        self.root.after(0, self.main_frame.on_job_complete, job_id, status, duration)

    def run_job(self, job: Job) -> None:
        self._run_fingerprints[job.id] = job_fingerprint(job, self.base_dir)
        try:
            self.history_mgr.start(job.id)
        except OSError as e:
            self._on_output(f"[WARN] Could not note the start of this run in the history ({e})\n")
        self.executor.run_job(job)

    def job_changed(self, job: Job) -> bool:
        """Succeeded before, but not in its current form (settings, code or scripts)."""
        if not self.history_mgr.get(job.id).last_success:
            return False
        return self.fingerprints.get(job.id) != job_fingerprint(job, self.base_dir)

    def run(self) -> None:
        self.root.mainloop()

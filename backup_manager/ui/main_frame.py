from __future__ import annotations

import os
import re
import time
import tkinter as tk
from datetime import datetime, timezone
from tkinter import ttk, messagebox
from typing import TYPE_CHECKING

from . import theme

if TYPE_CHECKING:
    from ..app import App


# CSI sequences and two-character escapes. adb, rclone and RCU all colour their output
# and move the cursor around; none of that means anything to a Text widget.
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[@-Z\\-_]")

# Long runs stream tens of thousands of lines. Past a few thousand the widget starts to
# crawl, and nobody scrolls back that far anyway - the log file has the full record.
MAX_LOG_LINES = 5000


class MainFrame(ttk.Frame):
    def __init__(self, parent: tk.Tk, app: App):
        super().__init__(parent, style="Ground.TFrame")
        self.app = app
        self.pack(fill=tk.BOTH, expand=True)

        self._job_items: dict[str, str] = {}  # job_id -> treeview item id
        # Run queue (George, 2026-11-13: "one useful tool would be able to add a job to a
        # queue"). Jobs run one at a time, in order, each starting when the one before ends.
        self._queue: list[str] = []
        # Per queued job: the unhealthy dependencies the user said to queue it anyway with. Any
        # OTHER dependency problem found when its turn comes (typically one queued ahead of it
        # that then failed) means it is skipped, not run.
        self._queue_accepted: dict[str, set[str]] = {}
        # When each was queued: its dependencies need to have been fresh then. A wait behind an
        # eleven-hour job must not age them out.
        self._queued_at: dict[str, datetime] = {}
        self._skipped: set[str] = set()  # skipped from the queue this session, until run again
        self._running_id: str | None = None
        self._next_pending = False  # a retry of _start_next_queued is scheduled
        self._closing = False  # the window is closing: start nothing new

        self._build_toolbar()
        self._build_job_list()
        self._build_log_panel()
        self.after(self.REFRESH_MS, self._refresh_ages)

    # A window left open must not keep last week's run green, or "Just now".
    REFRESH_MS = 10 * 60 * 1000

    def _refresh_ages(self) -> None:
        try:
            top = self.tree.yview()[0]
            self.refresh_job_list()
            self.tree.yview_moveto(top)
        finally:
            self.after(self.REFRESH_MS, self._refresh_ages)

    # --- Toolbar ---
    def _build_toolbar(self) -> None:
        toolbar = ttk.Frame(self, style="Ground.TFrame")
        toolbar.pack(fill=tk.X, padx=theme.SPACE_4, pady=(theme.SPACE_4, 0))

        for text, command in (("Add device", self._on_add_device), ("Debug tools", self._on_debug_tools),
                              ("Open logs", self._on_open_logs)):
            ttk.Button(toolbar, text=text, command=command).pack(side=tk.LEFT, padx=(0, theme.SPACE_2))

        self._stop_btn = ttk.Button(toolbar, text="Stop", command=self._on_stop, state=tk.DISABLED)
        self._stop_btn.pack(side=tk.RIGHT)
        self._clear_queue_btn = ttk.Button(toolbar, text="Clear queue", command=self._on_clear_queue,
                                           state=tk.DISABLED)
        self._clear_queue_btn.pack(side=tk.RIGHT, padx=(0, theme.SPACE_2))
        self._queue_label = ttk.Label(toolbar, text="", style="Ground.TLabel")
        self._queue_label.pack(side=tk.RIGHT, padx=(0, theme.SPACE_3))

    def width_needed(self) -> int:
        """How wide the window must be for the whole toolbar, the queue count included."""
        self._queue_label.configure(text="Queue: 99", style="Warn.Tag.TLabel")
        self.update_idletasks()
        width = self.winfo_reqwidth()
        self._queue_label.configure(text="", style="Ground.TLabel")
        return width

    # --- Job List ---
    def _build_job_list(self) -> None:
        list_frame = ttk.Frame(self, padding=theme.SPACE_2)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=theme.SPACE_4, pady=(theme.SPACE_4, 0))

        columns = ("status", "last_backup")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="tree headings", selectmode="browse",
                                 height=6)  # rows asked for; it grows with the window
        self.tree.heading("#0", text="Job", anchor=tk.W)
        self.tree.heading("status", text="Status")
        self.tree.heading("last_backup", text="Last backup")

        self.tree.column("#0", width=300, minwidth=200)
        self.tree.column("status", width=100, minwidth=80, anchor=tk.CENTER)
        self.tree.column("last_backup", width=140, minwidth=100, anchor=tk.CENTER)

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Tag styles
        self.tree.tag_configure("group", font=theme.STRONG)
        self.tree.tag_configure("idle", foreground=theme.MUTED)
        self.tree.tag_configure("success", foreground=theme.GOOD_INK)
        self.tree.tag_configure("running", foreground=theme.INFO_INK)
        # What needs a look or waits is filled as well. Not "running": its blue would read as selected.
        for tag, ink, soft in (("failed", theme.BAD_INK, theme.BAD_SOFT),
                               ("changed", theme.WARN_INK, theme.WARN_SOFT),
                               ("queued", theme.WARN_INK, theme.WARN_SOFT)):
            self.tree.tag_configure(tag, foreground=ink, background=soft)

        # Context menu
        self._context_menu = tk.Menu(self.tree, tearoff=0)
        self._context_menu.add_command(label="Run", command=self._on_run_selected)
        self._context_menu.add_command(label="Add to queue", command=self._on_queue_selected)
        self._context_menu.add_command(label="Remove from queue", command=self._on_unqueue_selected)
        self._context_menu.add_separator()
        self._context_menu.add_command(label="Edit", command=self._on_edit_selected)
        self._context_menu.add_separator()
        self._context_menu.add_command(label="Delete", command=self._on_delete_selected)

        self.tree.bind("<Button-3>", self._on_right_click)
        self.tree.bind("<Double-1>", lambda e: self._on_edit_selected())

        # Button column via treeview isn't great in ttk - we'll use context menu + toolbar buttons
        # But we can bind single click on specific areas
        self.tree.bind("<Return>", lambda e: self._on_run_selected())

        self.refresh_job_list()

    def refresh_job_list(self) -> None:
        # Rebuilding the tree must not lose what the user was looking at.
        selected = self._get_selected_job_id()
        was_open = {self.tree.item(g, "text"): bool(self.tree.item(g, "open"))
                    for g in self.tree.get_children()}
        self.tree.delete(*self.tree.get_children())
        self._job_items.clear()
        self._build_job_rows()
        for g in self.tree.get_children():
            if self.tree.item(g, "text") in was_open:
                self.tree.item(g, open=was_open[self.tree.item(g, "text")])
        self._show_live_status()
        if selected and selected in self._job_items:
            self.tree.selection_set(self._job_items[selected])

    def _show_live_status(self) -> None:
        """Overlay what only this session knows (running, queued, skipped) on the rows."""
        for job_id in self._skipped:
            item = self._job_items.get(job_id)
            if item:
                self.tree.item(item, values=("Skipped", self.tree.item(item, "values")[1]), tags=("failed",))
        for pos, job_id in enumerate(self._queue, 1):
            item = self._job_items.get(job_id)
            if item:
                self.tree.item(item, values=(f"Queued #{pos}", self.tree.item(item, "values")[1]),
                               tags=("queued",))
        item = self._job_items.get(self._running_id) if self._running_id else None
        if item:
            self.tree.item(item, values=("Running...", self.tree.item(item, "values")[1]), tags=("running",))
        n = len(self._queue)
        self._queue_label.configure(text=f"Queue: {n}" if n else "",
                                    style="Warn.Tag.TLabel" if n else "Ground.TLabel")
        self._clear_queue_btn.configure(state=tk.NORMAL if n else tk.DISABLED)

    def _build_job_rows(self) -> None:

        groups = self.app.config_mgr.get_jobs_by_group()
        group_labels = {"device": "Devices", "sync": "Sync"}

        for group_key in ["device", "sync"]:
            jobs = groups.get(group_key, [])
            if not jobs:
                continue
            label = group_labels.get(group_key, group_key.capitalize())
            group_node = self.tree.insert("", tk.END, text=label, tags=("group",), open=True)

            for job in jobs:
                history = self.app.history_mgr.get(job.id)
                from ..utils import is_fresh, relative_time
                last = relative_time(history.last_success)
                status = "Idle"
                tag = "idle"
                # Recent enough, whichever session ran it: restarting the app does not make a
                # 13-minute-old backup stale, and leaving it open does not keep an old one fresh.
                if self.app.job_changed(job):
                    # Edited since it last succeeded (settings, code or scripts): it counts
                    # as never run until it succeeds in its new form (George, 2026-11-12).
                    status = "Re-run"
                    tag = "changed"
                    last = "Never (changed)"
                elif is_fresh(history.last_attempt):
                    if history.last_status == "success":
                        status = "Done"
                        tag = "success"
                    elif history.last_status == "failed":
                        status = "Failed"
                        tag = "failed"

                item_id = self.tree.insert(
                    group_node, tk.END, text=f"  {job.name}",
                    values=(status, last), tags=(tag,)
                )
                self._job_items[job.id] = item_id

        # Also handle any unknown groups
        for group_key, jobs in groups.items():
            if group_key in ("device", "sync"):
                continue
            # Archived jobs start collapsed: they are kept for the record, not run (George 2026-11-12).
            group_node = self.tree.insert("", tk.END, text=group_key.capitalize(), tags=("group",),
                                          open=group_key != "archived")
            for job in jobs:
                history = self.app.history_mgr.get(job.id)
                from ..utils import relative_time
                last = relative_time(history.last_success)
                status, tag = "Idle", "idle"
                if self.app.job_changed(job):
                    status, tag, last = "Re-run", "changed", "Never (changed)"
                item_id = self.tree.insert(
                    group_node, tk.END, text=f"  {job.name}",
                    values=(status, last), tags=(tag,)
                )
                self._job_items[job.id] = item_id

    def _get_selected_job_id(self) -> str | None:
        selection = self.tree.selection()
        if not selection:
            return None
        item = selection[0]
        for job_id, item_id in self._job_items.items():
            if item_id == item:
                return job_id
        return None

    # --- Log Panel ---
    def _build_log_panel(self) -> None:
        card = ttk.Frame(self, padding=theme.SPACE_2)
        card.pack(fill=tk.BOTH, expand=True, padx=theme.SPACE_4, pady=theme.SPACE_4)

        head = ttk.Frame(card)
        head.pack(fill=tk.X, pady=(0, theme.SPACE_1))
        ttk.Label(head, text="Log", style="Title.TLabel").pack(side=tk.LEFT, padx=theme.SPACE_2)
        ttk.Button(head, text="Clear", command=self._clear_log, style="Small.TButton").pack(side=tk.RIGHT)

        self.log_text = tk.Text(card, height=6, wrap=tk.WORD, state=tk.DISABLED,
                                **theme.OUTPUT_TEXT)
        log_scroll = ttk.Scrollbar(card, orient=tk.VERTICAL, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.append_log("Ready.\n")

    def append_log(self, text: str) -> None:
        text = _ANSI.sub("", text).replace("\x07", "")
        if not text:
            return
        # CRLF is a line ending, not an erase. Normalise it first so the split below
        # only ever sees a bare CR, which really does mean "redraw this line".
        text = text.replace("\r\n", "\n")
        self.log_text.configure(state=tk.NORMAL)
        # A carriage return means "redraw this line", so honour it instead of appending:
        # otherwise a progress line stacks up hundreds of half-finished copies of itself.
        for i, chunk in enumerate(text.split("\r")):
            if i:
                self.log_text.delete("end-1c linestart", "end-1c")
            if chunk:
                self.log_text.insert(tk.END, chunk)
        lines = int(self.log_text.index("end-1c").split(".")[0])
        if lines > MAX_LOG_LINES:
            self.log_text.delete("1.0", f"{lines - MAX_LOG_LINES}.0")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _clear_log(self) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)

    # --- Actions ---
    def _dependency_problems(self, job, assume_ok: set[str] = frozenset(),
                             as_of: datetime | None = None) -> list[tuple[str, str]]:
        """(dep_id, reason) for each dependency that isn't satisfied.

        One is satisfied by a last run that succeeded within 24 hours of a job that hasn't been
        edited since, in this session or an earlier one - restarting the app doesn't make an
        hour-old phone backup stale (George, 2026-11-12). `assume_ok` are jobs that will run
        first (the running one and those queued ahead), so they count as satisfied for now.
        `as_of` is when a queued job was queued; the 24 hours are counted back from then.
        """
        from ..utils import is_fresh, relative_time
        problems = []
        for dep_id in job.depends_on or []:
            dep = self.app.config_mgr.jobs.get(dep_id)
            if not dep or dep_id in assume_ok:
                continue
            h = self.app.history_mgr.get(dep_id)
            if self.app.job_changed(dep):
                problems.append((dep_id, f"{dep.name}: changed since it last ran"))
            elif h.last_status != "success":
                problems.append((dep_id, f"{dep.name}: last run {h.last_status}" if h.last_attempt
                                 else f"{dep.name}: never run"))
            elif not is_fresh(h.last_success, as_of):
                problems.append((dep_id, f"{dep.name}: last succeeded {relative_time(h.last_success)}"))
        return problems

    def _confirm_dependencies(self, job, problems: list[tuple[str, str]], verb: str) -> bool:
        if not problems:
            return True
        msg = (f"{job.name} depends on jobs that haven't succeeded in the last 24 hours:\n\n"
               + "\n".join(f"  - {p}" for _, p in problems) + f"\n\n{verb} anyway?")
        return messagebox.askyesno("Dependency Warning", msg)

    def _on_run_selected(self) -> None:
        job_id = self._get_selected_job_id()
        if not job_id:
            messagebox.showinfo("Run", "Select a job first.")
            return
        job = self.app.config_mgr.jobs.get(job_id)
        if not job:
            return
        # Something already running (or waiting): "Run" joins the queue instead of refusing.
        if self._running_id or self.app.executor.is_running or self._queue:
            self._enqueue(job_id)
            return
        if not self._confirm_dependencies(job, self._dependency_problems(job), "Run"):
            return
        self._run_job(job_id)

    # --- Queue ---
    def _on_queue_selected(self) -> None:
        job_id = self._get_selected_job_id()
        if job_id:
            self._enqueue(job_id)

    def _enqueue(self, job_id: str) -> None:
        job = self.app.config_mgr.jobs.get(job_id)
        if not job:
            return
        if job_id == self._running_id or job_id in self._queue:
            messagebox.showinfo("Queue", f"{job.name} is already {'running' if job_id == self._running_id else 'queued'}.")
            return
        ahead = set(self._queue) | ({self._running_id} if self._running_id else set())
        problems = self._dependency_problems(job, assume_ok=ahead)
        if not self._confirm_dependencies(job, problems, "Queue"):
            return
        self._queue.append(job_id)
        # Only the problems the user just said yes to. A dependency queued ahead isn't in here:
        # if it then fails, this job is skipped when its turn comes.
        self._queue_accepted[job_id] = {d for d, _ in problems}
        self._queued_at[job_id] = datetime.now(timezone.utc)
        self._skipped.discard(job_id)
        self.append_log(f"[QUEUE] {job.name} queued (#{len(self._queue)})\n")
        self.refresh_job_list()
        self._start_next_queued()  # no-op while a job is running

    def _on_unqueue_selected(self) -> None:
        job_id = self._get_selected_job_id()
        if job_id in self._queue:
            self._queue.remove(job_id)
            self._queue_accepted.pop(job_id, None)
            job = self.app.config_mgr.jobs.get(job_id)
            self.append_log(f"[QUEUE] {job.name if job else job_id} removed from the queue\n")
            self.refresh_job_list()

    def _on_clear_queue(self) -> None:
        if not self._queue:
            return
        n = len(self._queue)
        self._queue.clear()
        self._queue_accepted.clear()
        self.append_log(f"[QUEUE] cleared ({n} job{'s' if n != 1 else ''} not run)\n")
        self.refresh_job_list()

    def _start_next_queued(self) -> None:
        if self._closing:
            return
        if self._running_id:
            return  # a job is running; its on_job_complete starts the next one
        # on_complete fires from inside the executor's thread, so it may not have exited yet.
        # Only one retry may be pending, or two could each pop a job and one would be lost.
        if self.app.executor.is_running:
            if not self._next_pending:
                self._next_pending = True
                self.after(250, self._retry_start_next)
            return
        while self._queue:
            job_id = self._queue.pop(0)
            accepted = self._queue_accepted.pop(job_id, set())
            queued_at = self._queued_at.pop(job_id, None)
            job = self.app.config_mgr.jobs.get(job_id)
            if not job:
                continue  # deleted while it waited
            # A dependency that was queued ahead and then failed is a reason to skip, not to
            # ask: the queue is for running unattended. Problems accepted when it was queued
            # still run, as the user chose.
            new_problems = [p for d, p in self._dependency_problems(job, as_of=queued_at)
                            if d not in accepted]
            if new_problems:
                self._skipped.add(job_id)
                self.append_log(f"[QUEUE] Skipped {job.name}: " + "; ".join(new_problems) + "\n")
                continue
            self._run_job(job_id)
            break
        self.refresh_job_list()

    def _retry_start_next(self) -> None:
        self._next_pending = False
        self._start_next_queued()

    def _run_job(self, job_id: str) -> None:
        job = self.app.config_mgr.jobs.get(job_id)
        if not job:
            return
        if self.app.executor.is_running:
            messagebox.showwarning("Busy", "Another job is already running.")
            return

        self._running_id = job_id
        self._skipped.discard(job_id)
        item = self._job_items.get(job_id)
        if item:
            self.tree.item(item, values=("Running...", self.tree.item(item, "values")[1]), tags=("running",))
        self._stop_btn.configure(state=tk.NORMAL)

        self.app.run_job(job)

    def on_job_complete(self, job_id: str, status: str, duration: int) -> None:
        self._running_id = None
        self._stop_btn.configure(state=tk.DISABLED)

        item = self._job_items.get(job_id)
        if item:
            from ..utils import relative_time
            history = self.app.history_mgr.get(job_id)
            last = relative_time(history.last_success)
            if status == "success":
                self.tree.item(item, values=("Done", last), tags=("success",))
            else:
                self.tree.item(item, values=("Failed", last), tags=("failed",))

        if self._queue:
            self._start_next_queued()

    def _on_open_logs(self) -> None:
        log_dir = self.app.log_dir
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(log_dir))  # Windows-only; so is the rest of this app
        except AttributeError:
            messagebox.showinfo("Logs", str(log_dir))
        except OSError as e:
            messagebox.showerror("Logs", f"Could not open {log_dir}:\n{e}")

    def _on_stop(self) -> None:
        # Ask before cancelling, so the next queued job can't start in between.
        if self._queue:
            n = len(self._queue)
            if messagebox.askyesno("Stop", f"Also clear the {n} queued job{'s' if n != 1 else ''}?\n\n"
                                           "No stops only the running job; the queue then carries on."):
                self._on_clear_queue()
        self.app.executor.cancel()

    # How long closing waits for a stopped job to wind down and record itself.
    CLOSE_WAIT_SECONDS = 20

    def on_close(self) -> None:
        """The window's close button. It used to quit on the spot, mid-backup, without asking:
        the run's log just stopped, nothing went into the history, and the commands the job
        had started were left with no one reading their output. Four logs from 2026-11-12 to
        12-11 stop mid-run with no end line, which is what that leaves behind."""
        if self._closing:
            return
        root = self.winfo_toplevel()
        if not self.app.executor.is_running:
            n = len(self._queue)
            if n and not messagebox.askyesno(
                    "Quit", f"{n} queued job{'s have' if n != 1 else ' has'} not run yet. "
                            "The queue is not saved.\n\nQuit anyway?"):
                return
            root.destroy()
            return
        job = self.app.config_mgr.jobs.get(self._running_id) if self._running_id else None
        name = job.name if job else "A backup"
        if not messagebox.askyesno(
                "Quit", f"{name} is still running.\n\nStop it and quit? The run is recorded as "
                        "failed.\n\nNo keeps savesheet open and the backup running."):
            return
        self._closing = True
        self._on_clear_queue()
        self.append_log(f"[QUIT] Stopping {name} before closing\n")
        self.app.executor.cancel()
        self._close_when_stopped(time.monotonic() + self.CLOSE_WAIT_SECONDS)

    def _close_when_stopped(self, deadline: float) -> None:
        # Wait for the executor's thread, so the run ends its log and records itself as
        # failed instead of vanishing with the window.
        if self.app.executor.is_running and time.monotonic() < deadline:
            self.after(200, self._close_when_stopped, deadline)
            return
        self.winfo_toplevel().destroy()

    def _on_add_device(self) -> None:
        from .device_wizard import DeviceWizard
        DeviceWizard(self.winfo_toplevel(), self.app, on_save=self.refresh_job_list)

    def _on_debug_tools(self) -> None:
        from .debug_dialog import DebugDialog
        DebugDialog(self.winfo_toplevel(), self.app)

    def _on_edit_selected(self) -> None:
        job_id = self._get_selected_job_id()
        if not job_id:
            return
        job = self.app.config_mgr.jobs.get(job_id)
        if not job:
            return
        from .job_editor import JobEditor
        JobEditor(self.winfo_toplevel(), self.app, job=job, on_save=self.refresh_job_list)

    def _on_delete_selected(self) -> None:
        job_id = self._get_selected_job_id()
        if not job_id:
            return
        job = self.app.config_mgr.jobs.get(job_id)
        if not job:
            return
        if job_id == self._running_id:
            messagebox.showwarning("Delete Job", f"'{job.name}' is running. Stop it first.")
            return
        if messagebox.askyesno("Delete Job", f"Delete '{job.name}'?"):
            try:
                self.app.config_mgr.delete_job(job_id)
            except OSError as e:
                messagebox.showerror("Delete Job", f"'{job.name}' was not deleted:\n{e}")
                return
            if job_id in self._queue:
                self._queue.remove(job_id)
                self._queue_accepted.pop(job_id, None)
            self.refresh_job_list()

    def _on_right_click(self, event: tk.Event) -> None:
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item)
            # Only show context menu for job items, not group headers
            job_id = self._get_selected_job_id()
            if job_id:
                busy = job_id == self._running_id
                queued = job_id in self._queue
                self._context_menu.entryconfigure(
                    "Run", state=tk.DISABLED if busy or queued else tk.NORMAL)
                self._context_menu.entryconfigure(
                    "Add to queue", state=tk.DISABLED if busy or queued else tk.NORMAL)
                self._context_menu.entryconfigure(
                    "Remove from queue", state=tk.NORMAL if queued else tk.DISABLED)
                self._context_menu.post(event.x_root, event.y_root)

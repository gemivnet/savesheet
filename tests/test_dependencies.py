import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from backup_manager.config import Job
from backup_manager.history import JobHistory

try:
    from backup_manager.ui import main_frame
except ImportError:  # no tkinter in this Python
    main_frame = None


def ago(hours):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")


@unittest.skipIf(main_frame is None, "tkinter is not available")
class Dependencies(unittest.TestCase):
    """The queue and the Depends On check, without a display."""

    def frame(self, phone_hours_ago):
        f = main_frame.MainFrame.__new__(main_frame.MainFrame)
        jobs = {"phone": Job(id="phone", name="Phone", type="adbsync"),
                "mirror": Job(id="mirror", name="Mirror", type="rclone", depends_on=["phone"])}
        self.phone = JobHistory(ago(phone_hours_ago), ago(phone_hours_ago), "success", 1)
        history = {"phone": self.phone}
        f.app = mock.Mock()
        f.app.config_mgr.jobs = jobs
        f.app.history_mgr.get = lambda j: history.get(j, JobHistory())
        f.app.job_changed = lambda j: j.id in self.changed
        f.app.executor.is_running = False
        self.changed = set()
        f._queue, f._queue_accepted, f._skipped, f._job_items = [], {}, set(), {}
        f._queued_at = {}
        f._session_completed = {"phone"}   # only the code before this fix reads it
        f._running_id, f._next_pending, f._closing = "slow", False, False
        self.ran = []
        for name in ("append_log", "refresh_job_list"):
            setattr(f, name, mock.Mock())
        f._run_job = self.ran.append
        return f

    def test_a_success_days_ago_in_a_window_left_open_is_not_fresh(self):
        f = self.frame(phone_hours_ago=72)
        self.assertEqual([d for d, _ in f._dependency_problems(f.app.config_mgr.jobs["mirror"])], ["phone"])

    def test_a_job_edited_after_it_ran_in_this_window_is_a_problem(self):
        f = self.frame(phone_hours_ago=1)
        self.changed.add("phone")
        self.assertEqual([d for d, _ in f._dependency_problems(f.app.config_mgr.jobs["mirror"])], ["phone"])

    def queue_behind_a_long_job(self, f):
        f._enqueue("mirror")
        self.assertEqual(f._queue, ["mirror"])
        for attr in ("last_success", "last_attempt"):   # ten hours go by
            setattr(self.phone, attr, ago(30))
        f._queued_at = {k: v - timedelta(hours=10) for k, v in f._queued_at.items()}
        f._running_id = None
        f._session_completed = set()

    def test_waiting_behind_a_long_job_does_not_skip_the_next_one(self):
        f = self.frame(phone_hours_ago=20)
        self.queue_behind_a_long_job(f)
        f._start_next_queued()
        self.assertEqual(self.ran, ["mirror"])

    def test_a_dependency_that_failed_while_it_waited_still_skips_it(self):
        f = self.frame(phone_hours_ago=20)
        self.queue_behind_a_long_job(f)
        self.phone.last_status = "failed"
        f._start_next_queued()
        self.assertEqual(self.ran, [])
        self.assertIn("mirror", f._skipped)


if __name__ == "__main__":
    unittest.main()

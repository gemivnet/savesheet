import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from backup_manager.config import Job
from backup_manager.history import JobHistory

try:
    from backup_manager.ui import main_frame
except ImportError:  # no tkinter in this Python
    main_frame = None


@unittest.skipIf(main_frame is None, "tkinter is not available")
class Status(unittest.TestCase):
    def status(self, last_status, hours_ago, changed=False):
        when = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat(timespec="seconds")
        f = main_frame.MainFrame.__new__(main_frame.MainFrame)
        f.app = mock.Mock()
        f.app.job_changed.return_value = changed
        f.app.history_mgr.get.return_value = JobHistory(when, when, last_status, 1)
        return f._job_status(Job(id="j", name="J", type="script"))[0]

    def test_a_failure_stays_until_the_job_succeeds(self):
        self.assertEqual(self.status("failed", 1), "Failed")
        self.assertEqual(self.status("failed", 72), "Failed")

    def test_a_changed_job_that_then_fails_shows_the_failure(self):
        self.assertEqual(self.status("failed", 1, changed=True), "Failed")
        self.assertEqual(self.status("success", 1, changed=True), "Re-run")

    def test_a_success_is_green_for_a_day(self):
        self.assertEqual(self.status("success", 1), "Done")
        self.assertEqual(self.status("success", 72), "Idle")


if __name__ == "__main__":
    unittest.main()

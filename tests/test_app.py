import unittest
from unittest import mock

try:
    from backup_manager import app
except ImportError:  # no tkinter in this Python
    app = None


@unittest.skipIf(app is None, "tkinter is not available")
class OnComplete(unittest.TestCase):
    def fake_app(self):
        a = mock.Mock()
        a._run_fingerprints = {"j": "fp1"}
        a.history_mgr.record.side_effect = OSError(64, "The specified network name is no longer available")
        a.root.after = lambda ms, fn, *args: fn(*args)
        return a

    def test_history_that_cannot_be_saved_still_ends_the_job_in_the_window(self):
        a = self.fake_app()
        app.App._on_complete(a, "j", "success", 5)
        a.main_frame.on_job_complete.assert_called_once_with("j", "success", 5)
        a.fingerprints.set.assert_called_once_with("j", "fp1")
        warning = a._on_output.call_args[0][0]
        self.assertIn("Could not save the backup history", warning)


if __name__ == "__main__":
    unittest.main()

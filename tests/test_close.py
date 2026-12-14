import unittest
from unittest import mock

try:
    from backup_manager.ui import main_frame
except ImportError:  # no tkinter in this Python
    main_frame = None


class FakeExecutor:
    def __init__(self, running):
        self.is_running = running
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


class FakeFrame:
    """Just what MainFrame.on_close touches, so it runs without a display."""
    CLOSE_WAIT_SECONDS = 20

    def __init__(self, running=False, queue=()):
        self._closing = False
        self._queue = list(queue)
        self._running_id = "slow" if running else None
        self.app = mock.Mock()
        self.app.executor = FakeExecutor(running)
        self.app.config_mgr.jobs = {"slow": mock.Mock()}
        self.app.config_mgr.jobs["slow"].name = "Slow Sync"
        self.root = mock.Mock()
        self.scheduled = []
        self.log = []

    def winfo_toplevel(self):
        return self.root

    def after(self, ms, fn, *args):
        self.scheduled.append((fn, args))

    def append_log(self, text):
        self.log.append(text)

    def _on_clear_queue(self):
        self._queue.clear()

    def on_close(self):
        main_frame.MainFrame.on_close(self)

    def _close_when_stopped(self, deadline):
        main_frame.MainFrame._close_when_stopped(self, deadline)

    def run_scheduled(self):
        while self.scheduled:
            fn, args = self.scheduled.pop(0)
            fn(*args)


@unittest.skipIf(main_frame is None, "tkinter is not available")
class CloseWindow(unittest.TestCase):
    def ask(self, answer):
        return mock.patch.object(main_frame.messagebox, "askyesno", return_value=answer)

    def test_idle_closes_without_asking(self):
        f = FakeFrame()
        with self.ask(False) as ask:
            f.on_close()
        ask.assert_not_called()
        f.root.destroy.assert_called_once()

    def test_idle_with_a_queue_asks_and_no_keeps_it_open(self):
        f = FakeFrame(queue=["a", "b"])
        with self.ask(False) as ask:
            f.on_close()
        self.assertIn("2 queued jobs", ask.call_args[0][1])
        f.root.destroy.assert_not_called()
        self.assertEqual(f._queue, ["a", "b"])

    def test_running_and_no_leaves_the_backup_alone(self):
        f = FakeFrame(running=True, queue=["a"])
        with self.ask(False) as ask:
            f.on_close()
        self.assertIn("Slow Sync is still running", ask.call_args[0][1])
        self.assertFalse(f.app.executor.cancelled)
        self.assertFalse(f._closing)
        self.assertEqual(f._queue, ["a"])
        f.root.destroy.assert_not_called()

    def test_running_and_yes_stops_it_then_closes_once_it_has_ended(self):
        f = FakeFrame(running=True, queue=["a"])
        with self.ask(True):
            f.on_close()
        self.assertTrue(f.app.executor.cancelled)
        self.assertTrue(f._closing)
        self.assertEqual(f._queue, [])
        f.root.destroy.assert_not_called()      # still winding down
        fn, args = f.scheduled.pop(0)
        fn(*args)                               # next poll: still running
        f.root.destroy.assert_not_called()
        f.app.executor.is_running = False       # the run has recorded itself and ended
        f.run_scheduled()
        f.root.destroy.assert_called_once()

    def test_gives_up_waiting_at_the_deadline(self):
        f = FakeFrame(running=True)
        with self.ask(True), mock.patch.object(main_frame.time, "monotonic", side_effect=[0, 100]):
            f.on_close()
            f.run_scheduled()
        f.root.destroy.assert_called_once()

    def test_a_second_close_while_stopping_does_nothing(self):
        f = FakeFrame(running=True)
        with self.ask(True) as ask:
            f.on_close()
            f.on_close()
        self.assertEqual(ask.call_count, 1)


if __name__ == "__main__":
    unittest.main()

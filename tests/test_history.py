import builtins
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from backup_manager.history import HistoryManager


class History(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "backup_history.yaml"

    def test_round_trip(self):
        h = HistoryManager(self.path)
        h.record("a", "success", 12)
        h.record("b", "failed", 3)
        again = HistoryManager(self.path)
        again.load()
        self.assertEqual(again.get("a").last_status, "success")
        self.assertEqual(again.get("a").last_duration_seconds, 12)
        self.assertIsNotNone(again.get("a").last_success)
        self.assertEqual(again.get("b").last_status, "failed")
        self.assertIsNone(again.get("b").last_success)

    def test_a_write_cut_off_part_way_leaves_the_old_file_whole(self):
        h = HistoryManager(self.path)
        h.record("a", "success", 12)
        before = self.path.read_text(encoding="utf-8")

        real_open = builtins.open

        def share_drops(file, mode="r", *args, **kwargs):
            if "w" in mode and Path(file).name.startswith("backup_history"):
                f = real_open(file, mode, *args, **kwargs)
                f.write("a:\n  last_su")
                f.close()
                raise OSError(64, "The specified network name is no longer available")
            return real_open(file, mode, *args, **kwargs)

        with mock.patch("builtins.open", share_drops):
            with self.assertRaises(OSError):
                h.record("b", "success", 1)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)
        HistoryManager(self.path).load()   # still loads

        h.record("c", "failed", 2)           # the next save carries the one that was missed
        again = HistoryManager(self.path)
        again.load()
        self.assertEqual({j: again.get(j).last_status for j in "abc"},
                         {"a": "success", "b": "success", "c": "failed"})


    def test_load_survives_a_damaged_file(self):
        m = HistoryManager(self.path)
        self.path.write_text("good:\n  last_status: ok\nbad: just a string\n", encoding="utf-8")
        m.load()
        self.assertEqual(m.get("good").last_status, "ok")
        self.assertEqual(m.get("bad").last_status, "never")
        for damaged in ("- a\n- b\n", "a: [unclosed\n"):
            self.path.write_text(damaged, encoding="utf-8")
            m.load()

    def test_a_run_that_was_cut_off_shows_as_failed_at_the_next_start(self):
        h = HistoryManager(self.path)
        h.record("a", "success", 12)
        good = h.get("a").last_success
        h.start("a")                          # the PC dies here
        again = HistoryManager(self.path)
        again.load()
        self.assertEqual(again.get("a").last_status, "failed")
        self.assertEqual(again.get("a").last_success, good)

    def test_a_run_that_ends_is_not_seen_as_cut_off(self):
        h = HistoryManager(self.path)
        h.start("a")
        h.record("a", "success", 1)
        again = HistoryManager(self.path)
        again.load()
        self.assertEqual(again.get("a").last_status, "success")

    def test_a_second_window_does_not_put_back_an_older_success(self):
        h = HistoryManager(self.path)
        h.record("a", "success", 1)
        other = HistoryManager(self.path)
        other.load()
        with mock.patch("backup_manager.history.datetime") as later:
            later.now.return_value = datetime.now(timezone.utc) + timedelta(minutes=5)
            h.record("a", "failed", 1)
        other.record("b", "success", 1)
        again = HistoryManager(self.path)
        again.load()
        self.assertEqual({j: again.get(j).last_status for j in "ab"}, {"a": "failed", "b": "success"})


if __name__ == "__main__":
    unittest.main()

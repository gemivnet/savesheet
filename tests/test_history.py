import builtins
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()


def test_load_survives_damaged_file(tmp_path):
    from backup_manager.history import HistoryManager
    p = tmp_path / "h.yaml"
    p.write_text("good:\n  last_status: ok\nbad: just a string\n", encoding="utf-8")
    m = HistoryManager(p)
    m.load()
    assert m.get("good").last_status == "ok"
    assert m.get("bad").last_status == "never"
    p.write_text("- a\n- b\n", encoding="utf-8")
    m.load()
    p.write_text("a: [unclosed\n", encoding="utf-8")
    m.load()

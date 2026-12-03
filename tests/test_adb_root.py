import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backup_manager import adb_root

NEW = b"new state"
MTIME = 1_800_000_000


def fake_adb(data=NEW, info=None):
    info = info if info is not None else f"{len(NEW)} {MTIME} {hashlib.md5(NEW).hexdigest()} -"

    def run(adb, *args, timeout=0):
        if args[0] == "pull":
            Path(args[2]).write_bytes(data)
        elif args[0] == "shell" and args[1].startswith("cat "):
            return info
        return "adb-root-done"
    return mock.patch.object(adb_root, "_adb", side_effect=run)


class Fetch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.local = Path(self.tmp.name) / "sub" / "a.sav"

    def fetch(self, **kw):
        with fake_adb(**kw):
            return adb_root.fetch("adb", [("/s/a.sav", self.local)], "latin-1")

    def existing(self, data, mtime):
        self.local.parent.mkdir()
        self.local.write_bytes(data)
        os.utime(self.local, (mtime, mtime))

    def test_copies_with_the_device_date(self):
        self.assertEqual(self.fetch(), {})
        self.assertEqual(self.local.read_bytes(), NEW)
        self.assertEqual(int(self.local.stat().st_mtime), MTIME)

    def test_corrupt_pull_keeps_the_old_copy(self):
        self.existing(b"old", MTIME - 100)
        self.assertIn("/s/a.sav", self.fetch(data=b"bad state"))
        self.assertEqual(self.local.read_bytes(), b"old")
        self.assertEqual(list(self.local.parent.iterdir()), [self.local])

    def test_current_copy_is_left_alone(self):
        self.existing(NEW, MTIME)
        with fake_adb() as adb:
            self.assertEqual(adb_root.fetch("adb", [("/s/a.sav", self.local)], "latin-1"), {})
        self.assertFalse(any(c.args[1] == "pull" for c in adb.call_args_list))

    def test_cut_short_copy_is_replaced(self):
        self.existing(b"", MTIME + 100)
        self.assertEqual(self.fetch(), {})
        self.assertEqual(self.local.read_bytes(), NEW)

    def test_file_root_could_not_copy_fails(self):
        self.assertIn("/s/a.sav", self.fetch(info=""))


class StageScript(unittest.TestCase):
    def test_quotes_names_and_keeps_their_bytes(self):
        s = adb_root.stage_script(["/s/it's é.sav".encode().decode("latin-1")], "latin-1")
        self.assertIn("é".encode(), s)
        self.assertIn(b"""'/s/it'"'"'s""", s)


if __name__ == "__main__":
    unittest.main()

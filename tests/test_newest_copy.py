import contextlib
import io
import os
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

from backup_manager import newest_copy


class NewestCopy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src, self.dest = Path(tmp.name) / "src", Path(tmp.name) / "dest"
        self.src.mkdir()
        self.payload = Path(tmp.name) / "payload"
        self.payload.write_bytes(os.urandom(200_000))

    def backup(self, name, hours_old, keep_bytes=None):
        path = self.src / name
        with tarfile.open(path, "w") as t:
            t.add(self.payload, "homeassistant.tar.gz")
        if keep_bytes:
            os.truncate(path, keep_bytes)
        when = time.time() - hours_old * 3600
        os.utime(path, (when, when))

    def run_it(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = newest_copy.main(["--src", str(self.src), "--glob", "b*.tar", "--dest", str(self.dest)])
        return code, sorted(p.name for p in self.dest.glob("*")), out.getvalue()

    def test_the_newest_is_copied(self):
        self.backup("b1.tar", 30)
        self.backup("b2.tar", 5)
        self.assertEqual(self.run_it()[:2], (0, ["b2.tar"]))

    def test_a_newest_backup_cut_short_fails_and_the_one_before_is_copied(self):
        self.backup("b1.tar", 30)
        self.backup("b2.tar", 5, keep_bytes=90_000)
        code, kept, out = self.run_it()
        self.assertEqual((code, kept), (1, ["b1.tar"]), out)

    def test_a_writer_that_died_part_way_is_noticed(self):
        # The header is there for the first file and not for the second, as Home Assistant leaves it.
        self.backup("b1.tar", 30)
        self.backup("b2.tar", 5)
        b2 = self.src / "b2.tar"
        with tarfile.open(b2) as t:
            end = t.getmembers() and t.offset
        for tail in (b"", b"half a header", bytes(range(256)) * 8):
            data = b2.read_bytes()[:end] + tail
            b2.write_bytes(data)
            os.utime(b2, (time.time() - 3600,) * 2)
            self.assertEqual(self.run_it()[:2], (1, ["b1.tar"]), tail[:5])

    def test_only_damaged_backups_copy_nothing(self):
        self.backup("b1.tar", 5, keep_bytes=90_000)
        self.assertEqual(self.run_it()[:2], (1, []))


if __name__ == "__main__":
    unittest.main()

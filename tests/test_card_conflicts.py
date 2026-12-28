import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backup_manager import card_conflicts

BATCH = """<FreeFileSync><Synchronize><Differences LeftOnly="right" LeftNewer="none"/></Synchronize>
<FolderPairs><Pair><Left>{left}</Left><Right>{right}</Right></Pair></FolderPairs></FreeFileSync>"""


class CardConflicts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.card, self.dest = Path(tmp.name) / "card", Path(tmp.name) / "dest"
        (self.card / "clips").mkdir(parents=True)
        (self.dest / "clips").mkdir(parents=True)
        (self.card / "clips" / "C0001.MP4").write_bytes(b"the new clip")
        (self.dest / "clips" / "C0001.MP4").write_bytes(b"an older one")
        os.utime(self.dest / "clips" / "C0001.MP4", (1_000_000_000, 1_000_000_000))
        self.batch = Path(tmp.name) / "camera.ffs_batch"
        self.batch.write_text(BATCH.format(left=self.card, right=self.dest))

    def run_main(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = card_conflicts.main([str(self.batch)])
        return code, out.getvalue()

    def test_a_new_clip_with_a_taken_name_is_saved_beside_the_old_one(self):
        code, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(sorted(p.read_bytes() for p in (self.dest / "clips").iterdir()),
                         [b"an older one", b"the new clip"])

    def test_a_card_gone_before_the_check_fails(self):
        shutil.rmtree(self.card)
        code, out = self.run_main()
        self.assertEqual(code, 1, out)

    def test_a_card_without_one_of_the_folders_is_not_a_failure(self):
        pair = "<Pair><Left>{}</Left><Right>{}</Right></Pair>".format(self.card / "none", self.dest)
        self.batch.write_text(self.batch.read_text().replace("<FolderPairs>", "<FolderPairs>" + pair))
        code, out = self.run_main()
        self.assertEqual(code, 0, out)

    def test_a_folder_that_cannot_be_listed_fails(self):
        real = os.scandir

        def scandir(path="."):
            if str(path) == str(self.card / "clips"):
                raise OSError(21, "The device is not ready", str(path))
            return real(path)

        with mock.patch("os.scandir", scandir):
            code, out = self.run_main()
        self.assertEqual(code, 1, out)


if __name__ == "__main__":
    unittest.main()

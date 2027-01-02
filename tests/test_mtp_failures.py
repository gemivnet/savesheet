import shlex
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backup_manager.config import Job, ToolPaths
from backup_manager.executor import JobExecutor

# What MediaDeviceCopier 0.7.1 prints. Lost files or not, it exits 0.
OK = "\\Internal Storage\\202611_a\\IMG_0001.HEIC...skipped (already exists)\n"
LOST = ("\\Internal Storage\\202611_a\\{0}...[Standard] COM-Error:0x8007001F (5ms) [All-Strategies-Failed] "
        "WARNING: File copy failed with error: Failed to download file after trying all available methods: "
        "\\Internal Storage\\202611_a\\{0}. File will be skipped: \\Internal Storage\\202611_a\\{0}\n"
        "skipped (unsupported file type)\n")
NAMELESS = LOST.format("")


class MtpFailures(unittest.TestCase):
    def run_output(self, text, job_type="mtp"):
        with tempfile.TemporaryDirectory() as tmp:
            printed = Path(tmp) / "out.txt"
            printed.write_text(text + "Done, copied 0B, skipped 0B\n", encoding="utf-8")
            out, done = [], []
            ex = JobExecutor(ToolPaths(), Path(tmp), out.append, lambda *a: done.append(a[1]))
            with mock.patch.object(ex, "_build_commands", return_value=[f": download-files; cat {shlex.quote(str(printed))}"]):
                ex._execute(Job(id="tablet", name="Tablet", type=job_type))
            return done, "".join(out)

    def test_a_file_the_tool_could_not_copy_fails_the_job(self):
        done, out = self.run_output(OK + LOST.format("IMG_0002.HEIC") + LOST.format("IMG_0003.MOV"))
        self.assertEqual(done, ["failed"])
        self.assertIn("2 file(s) were not copied", out)
        self.assertIn("IMG_0003.MOV", out.rsplit("were not copied", 1)[1])

    def test_a_clean_run_still_succeeds(self):
        self.assertEqual(self.run_output(OK)[0], ["success"])

    def test_a_nameless_device_object_is_not_a_lost_file(self):
        self.assertEqual(self.run_output(OK + NAMELESS)[0], ["success"])

    def test_a_locked_phone_that_shows_no_files_is_a_failure(self):
        done, out = self.run_output("Found 0 subfolders.\nCopying 0 files...\n")
        self.assertEqual(done, ["failed"])
        self.assertIn("no files at all", out)

    def test_an_empty_folder_beside_full_ones_is_fine(self):
        self.assertEqual(self.run_output("Copying 1 files...\n" + OK + "Copying 0 files...\n")[0], ["success"])

    def test_other_job_types_are_not_judged_by_their_output(self):
        self.assertEqual(self.run_output(LOST.format("a.jpg"), "script")[0], ["success"])


if __name__ == "__main__":
    unittest.main()

"""rclone jobs against a stand-in rclone that lists real folders and prints what it is told to."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from backup_manager.config import Job, ToolPaths
from backup_manager.executor import JobExecutor, without_secrets
from backup_manager.fingerprint import job_fingerprint

FAKE = """#!/bin/sh
echo "$@" >> "$0.calls"
case "$1" in
  lsf) cat "$0.remote" 2>/dev/null; exit $(cat "$0.lsf_exit" 2>/dev/null || echo 0) ;;
esac
cat "$0.prints" 2>/dev/null
exit 0
"""


@unittest.skipIf(os.name == "nt", "the stand-in is a shell script")
class RcloneJobs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.rclone = self.dir / "rclone"
        self.rclone.write_text(FAKE)
        self.rclone.chmod(0o755)
        self.full, self.empty = self.dir / "full", self.dir / "empty"
        self.full.mkdir()
        self.empty.mkdir()
        (self.full / "a.txt").write_text("a")

    def given(self, what, text):
        Path(f"{self.rclone}.{what}").write_text(text)

    def run_job(self, **settings):
        out, done = [], []
        ex = JobExecutor(ToolPaths(rclone=str(self.rclone)), self.dir, out.append,
                         lambda *a: done.append(a[1]), log_dir=self.dir / "logs")
        ex._execute(Job(id="j", name="J", type="rclone", **settings))
        calls = Path(f"{self.rclone}.calls")
        return done, "".join(out), calls.read_text() if calls.exists() else ""

    def test_an_empty_source_is_not_a_backup(self):
        done, out, calls = self.run_job(source=str(self.empty), destination="d")
        self.assertEqual(done, ["failed"])
        self.assertIn(f"{self.empty} is empty", out)
        self.assertNotIn("copy", calls)

    def test_one_empty_folder_fails_the_job_but_the_others_are_copied(self):
        done, _, calls = self.run_job(parts=[{"source": str(self.empty), "destination": "d1"},
                                             {"source": str(self.full), "destination": "d2"}])
        self.assertEqual(done, ["failed"])
        self.assertIn(f"copy {self.full} d2", calls)

    def test_an_empty_cloud_folder_fails_too_and_is_listed_with_the_jobs_flags(self):
        done, _, calls = self.run_job(source="tablet:/home", destination="d", flags={"sftp-thing": "x"})
        self.assertEqual(done, ["failed"])
        self.assertIn("lsf --max-depth 1 tablet:/home --sftp-thing x", calls)

    def test_a_remote_that_cannot_be_listed_is_left_to_the_copy_to_report(self):
        self.given("lsf_exit", "1")
        self.assertIn("copy tablet:/home", self.run_job(source="tablet:/home", destination="d")[2])

    def copies(self, calls):
        return [c for c in calls.splitlines() if c.startswith("copy")]

    def test_a_remote_is_also_copied_by_date_because_checksum_hides_edited_google_docs(self):
        self.given("remote", "doc.docx\n")
        calls = self.copies(self.run_job(source="drive:", destination="d", flags={"checksum": True})[2])
        self.assertEqual(["--checksum" in c for c in calls], [True, False])
        stamps = [c.split("--suffix ")[1].split()[0] for c in calls]
        self.assertNotEqual(*stamps)   # or the second pass overwrites what the first put aside
        Path(f"{self.rclone}.calls").unlink()
        calls = self.copies(self.run_job(source=str(self.full), destination="d", flags={"checksum": True})[2])
        self.assertEqual(["--checksum" in c for c in calls], [True])

    def test_the_pass_by_date_runs_even_if_the_first_pass_failed(self):
        self.given("remote", "doc.docx\n")
        self.rclone.write_text(FAKE.replace("lsf)", "copy) exit 1 ;;\n  lsf)", 1))
        done, _, calls = self.run_job(source="drive:", destination="d", flags={"checksum": True})
        self.assertEqual((done, len(self.copies(calls))), (["failed"], 2))

    def test_stop_during_the_listing_ends_it_and_starts_no_copy(self):
        self.rclone.write_text(FAKE.replace("lsf) ", "lsf) exec sleep 20 ;;\n  none) "))
        ex = JobExecutor(ToolPaths(rclone=str(self.rclone)), self.dir, lambda t: None,
                         lambda *a: done.append(a[1]), log_dir=self.dir / "logs")
        done = []
        ex.run_job(Job(id="j", name="J", type="rclone", source="drive:", destination="d"))
        time.sleep(0.5)
        ex.cancel()
        ex._thread.join(5)
        self.assertFalse(ex.is_running)
        self.assertEqual(done, ["failed"])
        self.assertEqual(self.copies(Path(f"{self.rclone}.calls").read_text()), [])

    def test_an_empty_destination_is_pointed_out(self):
        dest = self.dir / "mirror"
        done, out, _ = self.run_job(source=str(self.full), destination=str(dest))
        self.assertEqual(done, ["success"])
        self.assertIn(f"{dest} was empty or missing", out)
        dest.mkdir()
        (dest / "a.txt").write_text("a")
        self.assertNotIn("was empty", self.run_job(source=str(self.full), destination=str(dest))[1])

    def test_left_out_files_are_named_when_a_folder_failed_too(self):
        self.given("prints", "NOTICE: x/b: Duplicate directory found in source - ignoring\n")
        done, out, _ = self.run_job(parts=[{"source": str(self.empty), "destination": "d1"},
                                           {"source": str(self.full), "destination": "d2"}])
        self.assertEqual(done, ["failed"])
        self.assertIn("1 item(s) were NOT copied", out)

    def test_every_way_of_writing_a_password_is_masked(self):
        for cmd in ('"rclone" config create t sftp pass hunter2 user root', '"rclone" config create t sftp "pass=hunter2 two"',
                    '"rclone" config create t sftp pass="hunter2 two"', '"rclone" copy a b --sftp-pass hunter2'):
            logged = without_secrets(cmd)
            self.assertNotIn("hunter2", logged)
            self.assertNotIn("two", logged)
        flag = '"rclone" lsf r: --sftp-ask-password --transfers 4'
        self.assertEqual(without_secrets(flag), flag)
        plain = '"rclone" copy "G:\\pass 1" "D:\\key files" --sftp-host-key-algorithms ssh-ed25519'
        self.assertEqual(without_secrets(plain), plain)

    def test_only_remote_checksum_jobs_changed_form(self):
        def fp(**kw):
            return job_fingerprint(Job(id="j", name="J", type="rclone", destination="d", **kw), self.dir)
        # The value the version before this one computed for the same job.
        self.assertEqual(fp(source="G:\\Files", flags={"checksum": True}), "fe0a37a4c3bcfdcd")
        self.assertNotEqual(fp(source="drive:", flags={"checksum": True}), "f869454979ac5046")

    def test_a_file_left_out_for_its_name_is_said_at_the_end(self):
        self.given("prints", "2026/12/02 12:00:34 NOTICE: Untitled.docx: Duplicate object found in source - ignoring\n" * 3)
        done, out, _ = self.run_job(source=str(self.full), destination="d")
        self.assertEqual(done, ["success"])
        self.assertIn("1 item(s) were NOT copied", out)
        self.assertIn("  Untitled.docx\n", out)

    def test_a_password_is_not_written_to_the_log(self):
        secret = "N0tArealPassw0rd"
        _, out, calls = self.run_job(source=str(self.full), destination="d",
                                     rclone_config_create=f"tablet sftp user=root pass={secret} --obscure")
        self.assertIn(secret, calls)
        self.assertNotIn(secret, out)
        self.assertNotIn(secret, next((self.dir / "logs").iterdir()).read_text())


if __name__ == "__main__":
    unittest.main()

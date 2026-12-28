"""The .ps1 jobs against stand-in tools. Skipped where there is no `pwsh`."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PWSH = shutil.which("pwsh")
DOC = "11111111-2222-3333-4444-555555555555"


@unittest.skipIf(PWSH is None or os.name == "nt", "needs pwsh and sh")
class Scripts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def tool(self, path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)
        return path

    def run_ps(self, script, *args):
        r = subprocess.run([PWSH, "-NoProfile", "-File", str(script), *map(str, args)],
                           capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr

    # --- rcu_export ---
    def rcu(self, modified, export):
        exe = self.tool(self.dir / "rcu", f"""
case "$*" in
  *--list-documents*) printf '{DOC}\\tNotes\\t{modified}\\tnotebook\\n' ;;
  *) for last; do :; done; {export} ;;
esac
""")
        return self.run_ps(REPO / "rcu_export.ps1", "-RcuExe", exe, "-OutDir", self.dir / "out",
                           "-XochitlDir", self.dir / "none")

    def exported(self):
        return next((self.dir / "out").glob("Notes*.rmdoc")).read_text().strip()

    def test_an_edited_notebook_that_does_not_export_fails_and_is_tried_again(self):
        write = "i=0; while [ $i -lt 200 ]; do echo {0}{0}{0}{0}{0}; i=$((i+1)); done > \"$last\""
        code, out = self.rcu("day1", write.format("old"))
        self.assertEqual(code, 0, out)
        code, out = self.rcu("day2", "echo 'Connection refused'; exit 1")
        self.assertEqual(code, 1, out)
        self.assertIn("old", self.exported())
        code, out = self.rcu("day2", write.format("new"))
        self.assertEqual(code, 0, out)
        self.assertIn("new", self.exported())

    # --- sigtop_export ---
    def test_sigtop_dying_without_a_word_is_a_failure(self):
        (self.dir / "signal").mkdir()
        exe = self.tool(self.dir / "sigtop", "exit 5\n")
        code, out = self.run_ps(REPO / "sigtop_export.ps1", "-SigtopExe", exe, "-OutDir", self.dir / "out",
                                "-SignalDir", self.dir / "signal", "-SkipMessages")
        self.assertEqual(code, 1, out)

    # --- glacier_backup ---
    def glacier(self, lsf="", copy="exit 0"):
        app = self.dir / "app"
        shutil.copytree(REPO / "tools" / "glacier", app / "tools" / "glacier", dirs_exist_ok=True)
        shutil.copy(REPO / "glacier_backup.ps1", app)
        (app / ".env").write_text("RCLONE_CONFIG_GLACIER_ACCESS_KEY_ID=x\n")
        (self.dir / "files" / "Docs").mkdir(parents=True, exist_ok=True)
        (self.dir / "files" / "Docs" / "a.txt").write_text("a")
        self.tool(app / "rclone" / "rclone.exe", f"""
echo "$*" >> "{self.dir}/calls"
case "$1" in
  listremotes) echo glacier: ;;
  lsf) {lsf or ':'} ;;
  copyto) {copy} ;;
esac
""")
        code, out = self.run_ps(app / "glacier_backup.ps1", "-SourceRoot", self.dir / "files",
                                "-Staging", self.dir / "staging")
        return code, out, app / "glacier-unfinished.txt"

    def test_a_run_that_failed_resumes_in_its_own_bucket_on_a_later_day(self):
        code, out, unfinished = self.glacier(copy="exit 1")
        self.assertEqual(code, 1, out)
        self.assertTrue(unfinished.read_text().startswith("backup-"))
        unfinished.write_text("backup-2020-01-01\n")     # it was started on another day
        (self.dir / "calls").unlink()
        code, out, unfinished = self.glacier()
        self.assertEqual(code, 0, out)
        self.assertIn("glacier:backup-2020-01-01/Docs.tar", (self.dir / "calls").read_text())
        self.assertFalse(unfinished.exists())

    def test_an_old_unfinished_run_is_not_resumed(self):
        _, _, unfinished = self.glacier(copy="exit 1")
        unfinished.write_text("backup-2020-01-01\n")
        os.utime(unfinished, (1_600_000_000, 1_600_000_000))
        (self.dir / "calls").unlink()
        code, out, _ = self.glacier()
        self.assertEqual(code, 0, out)
        self.assertNotIn("backup-2020-01-01", (self.dir / "calls").read_text())

    def test_a_bucket_that_cannot_be_listed_uploads_nothing(self):
        code, out, _ = self.glacier(lsf="exit 1")
        self.assertEqual(code, 1, out)
        self.assertNotIn("copyto", (self.dir / "calls").read_text())


if __name__ == "__main__":
    unittest.main()

import fnmatch
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from backup_manager import adb_pull


def shell_result(stdout: str, code: int = 0):
    return subprocess.CompletedProcess([], code, stdout.encode(), b"")


class FnmatchLiteral(unittest.TestCase):
    def test_matches_only_itself(self):
        name = "saves/Zelda [USA] (v1.1)*?.srm"
        pat = fnmatch.translate(adb_pull.fnmatch_literal(name))
        import re
        self.assertTrue(re.match(pat, name))
        self.assertFalse(re.match(pat, "saves/Zelda U (v1.1)x!.srm"))


class UnreadableFiles(unittest.TestCase):
    def test_lists_files_before_the_marker(self):
        out = "/s/a.sav\r\n/s/b c.sav\r\nadb-pull-scan-done\r\n"
        with mock.patch("subprocess.run", return_value=shell_result(out)):
            self.assertEqual(adb_pull.unreadable_files("adb", "/s/", "utf-8"), ["/s/a.sav", "/s/b c.sav"])

    def test_missing_marker_is_an_error_not_an_empty_list(self):
        with mock.patch("subprocess.run", return_value=shell_result("")):
            with self.assertRaises(RuntimeError):
                adb_pull.unreadable_files("adb", "/s/", "utf-8")

    def test_adb_failure_is_an_error(self):
        with mock.patch("subprocess.run", return_value=shell_result("adb-pull-scan-done\n", 1)):
            with self.assertRaises(RuntimeError):
                adb_pull.unreadable_files("adb", "/s/", "utf-8")


class Main(unittest.TestCase):
    ARGS = ["--adbsync", "adbsync", "--adb", "adb", "--source", "/s/", "--dest", "D",
            "--exclude", "*/cheats/*"]

    def run_main(self, unreadable, adbsync_code=0, verify_code=0, root=None):
        with mock.patch.object(adb_pull, "unreadable_files", return_value=unreadable), \
             mock.patch.object(adb_pull.adb_root, "available", return_value=root is not None), \
             mock.patch.object(adb_pull.adb_root, "fetch", return_value=root), \
             mock.patch("subprocess.call", return_value=adbsync_code) as call, \
             mock.patch.object(adb_pull.adb_verify, "main", return_value=verify_code) as verify:
            code = adb_pull.main(self.ARGS)
        return code, call, verify

    def test_all_readable_runs_adbsync_and_verify(self):
        code, call, verify = self.run_main([])
        self.assertEqual(code, 0)
        cmd = call.call_args[0][0]
        self.assertEqual(cmd[-3:], ["pull", "/s/", "D"])
        self.assertEqual(cmd.count("--exclude"), 1)
        verify.assert_called_once()

    def test_unreadable_file_is_excluded_and_fails_the_job(self):
        code, call, verify = self.run_main(["/s/Android/data/x/state [1].sav"])
        self.assertEqual(code, 1)
        cmd = call.call_args[0][0]
        self.assertIn("Android/data/x/state [[]1].sav", cmd)
        self.assertIn("Android/data/x/state [[]1].sav", verify.call_args[0][0])

    def test_root_service_fetches_the_file_and_the_job_passes(self):
        self.assertEqual(self.run_main(["/s/x.sav"], root={})[0], 0)

    def test_root_fetch_failure_fails_the_job(self):
        self.assertEqual(self.run_main(["/s/x.sav"], root={"/s/x.sav": "no"})[0], 1)

    def test_file_already_excluded_by_the_job_is_ignored(self):
        code, call, _ = self.run_main(["/s/RetroArch/cheats/a.cht"])
        self.assertEqual(code, 0)
        self.assertEqual(call.call_args[0][0].count("--exclude"), 1)

    def test_adbsync_failure_stops_before_verify(self):
        code, _, verify = self.run_main([], adbsync_code=1)
        self.assertEqual(code, 1)
        verify.assert_not_called()


if __name__ == "__main__":
    unittest.main()

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from backup_manager import utils


def ago(**kw):
    return datetime.now(timezone.utc) - timedelta(**kw)


class SanitizeJobId(unittest.TestCase):
    def test_lowercases_and_replaces_punctuation(self):
        self.assertEqual(utils.sanitize_job_id("George's Phone (Pixel)-2"), "georges_phone_pixel_2")

    def test_nothing_windows_refuses_in_a_file_name_survives(self):
        # The id goes into logs/<time>_<id>.log.
        self.assertEqual(utils.sanitize_job_id('Work: iPad / "Pro"?'), "work__ipad____pro__")
        self.assertEqual(utils.sanitize_job_id("Telefon."), "telefon_")
        self.assertEqual(utils.sanitize_job_id("Régi telefonom é"), "régi_telefonom_é")

    def test_never_empty(self):
        self.assertEqual(utils.sanitize_job_id(""), "job")


class WindowsSafe(unittest.TestCase):
    def test_replaces_what_ntfs_refuses(self):
        self.assertEqual(utils.windows_safe('a<b>c:d"e/f\\g|h?i*j\x01k'), "a_b_c_d_e_f_g_h_i_j_k")

    def test_strips_trailing_dots_and_spaces(self):
        self.assertEqual(utils.windows_safe("hol. ."), "hol")
        self.assertEqual(utils.windows_safe("..."), "_")

    def test_leaves_a_safe_name_alone(self):
        self.assertEqual(utils.windows_safe("george_phone"), "george_phone")


class ResolvePath(unittest.TestCase):
    def test_relative_is_joined_to_base(self):
        self.assertEqual(utils.resolve_path("tools/x.ps1", Path("/base")), Path("/base/tools/x.ps1"))

    def test_absolute_is_kept(self):
        self.assertEqual(utils.resolve_path("/abs/x", Path("/base")), Path("/abs/x"))


class Freshness(unittest.TestCase):
    def test_none_and_garbage_are_not_fresh(self):
        self.assertFalse(utils.is_fresh(None))
        self.assertFalse(utils.is_fresh("not a date"))

    def test_rolling_24_hour_window(self):
        self.assertTrue(utils.is_fresh(ago(hours=23)))
        self.assertFalse(utils.is_fresh(ago(hours=25)))

    def test_future_timestamp_counts_as_fresh(self):
        self.assertTrue(utils.is_fresh(datetime.now(timezone.utc) + timedelta(hours=2)))

    def test_naive_datetime_is_read_as_utc(self):
        naive = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(tzinfo=None)
        self.assertTrue(utils.is_fresh(naive))

    def test_iso_string(self):
        self.assertTrue(utils.is_fresh(ago(hours=1).isoformat()))


class RelativeTime(unittest.TestCase):
    def test_never_and_unknown(self):
        self.assertEqual(utils.relative_time(None), "Never")
        self.assertEqual(utils.relative_time("nonsense"), "Unknown")

    def test_buckets(self):
        self.assertEqual(utils.relative_time(ago(minutes=5)), "Just now")
        self.assertEqual(utils.relative_time(ago(hours=5, minutes=1)), "5h ago")
        self.assertEqual(utils.relative_time(ago(days=3, hours=1)), "3d ago")
        self.assertEqual(utils.relative_time(ago(days=65)), "2mo ago")
        self.assertEqual(utils.relative_time(ago(days=800)), "2y ago")

    def test_just_under_a_year_is_months_not_zero_years(self):
        # Regression: 360-364 days used to fall through to "0y ago".
        self.assertEqual(utils.relative_time(ago(days=362)), "12mo ago")


class ConsolePython(unittest.TestCase):
    def test_plain_interpreter_is_unchanged(self):
        self.assertEqual(utils.console_python(), sys.executable)

    def test_pythonw_maps_to_python_exe_beside_it(self):
        with mock.patch.object(sys, "executable", "/x/Scripts/pythonw.exe"), \
                mock.patch.object(Path, "exists", return_value=True):
            self.assertEqual(Path(utils.console_python()).name, "python.exe")

    def test_pythonw_without_console_sibling_is_kept(self):
        with mock.patch.object(sys, "executable", "/x/Scripts/pythonw.exe"), \
                mock.patch.object(Path, "exists", return_value=False):
            self.assertEqual(Path(utils.console_python()).name, "pythonw.exe")


class LocalExe(unittest.TestCase):
    def test_off_windows_returns_the_original(self):
        p = Path("/some/rclone")
        with mock.patch.object(utils.os, "name", "posix"):
            self.assertEqual(utils.local_exe(p), p)


class LockInstance(unittest.TestCase):
    def test_one_window_per_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "backup_config.yaml"
            first = utils.lock_instance(config)
            self.addCleanup(first.close)
            self.assertIsNone(utils.lock_instance(config))
            other = utils.lock_instance(Path(tmp) / "other.yaml")
            self.assertIsNotNone(other)
            other.close()
            first.close()
            again = utils.lock_instance(config)
            self.assertIsNotNone(again)
            again.close()


class IsRemote(unittest.TestCase):
    def test_drive_letters_and_shares_are_not_remotes(self):
        for path in ("G:\\Files", "D:/Mirror", "\\\\server\\nas", "/srv/data", ""):
            self.assertFalse(utils.is_remote(path), path)
        for path in ("drive:", "drive:Mirror", "my-remote_2:/home/root"):
            self.assertTrue(utils.is_remote(path), path)

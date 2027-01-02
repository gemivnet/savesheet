import builtins
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backup_manager.config import ConfigManager, Job


def job(i):
    return Job(id=f"job{i}", name=f"Job {i}", type="rclone", source="a", destination="b")


class Save(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "backup_config.yaml"

    def test_round_trip(self):
        cm = ConfigManager(self.path)
        cm.add_job(job(1))
        again = ConfigManager(self.path)
        again.load()
        self.assertEqual(again.jobs["job1"].to_dict(), job(1).to_dict())
        self.assertFalse(self.path.with_name(self.path.name + ".tmp").exists())

    def test_a_save_cut_off_part_way_leaves_every_job_in_the_file(self):
        cm = ConfigManager(self.path)
        for i in range(6):
            cm.jobs[f"job{i}"] = job(i)
        cm.save()
        real_open = builtins.open

        def share_drops(file, mode="r", *args, **kwargs):
            if "w" in mode and Path(file).name.startswith("backup_config"):
                f = real_open(file, mode, *args, **kwargs)
                f.write("tools: {}\njobs:\n  job0:\n    name: Job 0\n")
                f.close()
                raise OSError(64, "The specified network name is no longer available")
            return real_open(file, mode, *args, **kwargs)

        with mock.patch("builtins.open", share_drops):
            with self.assertRaises(OSError):
                cm.add_job(job(6))
        again = ConfigManager(self.path)
        again.load()
        self.assertEqual(sorted(again.jobs), [f"job{i}" for i in range(6)])

    def test_a_change_made_to_the_file_meanwhile_is_not_overwritten(self):
        ConfigManager(self.path).add_job(job(1))
        window = ConfigManager(self.path)       # the app, left open
        window.load()
        other = ConfigManager(self.path)        # an edit made outside it
        other.load()
        other.jobs["job1"].flags = {"no-traverse": True}
        other.save()
        with self.assertRaises(OSError):
            window.add_job(job(2))
        again = ConfigManager(self.path)
        again.load()
        self.assertEqual(again.jobs["job1"].flags, {"no-traverse": True})

    def test_two_saves_from_the_same_window_both_land(self):
        cm = ConfigManager(self.path)
        cm.load()
        cm.add_job(job(1))
        cm.add_job(job(2))
        again = ConfigManager(self.path)
        again.load()
        self.assertEqual(sorted(again.jobs), ["job1", "job2"])

    def test_an_edit_that_was_not_saved_is_not_kept_in_memory(self):
        cm = ConfigManager(self.path)
        cm.add_job(job(1))
        cm.add_job(job(2))
        edited = job(1)
        edited.destination = "elsewhere"
        with mock.patch("os.replace", side_effect=OSError(64, "The network name is no longer available")):
            for change in (lambda: cm.update_job(edited), lambda: cm.add_job(job(3)),
                           lambda: cm.delete_job("job1")):
                with self.assertRaises(OSError):
                    change()
        self.assertEqual(list(cm.jobs), ["job1", "job2"])
        self.assertEqual(cm.jobs["job1"].destination, "b")


class Problems(unittest.TestCase):
    """What the file says that would leave something out of the backups without an error."""

    def problems(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "backup_config.yaml"
            path.write_text(text, encoding="utf-8")
            cm = ConfigManager(path)
            cm.load()
            return " | ".join(cm.problems)

    def test_two_jobs_with_one_id(self):
        said = self.problems("jobs:\n  docs: {type: rclone, source: a, destination: b}\n"
                             "  docs: {type: rclone, source: c, destination: d}\n")
        self.assertIn("'docs' is there twice (the second time on line 3)", said)

    def test_a_dependency_and_a_setting_that_do_not_exist(self):
        said = self.problems("jobs:\n  a: {type: rclone, source: x, destination: y, depends_on: [b], exlude: [z]}\n")
        self.assertIn("depends on 'b'", said)
        self.assertIn("'exlude' is not a setting", said)

    def test_a_misspelt_setting_in_a_part(self):
        said = self.problems("jobs:\n  a: {type: rclone, parts: [{source: x, destination: y, exclud: [z]}]}\n")
        self.assertIn("'exclud' is not a setting", said)

    def test_the_example_has_none(self):
        example = Path(__file__).resolve().parent.parent / "backup_config.example.yaml"
        self.assertEqual(self.problems(example.read_text(encoding="utf-8")), "")


if __name__ == "__main__":
    unittest.main()

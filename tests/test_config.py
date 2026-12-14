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


if __name__ == "__main__":
    unittest.main()

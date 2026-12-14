import tempfile
import unittest
from pathlib import Path

from backup_manager.config import Job, ToolPaths
from backup_manager.executor import JobExecutor


class RunLog(unittest.TestCase):
    def test_a_job_id_windows_refuses_still_gets_its_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "logs"
            out = []
            ex = JobExecutor(ToolPaths(), Path(tmp), out.append, lambda *a: None, log_dir=logs)
            ex._open_log(Job(id="work/ipad: pro", name="Work iPad", type="script"))
            ex._close_log()
            names = [p.name for p in logs.iterdir()]
            self.assertEqual(len(names), 1, out)
            self.assertTrue(names[0].endswith("_work_ipad_ pro.log"), names)
            self.assertFalse(any("Could not open log file" in o for o in out), out)


if __name__ == "__main__":
    unittest.main()

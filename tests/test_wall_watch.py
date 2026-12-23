"""kiosk/pi/watch.py on made-up numbers: when it restarts the wall screen's browser, and when it leaves it alone."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parent.parent / "kiosk/pi/watch.py"
spec = importlib.util.spec_from_file_location("wall_watch", SRC)
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)


def row(**over):
    return {"time": "2026-01-01 00:00", "pi_up_min": 60, "browser_up_min": 50, "free_mb": 6000, "browser_mb": 600,
            "biggest_process_mb": 200, "processes": 12, "swap_mb": 0, "temp_c": 45, **over}


@unittest.skipUnless(Path("/proc/uptime").exists(), "Linux only")
class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        for name, value in {"STATE": self.state, "LOG": self.state / "memory.csv", "MEMO": self.state / "watch.json",
                            "show": lambda prop: "active"}.items():
            p = mock.patch.object(watch, name, value)
            p.start()
            self.addCleanup(p.stop)

    def run_checks(self, n, healthy=True, **over):
        with mock.patch.object(watch, "sample", lambda: row(**over)), mock.patch.object(watch, "healthy", lambda: healthy), \
                mock.patch.object(watch.subprocess, "run") as run, mock.patch("builtins.print"):
            for _ in range(n):
                watch.check()
            return run.call_count

    def test_fine_is_left_alone(self):
        self.assertEqual(self.run_checks(10), 0)
        self.assertEqual(len((self.state / "memory.csv").read_text().splitlines()), 11)

    def test_three_bad_checks_restart_once(self):
        self.assertEqual(self.run_checks(2, browser_mb=9000), 0)
        self.assertEqual(self.run_checks(1, browser_mb=9000), 1)
        self.assertEqual(self.run_checks(10, browser_mb=9000), 0)   # not again within the cooldown

    def test_a_good_check_resets_the_count(self):
        self.run_checks(2, free_mb=100)
        self.run_checks(1)
        self.assertEqual(self.run_checks(2, free_mb=100), 0)

    def test_no_answer_restarts_but_not_while_starting(self):
        self.assertEqual(self.run_checks(5, healthy=False, browser_up_min=0), 0)
        self.assertEqual(self.run_checks(3, healthy=False), 1)

    def test_cooldown_does_not_survive_a_boot(self):
        (self.state / "watch.json").write_text(json.dumps({"strikes": 2, "restarted_at": 1e9, "boot": "another"}))
        self.assertEqual(self.run_checks(1, healthy=False), 1)


if __name__ == "__main__":
    unittest.main()

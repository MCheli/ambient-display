"""kiosk/pi/due.sh and wall-nightly.service: the 4 AM job skips a clock correction just after a start, and a skip
doesn't restart the Pi, while every other ending still does."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

PI = Path(__file__).resolve().parent.parent / "kiosk/pi"
DUE = PI / "due.sh"
UNIT = PI / "units/wall-nightly.service"


def due(*args):
    return subprocess.run(["bash", str(DUE), *args], capture_output=True, text=True, timeout=10)


class Due(unittest.TestCase):
    def test_minutes_after_a_power_cut_is_skipped(self):
        r = due("123", "yes")   # Dec 25, 2026: the timer fired 123 s after the power came back
        self.assertEqual(r.returncode, 1)
        self.assertIn("skipped: up only 123 s", r.stdout)

    def test_a_normal_night_runs(self):
        r = due("86400", "yes")
        self.assertEqual(r.returncode, 0)
        self.assertIn("due:", r.stdout)

    def test_just_past_30_minutes_runs(self):
        self.assertEqual(due("1799", "yes").returncode, 1)
        self.assertEqual(due("1800", "yes").returncode, 0)

    def test_a_clock_not_synchronised_is_skipped(self):
        for synced in ("no", ""):
            r = due("86400", synced)
            self.assertEqual(r.returncode, 1)
            self.assertIn("isn't synchronised", r.stdout)

    def test_the_installer_copies_it(self):
        self.assertIn("{nightly,check,due,signed,tell}.sh", (PI / "install.sh").read_text())
        self.assertTrue(DUE.stat().st_mode & 0o111, "due.sh must be executable")


class Unit(unittest.TestCase):
    def setUp(self):
        self.lines = dict(re.findall(r"^(\w+)=(.*)$", UNIT.read_text(), re.M))

    def test_due_sh_comes_first(self):
        self.assertEqual(self.lines["ExecCondition"], "/usr/local/lib/wall-kiosk/due.sh")

    def stop_post(self, result):
        """Run the unit's ExecStopPost as systemd would, with a stand-in systemctl that only notes it was called."""
        cmd = self.lines["ExecStopPost"].replace("$$", "$")   # systemd turns $$ into $
        with tempfile.TemporaryDirectory() as tmp:
            fake, note = Path(tmp, "systemctl"), Path(tmp, "called")
            fake.write_text(f"#!/bin/sh\necho \"$@\" > {note}\n")
            fake.chmod(0o755)
            cmd = cmd.replace("/usr/bin/systemctl", str(fake))
            subprocess.run(["bash", "-c", f"exec {cmd}"], env={"SERVICE_RESULT": result, "PATH": "/usr/bin:/bin"},
                           check=True, timeout=10)
            return note.read_text().strip() if note.exists() else None

    def test_a_skip_does_not_restart(self):
        self.assertIsNone(self.stop_post("exec-condition"))

    def test_every_other_ending_restarts(self):
        for result in ("success", "timeout", "exit-code", "signal"):
            self.assertEqual(self.stop_post(result), "--no-block reboot", result)


if __name__ == "__main__":
    unittest.main()

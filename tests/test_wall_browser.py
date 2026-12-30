"""kiosk/pi/browser.sh: a changed extension gets a new version and a new worker name, or Chromium keeps running the old one."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

KIOSK = Path(__file__).resolve().parent.parent / "kiosk"


class Browser(unittest.TestCase):
    def test_a_change_renames_the_worker(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            shutil.copytree(KIOSK / "extension", t / "kiosk/extension")
            (t / "kiosk/pi").mkdir()
            shutil.copy(KIOSK / "pi/browser.sh", t / "kiosk/pi")
            (t / "bin").mkdir()
            (t / "bin/chromium").write_text("#!/bin/sh\n")
            (t / "bin/chromium").chmod(0o755)

            def start():
                subprocess.run([t / "kiosk/pi/browser.sh"], check=True, timeout=10,
                               env={**os.environ, "HOME": str(t), "PATH": f"{t}/bin:{os.environ['PATH']}"})
                copy = t / ".local/share/wall-kiosk/extension"
                m = json.loads((copy / "manifest.json").read_text())
                worker = m["background"]["service_worker"]
                self.assertEqual((copy / worker).read_text(), (KIOSK / "extension/sw.js").read_text())
                return m["version"], worker

            first = start()
            self.assertEqual(start(), first)
            with open(t / "kiosk/extension/config.js", "a") as f:
                f.write("// changed\n")
            second = start()
            self.assertNotEqual(second[0], first[0])
            self.assertNotEqual(second[1], first[1])


if __name__ == "__main__":
    unittest.main()

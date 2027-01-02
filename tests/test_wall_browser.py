"""kiosk/pi/browser.sh: a changed extension gets a new version and a new worker name, or Chromium keeps running the old one,
and no version is ever used twice (Chromium 156 then may not run it)."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

KIOSK = Path(__file__).resolve().parent.parent / "kiosk"


def sum_of(extension: Path) -> int:
    """What browser.sh computes: cksum of the extension's files, in the shell's sorted order."""
    out = subprocess.run("cat * | cksum", shell=True, cwd=extension, capture_output=True, text=True, check=True).stdout
    return int(out.split()[0])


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
                # dash where there is one: the Pi's /bin/sh, which knows no bash-only [[ ]]
                subprocess.run([*(["dash"] if shutil.which("dash") else []), t / "kiosk/pi/browser.sh"], check=True,
                               timeout=10,
                               env={**os.environ, "HOME": str(t), "PATH": f"{t}/bin:{os.environ['PATH']}"})
                copy = t / ".local/share/wall-kiosk/extension"
                m = json.loads((copy / "manifest.json").read_text())
                worker = m["background"]["service_worker"]
                self.assertEqual((copy / worker).read_text(), (KIOSK / "extension/sw.js").read_text())
                return m["version"], worker

            first = start()
            s = sum_of(t / "kiosk/extension")
            self.assertEqual(first[0], f"1.{s // 65536}.{s % 65536}")   # as before, when nothing is remembered
            self.assertEqual(start(), first)
            with open(t / "kiosk/extension/config.js", "a") as f:
                f.write("// changed\n")
            second = start()
            self.assertNotEqual(second[0], first[0])
            self.assertNotEqual(second[1], first[1])

            # Back to files seen before (an update undone): still a new version, never one used before.
            (t / "kiosk/extension/config.js").write_bytes((KIOSK / "extension/config.js").read_bytes())
            back = start()
            self.assertEqual(back[1], first[1])   # the same worker name as the first time
            used = {first[0], second[0]}
            self.assertNotIn(back[0], used)
            self.assertTrue(back[0].startswith("3."))
            self.assertEqual(start(), back)   # unchanged files keep it


if __name__ == "__main__":
    unittest.main()

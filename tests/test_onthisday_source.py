"""The On this day slide's data: events from the feed keep a plain numeric year, anything else is left out, and the
page side writes outside text as text (node runs tests/slide_text.test.mjs).

    .venv/bin/python -m unittest discover -s tests
"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import server  # noqa: E402


def page(title, extract="Something happened."):
    return {"titles": {"normalized": title}, "extract": extract, "description": "sample"}


def feed(*years):
    return json.dumps({"selected": [{"year": y, "text": f"Sample event {i}", "pages": [page(f"Sample {i}")]}
                                    for i, y in enumerate(years)]}).encode()


class OnThisDay(unittest.TestCase):
    def setUp(self):
        server._daily.pop("onthisday", None)
        self.addCleanup(server._daily.pop, "onthisday", None)

    def events(self, *years):
        with mock.patch.object(server, "get", lambda *a, **kw: feed(*years)):
            return server.src_onthisday({})["events"]

    def test_numeric_years_are_kept(self):
        self.assertEqual([e["year"] for e in self.events(1969, -44, 2010)], [1969, -44, 2010])

    def test_a_year_that_is_not_a_number_is_left_out(self):
        got = self.events(1969, "<b>1970</b>", None, True, 12.5, {"y": 1}, 2010)
        self.assertEqual([e["year"] for e in got], [1969, 2010])


class SlideScripts(unittest.TestCase):
    def test_slides_write_outside_values_as_text(self):
        node = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "--test", str(ROOT / "tests" / "slide_text.test.mjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()

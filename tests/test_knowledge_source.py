"""The knowledge slide: the iframe address its source builds (key in the fragment only), the slide skipping itself
quietly while the 1Password item doesn't exist, and privacy mode keeping it on screen.

    .venv/bin/python -m unittest discover -s tests
"""
import json
import shutil
import subprocess
import sys
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import server  # noqa: E402

KEY = "kn_test_0123456789abcdef"
SLIDE = {"id": "knowledge", "type": "knowledge", "source": "knowledge", "enabled": True}


def shipped():
    return json.loads(server.CONFIG.read_text())


class KnowledgeSource(unittest.TestCase):
    def test_key_only_in_the_fragment(self):
        with mock.patch.object(server, "secret", lambda name: KEY if name == "knowledge" else None):
            d = server.src_knowledge({})
        u = urllib.parse.urlparse(d["src"])
        self.assertEqual((u.scheme, u.netloc, u.path), ("https", "knowledge.markcheli.com", "/ambient"))
        self.assertEqual(u.query, "", "the key must never be in a query string")
        self.assertEqual(u.fragment, f"key={KEY}")
        self.assertEqual(d["src"], server.KNOWLEDGE_URL + "#key=" + KEY)
        self.assertEqual(set(d), {"src"})   # nothing else: the page gets an address, not the vault

    def test_url_option_overrides_the_address(self):
        with mock.patch.object(server, "secret", lambda name: KEY):
            self.assertEqual(server.src_knowledge({"url": "http://127.0.0.1:9000/ambient"})["src"],
                             "http://127.0.0.1:9000/ambient#key=" + KEY)

    def test_no_key_fails_soft(self):
        with mock.patch.object(server, "secret", lambda name: None):
            with self.assertRaises(RuntimeError):
                server.src_knowledge({})

    def test_source_is_registered_and_long_lived(self):
        fn, ttl = server.SOURCES["knowledge"]
        self.assertIs(fn, server.src_knowledge)
        self.assertGreaterEqual(ttl, 600)
        self.assertEqual(server.REQUIRES["knowledge"], "knowledge")
        self.assertIn("knowledge", server.SECRETS)


class SkipsItselfWithoutTheKey(unittest.TestCase):
    """While the 1Password item "Ambient Knowledge Key" doesn't exist, the slide is left out of the slideshow,
    with no error on the screen and one log line."""

    def setUp(self):
        server._missing_logged.clear()

    def test_left_out_of_the_config(self):
        with mock.patch.object(server, "secret", lambda name: None), mock.patch.object(server.st, "privacy_on", lambda: False):
            ids = [s["id"] for s in server.screen_config(shipped())["slides"]]
        self.assertNotIn("knowledge", ids)
        self.assertIn("calendar", ids)
        self.assertIn("tasks", ids)   # only the slide without its secret goes

    def test_logged_once(self):
        with mock.patch.object(server, "secret", lambda name: None), mock.patch.object(server.st, "privacy_on", lambda: False), \
             self.assertLogs(server.log, level="INFO") as logs:
            for _ in range(5):
                server.screen_config(shipped())
        self.assertEqual(len(logs.output), 1)
        self.assertIn("knowledge", logs.output[0])
        self.assertNotIn(KEY, logs.output[0])

    def test_data_refused_not_errored(self):
        """The page never asks (the slide isn't in its config), but a stray request gets a 404-style answer, no fetch."""
        with mock.patch.object(server, "secret", lambda name: None):
            self.assertFalse(server.available(SLIDE))
        with mock.patch.object(server, "secret", lambda name: KEY):
            self.assertTrue(server.available(SLIDE))
            self.assertTrue(server.available({"id": "quote", "source": "quote"}))   # sources without REQUIRES: always

    def test_present_key_puts_it_back(self):
        with mock.patch.object(server, "secret", lambda name: KEY), mock.patch.object(server.st, "privacy_on", lambda: False):
            ids = [s["id"] for s in server.screen_config(shipped())["slides"]]
        self.assertIn("knowledge", ids)


class StaysOnInPrivacyMode(unittest.TestCase):
    """Mark's decision: privacy mode keeps the knowledge web on screen, only the text snippets go (the slide handles
    that itself), so the slide is not "private" and /api/config keeps it while flagging the mode."""

    def test_shipped_slide(self):
        s = next(s for s in shipped()["slides"] if s["id"] == "knowledge")
        self.assertEqual((s["type"], s["source"]), ("knowledge", "knowledge"))
        self.assertFalse(s.get("private", False))
        self.assertTrue(s.get("enabled", True))
        self.assertGreaterEqual(s["seconds"], 60, "the graph needs a long showing")

    def test_kept_in_privacy_mode_with_the_flag(self):
        with mock.patch.object(server, "secret", lambda name: KEY), mock.patch.object(server.st, "privacy_on", lambda: True):
            cfg = server.screen_config(shipped())
        self.assertTrue(cfg["_privacy"])
        ids = [s["id"] for s in cfg["slides"]]
        self.assertIn("knowledge", ids)
        self.assertNotIn("tasks", ids)
        self.assertNotIn("money", ids)
        with mock.patch.object(server, "secret", lambda name: KEY), mock.patch.object(server.st, "privacy_on", lambda: False):
            self.assertFalse(server.screen_config(shipped())["_privacy"])


class MissingSecretIsNotAskedForEveryTime(unittest.TestCase):
    """/api/config runs every 5 s; a secret `op` can't read must not mean an `op` process every 5 s."""

    def setUp(self):
        server._secrets.pop("knowledge", None)
        server._secret_missing.pop("knowledge", None)

    def tearDown(self):
        self.setUp()

    def test_failed_read_is_remembered(self):
        clock = [1000.0]
        runs = []

        def fake_run(cmd, **kw):
            runs.append(cmd)
            return mock.Mock(returncode=1, stdout="")

        with mock.patch.object(server, "_op_token", lambda: "tok"), mock.patch.object(server, "_have_op", lambda: True), mock.patch.object(server.subprocess, "run", fake_run), \
             mock.patch.object(server.time, "time", lambda: clock[0]):
            for _ in range(10):
                self.assertIsNone(server.secret("knowledge"))
                clock[0] += 5
            self.assertEqual(len(runs), 1)
            clock[0] += server.SECRET_RETRY_S
            self.assertIsNone(server.secret("knowledge"))
            self.assertEqual(len(runs), 2)
            self.assertEqual(runs[0][:2], [server.OP, "read"])
            self.assertEqual(runs[0][2], server.SECRETS["knowledge"])

    def test_a_good_read_is_kept(self):
        runs = []

        def fake_run(cmd, **kw):
            runs.append(cmd)
            return mock.Mock(returncode=0, stdout=KEY + "\n")

        with mock.patch.object(server, "_op_token", lambda: "tok"), mock.patch.object(server, "_have_op", lambda: True), mock.patch.object(server.subprocess, "run", fake_run):
            self.assertEqual(server.secret("knowledge"), KEY)
            self.assertEqual(server.secret("knowledge"), KEY)
        self.assertEqual(len(runs), 1)


class SlideScript(unittest.TestCase):
    """The page side (web/slides/knowledge.js): node runs tests/knowledge_slide.test.mjs. Skipped when node isn't installed."""

    def test_frame_src(self):
        node = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "--test", str(ROOT / "tests" / "knowledge_slide.test.mjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()

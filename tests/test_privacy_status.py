"""Privacy mode, the status endpoint and the start-now request, against a real server on a spare port.

    .venv/bin/python -m unittest discover -s tests
"""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

STATE = tempfile.mkdtemp(prefix="ambient-state-")
os.environ["AMBIENT_STATE_DIR"] = STATE
with socket.socket() as _s:
    _s.bind(("127.0.0.1", 0))
    PORT = _s.getsockname()[1]
os.environ["AMBIENT_PORT"] = str(PORT)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ambient_state as st  # noqa: E402
import server  # noqa: E402

server.PORT = PORT   # another test module may have imported server first, with the real port; the Host check uses this
st.use_dir(STATE)    # likewise ambient_state, with the real state dir: these tests would toggle the live display

CONFIG = {"slides": [
    {"id": "calendar", "type": "calendar", "title": "Calendar", "source": "calendar", "enabled": True},
    {"id": "tasks", "type": "tasks", "title": "To do", "source": "tasks", "enabled": True, "private": True},
    {"id": "money", "type": "money", "title": "Spending", "source": "money", "enabled": True, "private": True},
    {"id": "status", "type": "status", "title": "Home", "source": "status", "enabled": False},
]}
BASE = f"http://127.0.0.1:{PORT}"


def get(path):
    try:
        r = urllib.request.urlopen(BASE + path, timeout=5)
        return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patches = [
            mock.patch.object(server, "load_config", lambda: json.loads(json.dumps(CONFIG))),
            mock.patch.dict(server.SOURCES, {"money": (lambda o: {"spent": 123}, 60),
                                             "tasks": (lambda o: {"personal": [{"title": "Call the dentist"}]}, 60),
                                             "calendar": (lambda o: {"days": []}, 60)}),
        ]
        for p in cls.patches:
            p.start()
        cls.httpd = server.Server(("127.0.0.1", PORT), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        for p in cls.patches:
            p.stop()

    def setUp(self):
        st.set_privacy(False)
        server._cache.clear()

    def ids(self):
        return [s["id"] for s in get("/api/config")[1]["slides"]]

    def test_privacy_off_shows_everything(self):
        self.assertEqual(self.ids(), ["calendar", "tasks", "money", "status"])
        self.assertEqual(get("/api/slide/money"), (200, mock.ANY))
        self.assertEqual(get("/api/slide/money")[1]["data"], {"spent": 123})
        self.assertEqual(get("/api/slide/tasks")[1]["data"], {"personal": [{"title": "Call the dentist"}]})

    def test_privacy_on_hides_private_slides(self):
        st.set_privacy(True)
        self.assertEqual(self.ids(), ["calendar", "status"])
        self.assertTrue(get("/api/config")[1]["_privacy"])
        for private in ("money", "tasks"):
            code, body = get(f"/api/slide/{private}")
            self.assertEqual(code, 403, private)
            self.assertNotIn("data", body)
        self.assertEqual(get("/api/slide/calendar")[0], 200)

    def test_fixture_data_for_previews(self):
        """?fixture=1 gives a slide's fake sample data (FIXTURES) instead of its source; privacy mode still hides it."""
        code, body = get("/api/slide/tasks?fixture=1")
        self.assertEqual(code, 200)
        self.assertTrue(body["fixture"])
        self.assertEqual(set(body["data"]) >= {"personal", "professional"}, True)
        self.assertTrue(all(t["title"].startswith("Sample: ") for t in body["data"]["personal"]["mine"]))
        self.assertEqual(get("/api/slide/calendar?fixture=1")[1]["data"], {"days": []})   # no fixture: the source
        st.set_privacy(True)
        self.assertEqual(get("/api/slide/tasks?fixture=1")[0], 403)

    def test_privacy_takes_effect_without_restart(self):
        st.set_privacy(True)
        self.assertNotIn("money", self.ids())
        self.assertNotIn("tasks", self.ids())
        st.set_privacy(False)
        self.assertIn("money", self.ids())
        self.assertIn("tasks", self.ids())

    def test_shipped_config_marks_todo_and_spending_private(self):
        """The real config/slides.json: the To do and Spending slides are the ones privacy mode hides."""
        cfg = json.loads(server.CONFIG.read_text())
        self.assertEqual({s["id"] for s in cfg["slides"] if st.is_private(s)}, {"tasks", "money"})
        with mock.patch.object(server, "secret", lambda name: "k"):   # the shipped config has a slide that needs one
            st.set_privacy(True)
            shown = [s["id"] for s in server.screen_config(cfg)["slides"]]
            self.assertNotIn("tasks", shown)
            self.assertNotIn("money", shown)
            self.assertIn("calendar", shown)
            self.assertIn("knowledge", shown)   # stays on in privacy mode; the slide itself hides the text
            st.set_privacy(False)
            self.assertIn("tasks", [s["id"] for s in server.screen_config(cfg)["slides"]])

    def test_status(self):
        st.set_privacy(True)
        st.write_json(st.KIOSK, {"showing": True, "since": time.time(), "heartbeat": time.time()})
        req = urllib.request.Request(BASE + "/api/showing", data=json.dumps({"id": "calendar", "title": "Calendar"}).encode(),
                                     method="POST")
        urllib.request.urlopen(req, timeout=5).read()
        code, s = get("/api/status")
        self.assertEqual(code, 200)
        self.assertEqual(s["version"], st.version())
        self.assertTrue(s["privacy"])
        self.assertEqual(s["slides"], {"enabled": 3, "private": ["To do", "Spending"]})
        self.assertEqual(s["showing"]["id"], "calendar")
        self.assertTrue(s["kiosk"]["showing"])
        self.assertTrue(s["kiosk"]["alive"])

    def test_stale_watcher_is_not_alive(self):
        st.write_json(st.KIOSK, {"showing": False, "heartbeat": time.time() - 3600})
        self.assertFalse(get("/api/status")[1]["kiosk"]["alive"])

    def test_other_host_refused(self):
        req = urllib.request.Request(BASE + "/api/status", headers={"Host": "evil.example:80"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 421)

    def test_post_from_other_origin_refused(self):
        before = server._last_key
        req = urllib.request.Request(BASE + "/api/key", data=b"", method="POST",
                                     headers={"Origin": "https://evil.example"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 403)
        self.assertEqual(server._last_key, before)
        for origin in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            req = urllib.request.Request(BASE + "/api/key", data=b"", method="POST", headers={"Origin": origin})
            self.assertEqual(urllib.request.urlopen(req, timeout=5).status, 200, origin)


class PrivacyDefault(unittest.TestCase):
    """Privacy mode is off until someone turns it on, and only the menu bar's choice turns it on."""

    def tearDown(self):
        st.STATE.unlink(missing_ok=True)

    def test_tests_never_touch_the_real_state(self):
        self.assertEqual(st.STATE_DIR, Path(STATE))
        self.assertNotIn("Application Support", str(st.STATE))

    def test_off_without_a_state_file(self):
        st.STATE.unlink(missing_ok=True)
        self.assertFalse(st.privacy_on())

    def test_off_with_an_unreadable_or_silent_state_file(self):
        for text in ("", "{not json", "[]", "{}", '{"privacy_changed": 1}'):
            st.STATE.write_text(text)
            self.assertFalse(st.privacy_on(), text)

    def test_choice_persists(self):
        """state.json is the only memory: a restarted server or menu bar reads the same answer back."""
        st.set_privacy(True)
        self.assertTrue(json.loads(st.STATE.read_text())["privacy"])
        self.assertTrue(st.privacy_on())
        st.set_privacy(False)
        self.assertFalse(json.loads(st.STATE.read_text())["privacy"])
        self.assertFalse(st.privacy_on())

    def test_page_and_knowledge_frame_default_off(self):
        """No privacy default in the page: <html> carries no data-privacy until /api/config says so, privacyOn() is
        only true for "1", and the knowledge frame gets privacy=1 only when it is on."""
        web = Path(__file__).resolve().parent.parent / "web"
        self.assertNotIn("data-privacy", (web / "index.html").read_text().split("<script", 1)[0])
        self.assertIn('dataset.privacy === "1"', (web / "lib.js").read_text())


class ShowRequest(unittest.TestCase):
    def test_request_is_taken_once(self):
        st.request_show()
        self.assertTrue(st.take_show_request())
        self.assertFalse(st.take_show_request())

    def test_stale_request_is_dropped(self):
        st.request_show()
        self.assertFalse(st.take_show_request(now=time.time() + st.SHOW_NOW_MAX_AGE_S + 5))
        self.assertFalse(st.SHOW_NOW.exists())


if __name__ == "__main__":
    unittest.main()

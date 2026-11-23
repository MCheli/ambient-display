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

CONFIG = {"slides": [
    {"id": "calendar", "type": "calendar", "title": "Calendar", "source": "calendar", "enabled": True},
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
        self.assertEqual(self.ids(), ["calendar", "money", "status"])
        self.assertEqual(get("/api/slide/money"), (200, mock.ANY))
        self.assertEqual(get("/api/slide/money")[1]["data"], {"spent": 123})

    def test_privacy_on_hides_private_slides(self):
        st.set_privacy(True)
        self.assertEqual(self.ids(), ["calendar", "status"])
        self.assertTrue(get("/api/config")[1]["_privacy"])
        code, body = get("/api/slide/money")
        self.assertEqual(code, 403)
        self.assertNotIn("data", body)
        self.assertEqual(get("/api/slide/calendar")[0], 200)

    def test_privacy_takes_effect_without_restart(self):
        st.set_privacy(True)
        self.assertNotIn("money", self.ids())
        st.set_privacy(False)
        self.assertIn("money", self.ids())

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
        self.assertEqual(s["slides"], {"enabled": 2, "private": ["Spending"]})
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

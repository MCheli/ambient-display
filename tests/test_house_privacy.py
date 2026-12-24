"""Privacy mode follows one Home Assistant toggle for the whole house (1.9.0): a stand-in Home Assistant answers the
two calls the server makes. No answer yet, or none for HOUSE_STALE_S, hides the private slides.

    .venv/bin/python -m unittest discover -s tests
"""
import http.server
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ambient_state as st  # noqa: E402
import server  # noqa: E402

ENTITY = "input_boolean.privacy_mode"


class FakeHA(http.server.BaseHTTPRequestHandler):
    state, calls = "off", []

    def _send(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        FakeHA.calls.append(self.path)
        if FakeHA.state is None:
            return self._send({"message": "Entity not found."}, 404)
        self._send({"entity_id": ENTITY, "state": FakeHA.state})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeHA.calls.append((self.path, body, self.headers["Authorization"]))
        FakeHA.state = self.path.rsplit("turn_", 1)[1]
        self._send([])

    def log_message(self, *a):
        pass


def serve(handler):
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class HousePrivacy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(st.use_dir, st.STATE_DIR)
        st.use_dir(tmp.name)
        self.ha = serve(FakeHA)
        self.addCleanup(self.ha.server_close)
        self.addCleanup(self.ha.shutdown)
        FakeHA.state, FakeHA.calls = "off", []
        for p in (mock.patch.object(server, "HA_URL", f"http://127.0.0.1:{self.ha.server_port}"),
                  mock.patch.object(server, "secret", lambda name: "tok")):
            p.start()
            self.addCleanup(p.stop)
        st.follow_house(ENTITY)
        self.addCleanup(st.follow_house, "")

    def shown(self):
        return [s["id"] for s in server.screen_config(server.load_config())["slides"]]

    def test_follows_the_toggle(self):
        server.privacy_once()
        self.assertFalse(st.privacy_on())
        self.assertIn("money", self.shown())
        FakeHA.state = "on"
        server.privacy_once()
        self.assertTrue(st.privacy_on())
        self.assertFalse({"money", "tasks"} & set(self.shown()))
        self.assertTrue({"calendar", "presence", "knowledge"} <= set(self.shown()))   # Mark: the calendar stays up

    def test_private_until_the_first_answer(self):
        self.assertTrue(st.privacy_on())
        self.assertFalse(server.status()["privacy_known"])

    def test_missing_or_odd_state_is_no_answer(self):
        for state in ("unavailable", "unknown"):
            FakeHA.state = state
            server.privacy_once()
            self.assertTrue(st.privacy_on(), state)
        FakeHA.state = None
        with self.assertRaises(urllib.error.HTTPError):
            server.privacy_once()
        self.assertTrue(st.privacy_on())

    def test_short_gap_keeps_the_answer_long_gap_hides(self):
        with mock.patch.object(st.time, "monotonic", lambda: 1000.0):
            server.privacy_once()
        with mock.patch.object(st.time, "monotonic", lambda: 1000.0 + st.HOUSE_STALE_S - 1):
            self.assertFalse(st.privacy_on())
        with mock.patch.object(st.time, "monotonic", lambda: 1000.0 + st.HOUSE_STALE_S + 1):
            self.assertTrue(st.privacy_on())

    def test_local_file_no_longer_counts(self):
        st.set_privacy(True)
        server.privacy_once()
        self.assertFalse(st.privacy_on())

    def post(self, body):
        httpd = serve(server.Handler)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        with mock.patch.object(server, "PORT", httpd.server_port):
            try:
                r = urllib.request.urlopen(urllib.request.Request(
                    f"http://127.0.0.1:{httpd.server_port}/api/privacy", data=body, method="POST"), timeout=5)
                return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, json.loads(e.read())

    def test_menu_bar_flips_the_house_toggle(self):
        self.assertEqual(self.post(b'{"on": true}'), (200, {"privacy": True}))
        self.assertEqual(FakeHA.calls[0], ("/api/services/input_boolean/turn_on", {"entity_id": ENTITY}, "Bearer tok"))
        self.assertEqual(self.post(b'{"on": false}'), (200, {"privacy": False}))
        self.assertEqual(self.post(b'{"on": "no"}')[0], 400)
        self.assertEqual(self.post(b'')[0], 400)

    def test_the_wall_cannot_change_it(self):
        with mock.patch.object(server, "HOST", "0.0.0.0"):
            self.assertEqual(self.post(b'{"on": false}')[0], 403)
        self.assertEqual(FakeHA.calls, [])

    def test_home_assistant_away_is_an_error_not_a_change(self):
        with mock.patch.object(server, "HA_URL", "http://127.0.0.1:1"):
            self.assertEqual(self.post(b'{"on": true}')[0], 502)

    def test_shipped_configs_name_the_toggle_and_env_wins(self):
        for name in ("slides.json", "wall.json"):
            with mock.patch.object(server, "CONFIG", ROOT / "config" / name):
                self.assertEqual(server.privacy_entity({}), ENTITY, name)
                self.assertEqual(server.privacy_entity({"AMBIENT_PRIVACY_ENTITY": ""}), "")


if __name__ == "__main__":
    unittest.main()

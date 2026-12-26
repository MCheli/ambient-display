"""The wall server's settings (1.7.0): everything is opt-in by environment variable and the defaults are the Mac mini's.
Also: config/wall.json has every slide the Mac shows, privacy mode hides the private ones there too, the knowledge
page comes through the server without its key (1.8.0), secrets from the
environment before `op`, no `security`/`op` on Linux, and the "server" slide's Prometheus queries read from
probe-metrics.sh and asked directly.

    .venv/bin/python -m unittest discover -s tests
"""
import http.client
import http.server
import json
import socket
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ambient_state as st  # noqa: E402
import server  # noqa: E402

WALL = ROOT / "config" / "wall.json"
WALL_IDS = ["calendar", "quote", "temperature", "tasks", "onthisday", "knowledge", "presence", "money", "server", "server3d"]
LEFT_OUT = ["servermap", "status"]
KEY = "kn_real-key-for-tests"


class Settings(unittest.TestCase):
    def test_defaults_are_the_macs(self):
        s = server.settings({})
        self.assertEqual(s["host"], "127.0.0.1")
        self.assertEqual(s["port"], 8765)
        self.assertEqual(s["config"], ROOT / "config" / "slides.json")
        self.assertEqual((s["hosts"], s["origins"], s["prometheus"], s["knowledge_proxy"]), (set(), set(), "", ""))

    def test_overrides(self):
        s = server.settings({"AMBIENT_HOST": "0.0.0.0", "AMBIENT_PORT": "9000", "AMBIENT_CONFIG": "config/wall.json",
                             "AMBIENT_ALLOWED_HOSTS": "wall.ops.markcheli.com, https://other.example/ ,",
                             "AMBIENT_PROMETHEUS_URL": "http://prometheus:9090/"})
        self.assertEqual((s["host"], s["port"], s["config"]), ("0.0.0.0", 9000, WALL))
        self.assertEqual(s["hosts"], {"wall.ops.markcheli.com", "other.example"})
        self.assertEqual(s["origins"], {"http://wall.ops.markcheli.com", "https://wall.ops.markcheli.com",
                                        "https://other.example"})
        self.assertEqual(s["prometheus"], "http://prometheus:9090")
        self.assertEqual(server.settings({"AMBIENT_CONFIG": "/etc/x.json"})["config"], Path("/etc/x.json"))


class WallConfig(unittest.TestCase):
    def test_wall_has_every_slide_the_mac_shows(self):
        cfg = server.load_config(WALL)
        ids = [s["id"] for s in cfg["slides"]]
        self.assertEqual(ids, WALL_IDS)
        mac = server.load_config(ROOT / "config" / "slides.json")["slides"]
        self.assertEqual(ids, [s["id"] for s in mac if s.get("enabled", True)])

    def test_wall_takes_the_base_slides_unchanged(self):
        base = {s["id"]: s for s in server.load_config(ROOT / "config" / "slides.json")["slides"]}
        for s in server.load_config(WALL)["slides"]:
            self.assertEqual(s, base[s["id"]])
            self.assertTrue(s.get("enabled", True), s["id"])
        self.assertEqual(server.load_config(WALL)["defaultSeconds"], 30)

    def test_plain_config_is_untouched(self):
        p = ROOT / "config" / "slides.json"
        self.assertEqual(server.load_config(p), json.loads(p.read_text()))
        self.assertEqual(server.CONFIG, p)   # the tests run without AMBIENT_CONFIG: the Mac's file


class Secrets(unittest.TestCase):
    def setUp(self):
        for d in (server._secrets, server._secret_missing):
            d.clear()

    def test_env_first_without_op(self):
        with mock.patch.dict("os.environ", {"AMBIENT_SECRET_HA": "tok-123"}), \
                mock.patch.object(server.subprocess, "run") as run:
            self.assertEqual(server.secret("ha"), "tok-123")
            run.assert_not_called()

    def test_linux_without_op_fails_soft(self):
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch.object(server.sys, "platform", "linux"), \
                mock.patch.object(server, "OP", "/nonexistent/op"), \
                mock.patch.object(server.subprocess, "run") as run:
            self.assertIsNone(server.secret("ics_personal"))
            self.assertIsNone(server._op_token())
            run.assert_not_called()


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class WallServer(unittest.TestCase):
    """A real server on a spare port with config/wall.json and the wall's name allowed."""

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.state = tempfile.mkdtemp(prefix="ambient-state-")
        cls.patches = [
            mock.patch.object(server, "CONFIG", WALL),
            mock.patch.object(server, "PORT", cls.port),
            mock.patch.object(server, "EXTRA_HOSTS", {"wall.ops.markcheli.com"}),
            mock.patch.object(server, "EXTRA_ORIGINS", {"https://wall.ops.markcheli.com"}),
            mock.patch.dict(server.SOURCES, {"quote": (lambda o: {"quote": "q", "author": "a"}, 60),
                                             "tasks": (lambda o: {"titles": ["secret plan"]}, 60),
                                             "money": (lambda o: {"total": 1}, 60)}),
            mock.patch.dict("os.environ", {"AMBIENT_SECRET_KNOWLEDGE": KEY}),
            mock.patch.object(server, "KNOWLEDGE_PROXY", ""),
        ]
        for p in cls.patches:
            p.start()
        cls.old_state = st.STATE_DIR
        st.use_dir(cls.state)
        cls.httpd = server.Server(("127.0.0.1", cls.port), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        for p in cls.patches:
            p.stop()
        st.use_dir(cls.old_state)

    def req(self, path, host=None, method="GET", origin=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
                                   data=b"{}" if method == "POST" else None)
        if host:
            r.add_header("Host", host)
        if origin:
            r.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def test_config_lists_the_walls_slides(self):
        code, cfg = self.req("/api/config", host="wall.ops.markcheli.com")
        self.assertEqual(code, 200)
        self.assertEqual([s["id"] for s in cfg["slides"]], WALL_IDS)

    def test_privacy_mode_hides_the_private_slides(self):
        host = "wall.ops.markcheli.com"
        self.assertEqual(self.req("/api/slide/tasks", host=host)[0], 200)
        st.set_privacy(True)
        try:
            cfg = self.req("/api/config", host=host)[1]
            self.assertTrue(cfg["_privacy"])   # what the knowledge slide follows to drop its text
            self.assertEqual([s["id"] for s in cfg["slides"]], [i for i in WALL_IDS if i not in ("tasks", "money")])
            for sid in ("tasks", "money"):
                self.assertEqual(self.req(f"/api/slide/{sid}", host=host)[0], 403, sid)
        finally:
            st.set_privacy(False)

    def test_knowledge_page_comes_through_without_the_key(self):
        host = "wall.ops.markcheli.com"
        asked = []

        class Up(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append((self.path, self.headers.get("X-API-Key")))
                body = json.dumps({"ambient_mode": "orbit", "email": "someone@example.com",
                                   "nodes": [{"id": "a.md", "title": "A", "summary_short": "what the note says"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors http://127.0.0.1:8765")
                self.send_header("Cache-Control", "public, max-age=31536000, immutable")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.assertEqual(self.req_raw("/api/graph", host), 404)   # off unless AMBIENT_KNOWLEDGE_PROXY is set
        up = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Up)
        threading.Thread(target=up.serve_forever, daemon=True).start()
        try:
            with mock.patch.object(server, "KNOWLEDGE_PROXY", f"http://127.0.0.1:{up.server_port}"):
                src = server.src_knowledge({})["src"]
                self.assertTrue(src.startswith("/ambient#key=kn_"))
                self.assertNotIn(KEY, src)
                r = urllib.request.Request(f"http://127.0.0.1:{self.port}/ambient", headers={"Host": host})
                with urllib.request.urlopen(r, timeout=5) as resp:
                    self.assertEqual(resp.headers["Content-Security-Policy"], "default-src 'self'; frame-ancestors 'self'")
                    self.assertEqual(resp.headers["Cache-Control"], "no-store")
                r = urllib.request.Request(f"http://127.0.0.1:{self.port}/assets/index-Ab_1.js", headers={"Host": host})
                with urllib.request.urlopen(r, timeout=5) as resp:
                    self.assertIn("immutable", resp.headers.get_all("Cache-Control")[0])
                    self.assertEqual(len(resp.headers.get_all("Cache-Control")), 1)
                self.assertEqual(self.req("/api/me", host=host), (200, {"ambient_mode": "orbit"}))   # not whose key it is
                # The queries are the slide's own, whatever is asked; anything else never reaches the app.
                self.req("/api/graph?scope=all&include_diary=true", host=host)
                self.req("/api/graph/layout?scope=all", host=host)
                self.assertEqual(asked, [
                    ("/ambient", None), ("/assets/index-Ab_1.js", None), ("/api/me", KEY),
                    ("/api/graph?scope=default&include_diary=false", KEY), ("/api/graph/layout?scope=default", KEY)])
                asked.clear()
                # Privacy mode: the graph keeps its titles and loses the notes' text on the way out.
                self.assertEqual(self.req("/api/graph", host=host)[1]["nodes"][0]["summary_short"], "what the note says")
                st.set_privacy(True)
                try:
                    self.assertEqual(self.req("/api/graph", host=host)[1]["nodes"], [{"id": "a.md", "title": "A"}])
                finally:
                    st.set_privacy(False)
                asked.clear()
                for p in ("/api/notes/maps/Home.md", "/api/search?q=x", "/assets/../api/me", "/api/recent"):
                    self.assertEqual(self.req_raw(p, host), 404, p)
                self.assertEqual(asked, [])
            with mock.patch.object(server, "KNOWLEDGE_PROXY", "http://127.0.0.1:1"):
                self.assertEqual(self.req("/api/graph", host=host), (502, {"error": "knowledge: URLError"}))
        finally:
            up.shutdown()
            up.server_close()

    def req_raw(self, path, host):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            c.request("GET", path, headers={"Host": host})
            return c.getresponse().status
        finally:
            c.close()

    def test_left_out_slides_are_404(self):
        for sid in LEFT_OUT:
            self.assertEqual(self.req(f"/api/slide/{sid}", host="wall.ops.markcheli.com")[0], 404, sid)
        self.assertEqual(self.req("/api/slide/quote", host="wall.ops.markcheli.com"),
                         (200, {"generated": mock.ANY, "data": {"quote": "q", "author": "a"}}))

    def test_hosts_and_origins(self):
        self.assertEqual(self.req("/api/config", host="evil.example")[0], 421)
        self.assertEqual(self.req("/api/config", host=f"127.0.0.1:{self.port}")[0], 200)
        self.assertEqual(self.req("/api/key", host="wall.ops.markcheli.com", method="POST",
                                  origin="https://wall.ops.markcheli.com")[0], 200)
        self.assertEqual(self.req("/api/key", host="wall.ops.markcheli.com", method="POST",
                                  origin="https://evil.example")[0], 403)


class PrometheusDirect(unittest.TestCase):
    def test_queries_come_from_the_probe(self):
        instant, ranges = server.prometheus_queries()
        self.assertEqual(len(instant), 15)
        self.assertEqual(set(ranges), {"loadSeries", "netInSeries", "netOutSeries"})
        self.assertNotIn("$NET", instant["netIn"] + ranges["netOutSeries"])
        self.assertIn('device!~"lo|docker.*', instant["netIn"])
        self.assertEqual(instant["cores"], "count(count by (cpu) (node_cpu_seconds_total))")

    def test_fetched_answers_make_the_slide(self):
        def fake_get(url, headers=None, timeout=15.0):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["query"][0]
            if "query_range" in url:
                result = [{"metric": {"__name__": n}, "values": [[1, "1.5"], [61, "2"]]}
                          for n in ("node_load1", "node_load5", "node_load15")] if "load" in q else [
                    {"metric": {}, "values": [[1, "10"], [61, "20"]]}]
            elif "mountpoint" in q:
                result = [{"metric": {"mountpoint": "/"}, "value": [1, "1000"]}]
            elif "node_load" in q:
                result = [{"metric": {"__name__": n}, "value": [1, "0.5"]} for n in ("node_load1", "node_load5", "node_load15")]
            elif "topk" in q:
                result = [{"metric": {"name": "nginx"}, "value": [1, "3"]}]
            else:
                result = [{"metric": {}, "value": [1, "42"]}]
            return json.dumps({"status": "success", "data": {"result": result}}).encode()

        server._prom_last.clear()
        with mock.patch.object(server, "PROMETHEUS_URL", "http://prom:9090"), mock.patch.object(server, "get", fake_get):
            d = server.src_server({})
        self.assertEqual((d["cpu"], d["failed"], d["stale"]), (42.0, 0, False))
        self.assertEqual(d["load"], [0.5, 0.5, 0.5])
        self.assertEqual(d["disks"][0]["label"], "System")
        self.assertEqual(d["series"]["load1"], [[1, 1.5], [61, 2.0]])

    def test_all_failing_is_an_error(self):
        server._prom_last.clear()
        with mock.patch.object(server, "PROMETHEUS_URL", "http://prom:9090"), \
                mock.patch.object(server, "get", side_effect=OSError("down")):
            with self.assertRaisesRegex(RuntimeError, "unreachable"):
                server.src_server({})


if __name__ == "__main__":
    unittest.main()

"""The cluster slides' source ("servermap", shared by the flat Cluster map and Cluster 3D slides): the control page's
/api/map files probe-map.sh leaves behind, cut down to what the slides draw, stale when the probe stops, plus the
fake fixture and the slide config. The honeycomb maths (web/hexmap.js) runs under node in tests/hexmap.test.mjs.

    .venv/bin/python -m unittest discover -s tests
"""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import server  # noqa: E402

NOW = 1_800_000_000.0


def pod(name, ns, **kw):
    return {"uid": f"u-{name}", "name": name, "namespace": ns, "owner": f"Deployment/{name.rsplit('-', 1)[0]}",
            "app": ns, "health": "ok", "status": "Running", "ready": "1/1", "restarts": 0,
            "memory_bytes": 50e6, "cpu_cores": 0.1, "net_rx_bytes_per_s": 100.0, "net_tx_bytes_per_s": 50.0,
            "host_network": False, "deploy_age_seconds": 3600, "images": ["secret/image:tag"],
            "argocd_url": "https://argocd.example/x", **kw}


RAW = {
    "metrics_available": True,
    "sources": {"pods": {"available": True, "stale": False}, "metrics": {"available": False, "error": "down"}},
    "namespaces": [
        {"name": "ntfy", "apps": ["ntfy"], "memory_bytes": 50e6, "cpu_cores": 0.1, "pods": [pod("ntfy-abc", "ntfy")]},
        {"name": "tasks", "apps": ["tasks"], "memory_bytes": 50e6, "cpu_cores": 0.1, "pods": [
            pod("tasks-1", "tasks", health="bad", status="CrashLoopBackOff", restarts=7, memory_bytes=None,
                net_rx_bytes_per_s=None, net_tx_bytes_per_s=None),
            pod("tasks-db-0", "tasks", owner="StatefulSet/tasks-db"),
        ]},
        {"name": "plex", "apps": ["plex"], "pods": [pod("plex-0", "plex", host_network=True)]},
    ],
}
ALERTS = {"alerts": [
    {"title": "tasks is crash-looping", "message": "", "epoch": NOW - 600, "priority": 4},
    {"title": "Backup finished", "message": "all good, including tasks-db", "epoch": NOW - 3600, "priority": 3},
    {"title": "ntfy restarted", "message": "", "epoch": NOW - 3 * 86400, "priority": 3},   # outside the 24 h window
    {"title": "subtasks queue long", "message": "", "epoch": NOW - 60, "priority": 3},      # not a whole-word match
]}


class MapPayload(unittest.TestCase):
    def setUp(self):
        self.d = server.map_payload(RAW, ALERTS, {"at": NOW - 20, "via": "https://server.ops.markcheli.com"}, NOW)

    def test_pods_cut_down(self):
        p = self.d["namespaces"][1]["pods"][0]
        self.assertEqual(set(p), {"uid", "name", "workload", "app", "health", "status", "ready", "restarts", "mem", "cpu",
                                  "net", "hostNet", "deployAge"})
        self.assertEqual((p["health"], p["restarts"], p["mem"], p["net"]), ("bad", 7, None, None))
        self.assertNotIn("images", json.dumps(self.d))   # no images, links or specs reach the page
        self.assertNotIn("argocd", json.dumps(self.d))

    def test_values(self):
        ntfy = self.d["namespaces"][0]["pods"][0]
        self.assertEqual(ntfy["net"], 150.0)
        self.assertEqual(ntfy["workload"], "ntfy")
        self.assertEqual(self.d["namespaces"][1]["pods"][1]["workload"], "tasks-db")
        self.assertTrue(self.d["namespaces"][2]["pods"][0]["hostNet"])

    def test_alerts_per_namespace_last_24h_whole_words(self):
        self.assertEqual({ns["name"]: ns["alerts"] for ns in self.d["namespaces"]}, {"ntfy": 0, "tasks": 2, "plex": 0})
        self.assertEqual((self.d["totals"]["alerts24h"], self.d["totals"]["alertsHigh24h"]), (3, 1))

    def test_totals(self):
        t = self.d["totals"]
        self.assertEqual((t["pods"], t["namespaces"], t["restarts"]), (4, 3, 7))
        self.assertEqual(t["health"], {"ok": 3, "warn": 0, "bad": 1, "done": 0})
        self.assertAlmostEqual(t["mem"], 150e6)

    def test_fresh_and_notes(self):
        self.assertFalse(self.d["stale"])
        self.assertEqual(self.d["age"], 20)
        self.assertEqual(self.d["notes"], ["metrics: unavailable"])

    def test_stale_when_old_or_failing(self):
        self.assertTrue(server.map_payload(RAW, {}, {"at": NOW - server.CONTROL_STALE_S - 1}, NOW)["stale"])
        d = server.map_payload(RAW, None, {"at": NOW - 5, "error": "no answer"}, NOW)
        self.assertTrue(d["stale"])
        self.assertEqual(d["totals"]["alerts24h"], 0)


class FromProbeFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patch = mock.patch.object(server, "METRICS", self.tmp)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.tmp)

    def test_no_probe_yet_fails_soft(self):
        with self.assertRaises(RuntimeError):
            server.src_servermap({})

    def test_reads_the_files(self):
        (self.tmp / "control-map.json").write_text(json.dumps(RAW))
        (self.tmp / "control-alerts.json").write_text(json.dumps(ALERTS))
        (self.tmp / "_control.json").write_text(json.dumps({"at": time.time() - 10}))
        d = server.src_servermap({})
        self.assertEqual(d["totals"]["pods"], 4)
        self.assertFalse(d["stale"])

    def test_last_good_map_kept_when_the_probe_fails(self):
        (self.tmp / "control-map.json").write_text(json.dumps(RAW))
        (self.tmp / "_control.json").write_text(json.dumps({"at": time.time(), "error": "no answer"}))
        d = server.src_servermap({})
        self.assertTrue(d["stale"])
        self.assertEqual(d["totals"]["pods"], 4)


class FixtureAndConfig(unittest.TestCase):
    def test_fixture_like_the_real_cluster(self):
        d = server.fixture_servermap({})
        self.assertTrue(d["fixture"])
        self.assertEqual(d["totals"]["namespaces"], 38)
        self.assertTrue(55 <= d["totals"]["pods"] <= 70)
        self.assertTrue(all(d["totals"]["health"][h] for h in ("ok", "warn", "bad", "done")))
        self.assertGreater(d["totals"]["restarts"], 0)
        self.assertTrue(any(ns["alerts"] for ns in d["namespaces"]))
        self.assertEqual(d, {**server.fixture_servermap({}), "at": d["at"], "age": d["age"]})   # fixed numbers

    def test_registered(self):
        fn, ttl = server.SOURCES["servermap"]
        self.assertIs(fn, server.src_servermap)
        self.assertLessEqual(ttl, 30)
        self.assertIs(server.FIXTURES["servermap"], server.fixture_servermap)

    def test_both_slides_follow_the_server_slide(self):
        ids = [s["id"] for s in json.loads(server.CONFIG.read_text())["slides"]]
        i = ids.index("server")
        self.assertEqual(ids[i + 1:i + 3], ["servermap", "server3d"])
        for s in json.loads(server.CONFIG.read_text())["slides"][i + 1:i + 3]:
            self.assertEqual(s["source"], "servermap")
            self.assertTrue((ROOT / "web" / "slides" / f"{s['type']}.js").exists())

    def test_only_the_3d_slide_is_in_rotation(self):
        slides = {s["id"]: s for s in json.loads(server.CONFIG.read_text())["slides"]}
        self.assertIs(slides["servermap"]["enabled"], False)   # kept, but off by default
        self.assertIs(slides["server3d"]["enabled"], True)

    def test_three_is_vendored(self):
        self.assertTrue((ROOT / "web" / "vendor" / "three" / "three.module.min.js").stat().st_size > 100_000)
        self.assertIn("MIT", (ROOT / "web" / "vendor" / "three" / "LICENSE").read_text())


class SlideScript(unittest.TestCase):
    """web/hexmap.js under node (tests/hexmap.test.mjs). Skipped when node isn't installed."""

    def test_hexmap(self):
        node = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "--test", str(ROOT / "tests" / "hexmap.test.mjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()

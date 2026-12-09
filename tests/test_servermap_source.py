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
        self.assertEqual(set(p), {"uid", "name", "workload", "app", "health", "status", "ready", "restarts", "restarting",
                                  "bootRestart", "mem", "cpu", "net", "hostNet", "deployAge", "deployedAt", "job"})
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

    def test_restarting_follows_the_control_page(self):
        # After a node reboot every pod has a restart, but the control page leaves boot restarts out of `restarting`:
        # the slide rings and counts only what it says, never every pod with restarts > 0.
        raw = {"namespaces": [{"name": "n", "pods": [
            pod("booted-1", "n", restarts=1, restarting=False),
            pod("crash-1", "n", health="bad", status="CrashLoopBackOff", restarts=4, restarting=True),
            pod("late-1", "n", restarts=2, restarting=True, health="bad"),
        ]}]}
        d = server.map_payload(raw, None, {"at": NOW}, NOW)
        self.assertEqual([p["restarting"] for p in d["namespaces"][0]["pods"]], [False, True, True])
        self.assertEqual((d["totals"]["restarts"], d["totals"]["restarting"]), (7, 2))

    def test_ring_inputs_passed_through(self):
        # What the rings and the Restarts colour need (web/hexmap.js ringKind, countedRestarts): the boot window, which
        # pods' last restart was the boot, when each revision rolled out and which pods are Job runs.
        raw = {"node_boot_at": "2026-12-09T12:41:51Z", "boot_settle_seconds": 900, "namespaces": [{"name": "n", "pods": [
            pod("booted-1", "n", restarts=1, boot_restart=True, restarting=False, deployed_at="2026-12-07T14:12:22Z"),
            pod("dump-1", "n", owner="Job/n-db-dump-1", health="done", deployed_at="2026-12-09T01:30:00Z"),
        ]}]}
        d = server.map_payload(raw, None, {"at": NOW}, NOW)
        self.assertEqual(d["boot"], {"at": "2026-12-09T12:41:51Z", "settle": 900})
        booted, dump = d["namespaces"][0]["pods"]
        self.assertEqual((booted["bootRestart"], booted["deployedAt"], booted["job"]), (True, "2026-12-07T14:12:22Z", False))
        self.assertEqual((dump["bootRestart"], dump["job"]), (False, True))

    def test_restarting_without_the_field(self):
        # An older control page without `restarting`: only failing pods count, not every pod that restarted.
        raw = {"namespaces": [{"name": "n", "pods": [pod("a-1", "n", restarts=1), pod("b-1", "n", health="bad", restarts=3)]}]}
        d = server.map_payload(raw, None, {"at": NOW}, NOW)
        self.assertEqual([p["restarting"] for p in d["namespaces"][0]["pods"]], [False, True])

    def test_totals(self):
        t = self.d["totals"]
        self.assertEqual((t["pods"], t["namespaces"], t["restarts"], t["restarting"]), (4, 3, 7, 1))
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


def incident(title, state, last_ago, first_ago=None, back_ago=None, status="open", note=None, failures=1, message=""):
    sub = [{"title": title, "message": message, "epoch": NOW - (first_ago or last_ago), "recovery": False, "tags": []}]
    if back_ago:
        sub.insert(0, {"title": f"{title} recovered", "message": "", "epoch": NOW - back_ago, "recovery": True})
    return {"title": title, "state": state, "first_epoch": NOW - (first_ago or last_ago), "last_epoch": NOW - last_ago,
            "failures": failures, "count": len(sub), "status": status, "alerts": sub,
            "triage": {"status": status, "note": note, "set_by": "someone@example.com"} if note else None}


INCIDENTS = {"incidents": [
    incident("cron job recovered: tasks backup", "recovered", 1800, first_ago=5400, back_ago=1800, status="resolved",
             note="Disk scrub at the same time.   Moved the job."),
    incident("tasks is crash-looping", "firing", 120, first_ago=3000, failures=9),
    incident("Uptime Kuma: plex down", "quiet", 7000, status="investigating"),
    incident("TLS certificate for knowledge renews soon", "firing", 4 * 86400),   # outside the 24 h window
    incident("x" * 300, "firing", 60, message="mentions ntfy in the body"),
]}


class AlertLists(unittest.TestCase):
    def setUp(self):
        self.d = server.map_payload(RAW, ALERTS, {"at": NOW - 20}, NOW, INCIDENTS)
        self.ns = {ns["name"]: ns for ns in self.d["namespaces"]}

    def test_incidents_per_namespace_firing_first(self):
        tasks = self.ns["tasks"]
        self.assertEqual(tasks["alerts"], 2)   # a failure and its recovery are one incident, not two mentions
        self.assertEqual([a["state"] for a in tasks["alertList"]], ["firing", "recovered"])
        self.assertEqual(tasks["alertMore"], 0)
        firing, back = tasks["alertList"]
        self.assertEqual((firing["count"], firing["first"], firing["review"], firing["note"]), (9, NOW - 3000, None, None))
        self.assertEqual((back["back"], back["review"], back["note"]), (NOW - 1800, "resolved", "Disk scrub at the same time. Moved the job."))
        self.assertEqual(self.ns["plex"]["alertList"][0]["review"], "investigating")

    def test_body_matches_titles_clipped_no_people(self):
        ntfy = self.ns["ntfy"]["alertList"]
        self.assertEqual(len(ntfy), 1)
        self.assertEqual(len(ntfy[0]["title"]), 100)
        self.assertNotIn("example.com", json.dumps(self.d))   # who reviewed an alert stays on the control page

    def test_namespace_label_wins_over_text_matches(self):
        g = {"incidents": [incident("k3s pod restarting repeatedly", "recovered", 100,
                                    message="Labels:\n - container = plex-agent\n - namespace = tasks")]}
        lists = {ns["name"]: ns.get("alertList") for ns in server.map_payload(RAW, None, {"at": NOW}, NOW, g)["namespaces"]}
        self.assertEqual(len(lists["tasks"]), 1)
        self.assertFalse(lists.get("plex"))

    def test_grafana_state_prefix_dropped(self):
        g = {"incidents": [incident("\U0001f6a8 [FIRING:2] k3s pod restarting repeatedly Homelab alerts (critical)", "recovered",
                                    100, message="namespace = tasks")]}
        tasks = next(ns for ns in server.map_payload(RAW, None, {"at": NOW}, NOW, g)["namespaces"] if ns["name"] == "tasks")
        self.assertEqual(tasks["alertList"][0]["title"], "k3s pod restarting repeatedly (critical)")

    def test_capped_with_a_count_of_the_rest(self):
        many = {"incidents": [incident(f"tasks alert {i}", "recovered", 100 + i) for i in range(5)]}
        tasks = next(ns for ns in server.map_payload(RAW, None, {"at": NOW}, NOW, many)["namespaces"] if ns["name"] == "tasks")
        self.assertEqual((len(tasks["alertList"]), tasks["alertMore"], tasks["alerts"]), (server.ALERT_LIST_MAX, 2, 5))
        self.assertEqual(tasks["alertList"][0]["title"], "tasks alert 0")   # newest first

    def test_without_incidents_raw_alerts_listed(self):
        d = server.map_payload(RAW, ALERTS, {"at": NOW}, NOW)
        tasks = next(ns for ns in d["namespaces"] if ns["name"] == "tasks")
        self.assertEqual(tasks["alerts"], 2)
        self.assertEqual([a["title"] for a in tasks["alertList"]], ["tasks is crash-looping", "Backup finished"])
        self.assertEqual({a["state"] for a in tasks["alertList"]}, {"alert"})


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

    def test_incidents_used_only_while_fresh(self):
        (self.tmp / "control-map.json").write_text(json.dumps(RAW))
        (self.tmp / "control-alerts.json").write_text(json.dumps({"alerts": []}))
        (self.tmp / "_control.json").write_text(json.dumps({"at": time.time()}))
        now = time.time()
        inc = {"incidents": [{"title": "tasks is crash-looping", "state": "firing", "first_epoch": now - 60,
                              "last_epoch": now - 60, "failures": 1, "status": "open", "alerts": []}]}
        f = self.tmp / "control-incidents.json"
        f.write_text(json.dumps(inc))
        tasks = lambda: next(ns for ns in server.src_servermap({})["namespaces"] if ns["name"] == "tasks")
        self.assertEqual(tasks()["alertList"][0]["title"], "tasks is crash-looping")
        old = now - server.INCIDENTS_FRESH_S - 5
        import os
        os.utime(f, (old, old))
        self.assertEqual(tasks()["alertList"], [])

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
        def fixed(x):   # the sample alerts are dated relative to now; everything else is fixed numbers
            return {**x, "at": None, "age": None, "namespaces": [{**ns, "alertList": [a["title"] for a in ns["alertList"]]}
                                                                for ns in x["namespaces"]]}
        self.assertEqual(fixed(d), fixed(server.fixture_servermap({})))
        tasks = next(ns for ns in d["namespaces"] if ns["name"] == "tasks")
        self.assertEqual(len(tasks["alertList"]), server.ALERT_LIST_MAX)
        self.assertEqual(tasks["alertList"][0]["state"], "firing")
        self.assertTrue(any(a["note"] for ns in d["namespaces"] for a in ns["alertList"]))

    def test_registered(self):
        fn, ttl = server.SOURCES["servermap"]
        self.assertIs(fn, server.src_servermap)
        self.assertLessEqual(ttl, 30)
        self.assertIs(server.FIXTURES["servermap"], server.fixture_servermap)

    def test_both_slides_follow_the_server_slide(self):
        slides = json.loads(server.CONFIG.read_text())["slides"]
        ids = [s["id"] for s in slides]
        i = ids.index("server")
        self.assertEqual(ids[i + 1:i + 3], ["servermap", "server3d"])
        flat, c3d = slides[i + 1:i + 3]
        self.assertEqual(flat["source"], "servermap")
        self.assertEqual((c3d["type"], c3d["source"]), ("control3d", "control3d"))
        for s in (flat, c3d):
            self.assertTrue((ROOT / "web" / "slides" / f"{s['type']}.js").exists())

    def test_only_the_3d_slide_is_in_rotation(self):
        slides = {s["id"]: s for s in json.loads(server.CONFIG.read_text())["slides"]}
        self.assertIs(slides["servermap"]["enabled"], False)   # kept, but off by default
        self.assertIs(slides["server3d"]["enabled"], True)

    def test_cluster_3d_is_the_control_page(self):
        """The 3D code lives in 83rr-control: the slide is its kiosk page, and no copy of three.js is left here."""
        fn, _ = server.SOURCES["control3d"]
        self.assertEqual(fn({}), {"src": "https://server.ops.markcheli.com/?view=3d&kiosk=1"})
        self.assertEqual(fn({"url": "https://x.example/?kiosk=1"}), {"src": "https://x.example/?kiosk=1"})
        slide = next(s for s in json.loads(server.CONFIG.read_text())["slides"] if s["id"] == "server3d")
        self.assertEqual(fn(slide["options"])["src"], server.CONTROL3D_URL)
        self.assertFalse((ROOT / "web" / "vendor" / "three").exists())
        self.assertFalse((ROOT / "web" / "slides" / "server3d.js").exists())


class SlideScript(unittest.TestCase):
    """web/hexmap.js and web/slides/control3d.js under node (tests/hexmap.test.mjs, tests/control3d_slide.test.mjs).
    Skipped when node isn't installed."""

    def run_node(self, name):
        node = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "--test", str(ROOT / "tests" / name)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_hexmap(self):
        self.run_node("hexmap.test.mjs")

    def test_control3d(self):
        self.run_node("control3d_slide.test.mjs")


if __name__ == "__main__":
    unittest.main()

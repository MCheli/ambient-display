"""The To do slide's data: open tasks split by owner into the four quadrants, done items left out, the fixture.

    .venv/bin/python -m unittest discover -s tests
"""
import datetime as dt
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

NOW = dt.datetime(2026, 11, 23, 12, 0, tzinfo=dt.timezone.utc)


def task(title, owner=None, status=None, days=0, position=0, **extra):
    t = {"title": title, "created_at": (NOW - dt.timedelta(days=days)).isoformat().replace("+00:00", "Z"),
         "position": position, **extra}
    if owner:
        t["owner"] = owner
    if status:
        t["status"] = status
    return t


class SplitByOwner(unittest.TestCase):
    def titles(self, split):
        return {k: [t["title"] for t in v] for k, v in split.items()}

    def test_human_and_agent_land_in_their_quadrants(self):
        s = server.split_tasks([task("mine", "human"), task("theirs", "agent", "open"), task("mine too", "human")], NOW)
        self.assertEqual(self.titles(s), {"mine": ["mine", "mine too"], "agents": ["theirs"]})

    def test_missing_owner_is_mine(self):
        """An older API (no owner field at all) puts everything in Mark's list and leaves the agents' quadrant empty."""
        s = server.split_tasks([task("a"), task("b"), task("c", owner="")], NOW)
        self.assertEqual(self.titles(s), {"mine": ["a", "b", "c"], "agents": []})

    def test_unknown_owner_is_mine(self):
        self.assertEqual(self.titles(server.split_tasks([task("x", "robot")], NOW)), {"mine": ["x"], "agents": []})

    def test_done_items_are_left_out(self):
        s = server.split_tasks([task("open", "agent", "open"), task("finished", "agent", "done"),
                                task("also finished", "human", "completed"), task("closed", completed_at="2026-11-20T10:00:00Z"),
                                task("in progress", "agent", "in_progress"), task("blocked", "agent", "blocked")], NOW)
        self.assertEqual(self.titles(s), {"mine": [], "agents": ["open", "in progress", "blocked"]})

    def test_item_fields(self):
        s = server.split_tasks([task("old one", "agent", "blocked", days=16, push_forward_count=2),
                                task("fresh", days=0), task("", "human", position=-1)], NOW)
        self.assertEqual(s["agents"], [{"title": "old one", "daysOpen": 16, "pushed": 2, "status": "blocked"}])
        self.assertEqual(s["mine"], [{"title": "(untitled)", "daysOpen": 0, "pushed": 0},   # position -1 sorts first
                                     {"title": "fresh", "daysOpen": 0, "pushed": 0}])      # no status field: none sent

    def test_marker_reads_agent_status(self):
        """The live API keeps "status" as the app's open/completed/canceled and sends the work state as "agent_status"."""
        s = server.split_tasks([task("working", "agent", "open", agent_status="in_progress"),
                                task("stuck", "agent", "open", agent_status="blocked"),
                                task("wrapped up", "agent", "open", agent_status="done"),
                                task("finished", "agent", "completed", agent_status="done"),
                                task("dropped", "agent", "canceled", agent_status="open"),
                                task("legacy", "agent", "in_progress"),             # no agent_status: falls back to status
                                task("mine", "human", "open", agent_status=None)], NOW)
        self.assertEqual([(t["title"], t["status"]) for t in s["agents"]],
                         [("working", "in_progress"), ("stuck", "blocked"), ("legacy", "in_progress")])
        self.assertEqual([t["title"] for t in s["mine"]], ["mine"])

    def test_keeps_the_apps_order(self):
        s = server.split_tasks([task("third", position=3), task("first", position=1), task("second", position=2)], NOW)
        self.assertEqual([t["title"] for t in s["mine"]], ["first", "second", "third"])


class TasksSource(unittest.TestCase):
    """src_tasks against a fake Tasks API: the query it sends and the shape it returns."""

    def fetch(self, open_tasks, completed=()):
        calls = []

        def fake_get(url, headers=None, timeout=15.0):
            calls.append(url)
            cat = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["category"][0]
            return json.dumps({"cycle": {"started_at": "2026-11-17T00:00:00Z"},
                               "tasks": {"open": open_tasks.get(cat, []), "completed": list(completed)}}).encode()

        with mock.patch.object(server, "secret", lambda name: "k"), mock.patch.object(server, "get", fake_get):
            return server.src_tasks({}), calls

    def test_asks_for_every_owner(self):
        _, calls = self.fetch({})
        self.assertEqual(len(calls), 2)
        for url in calls:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            self.assertEqual(q["owner"], ["all"], url)
            self.assertIn(q["category"][0], ("personal", "professional"))
        self.assertTrue(all(u.startswith(server.TASKS_URL + "/api/cycles/current?") for u in calls))

    def test_four_quadrants(self):
        data, _ = self.fetch({"personal": [task("p mine"), task("p agent", "agent", "open", agent_status="in_progress")],
                              "professional": [task("w mine", "human")]}, completed=[{"title": "done"}])
        self.assertEqual([t["title"] for t in data["personal"]["mine"]], ["p mine"])
        self.assertEqual([t["title"] for t in data["personal"]["agents"]], ["p agent"])
        self.assertEqual(data["personal"]["agents"][0]["status"], "in_progress")
        self.assertEqual([t["title"] for t in data["professional"]["mine"]], ["w mine"])
        self.assertEqual(data["professional"]["agents"], [])
        self.assertEqual((data["personal"]["done"], data["personal"]["since"]), (1, "2026-11-17T00:00:00Z"))

    def test_old_api_without_owner_still_renders(self):
        """The API change isn't live yet: no owner or status fields anywhere = today's lists plus empty agent quadrants."""
        data, _ = self.fetch({"personal": [task("a"), task("b")], "professional": [task("c")]})
        self.assertEqual(len(data["personal"]["mine"]), 2)
        self.assertEqual(len(data["professional"]["mine"]), 1)
        self.assertEqual((data["personal"]["agents"], data["professional"]["agents"]), ([], []))
        self.assertNotIn("status", data["personal"]["mine"][0])

    def test_no_key_fails_soft(self):
        with mock.patch.object(server, "secret", lambda name: None):
            with self.assertRaises(RuntimeError):
                server.src_tasks({})


class Freshness(unittest.TestCase):
    """The cache and the warmer together: a task an agent adds shows up on the screen within a minute.
    (v1.2.0 cached tasks 120 s and warmed every 60 s, so the agents' quadrants could show data up to 3 minutes old:
    ten agent items made right after a warm were missing when the display was opened a minute later.)"""

    SLIDE = {"id": "tasks", "type": "tasks", "source": "tasks", "private": True}

    def test_worst_case_age_is_under_a_minute(self):
        self.assertLessEqual(server.SOURCES["tasks"][1] + server.WARM_EVERY, 60)

    def test_new_agent_item_reaches_the_screen_within_a_minute(self):
        clock = [0.0]
        added_at = None

        def fake_get(url, headers=None, timeout=15.0):
            cat = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["category"][0]
            new = added_at is not None and clock[0] >= added_at and cat == "personal"
            return json.dumps({"tasks": {"open": [task("new", "agent", "open", agent_status="open")] if new else []}}).encode()

        with mock.patch.object(server, "secret", lambda name: "k"), mock.patch.object(server, "get", fake_get), \
             mock.patch.object(server.time, "time", lambda: clock[0]), \
             mock.patch.object(server.st, "privacy_on", lambda: False), \
             mock.patch.object(server, "screen_config", lambda cfg=None: {"slides": [self.SLIDE]}), \
             mock.patch.dict(server._cache, clear=True):
            seen = None
            for step in range(0, 400):
                clock[0] = float(step)
                if step % server.WARM_EVERY == 0:
                    server.warm_once()
                    if added_at is None and step >= 120:
                        added_at = step + 1            # the worst moment: just after a warm fetched without it
                if added_at is not None and server.slide_data(self.SLIDE)["personal"]["agents"]:
                    seen = step
                    break
        self.assertIsNotNone(seen, "the new agent item never showed")
        self.assertLessEqual(seen - added_at, 60)


class Fixture(unittest.TestCase):
    def test_fixture_needs_no_network_and_covers_every_state(self):
        with mock.patch.object(server, "get", side_effect=AssertionError("fixture must not fetch")), \
             mock.patch.object(server, "secret", side_effect=AssertionError("fixture must not read secrets")):
            d = server.fixture_tasks({})
        self.assertTrue(d["fixture"])
        for cat in ("personal", "professional"):
            self.assertEqual(set(d[cat]) >= {"mine", "agents", "done"}, True)
            for t in d[cat]["mine"] + d[cat]["agents"]:
                self.assertTrue(t["title"].startswith("Sample: "), t)   # never mistakable for a real task
        self.assertEqual({t["status"] for t in d["personal"]["agents"]}, {"open", "in_progress", "blocked"})
        self.assertGreater(len(d["professional"]["mine"]), 8)          # overflows a quadrant: shows "+ N more"
        self.assertEqual(d["professional"]["agents"], [])               # one empty quadrant: "Nothing open"
        self.assertIn("tasks", server.FIXTURES)

    def test_shipped_slide_is_still_private(self):
        """config/slides.json: the To do slide keeps id "tasks" and "private": true so privacy mode hides the whole slide."""
        cfg = json.loads(server.CONFIG.read_text())
        slide = next(s for s in cfg["slides"] if s["id"] == "tasks")
        self.assertEqual((slide["type"], slide["source"], slide["private"]), ("tasks", "tasks", True))


class SlideScript(unittest.TestCase):
    """The page side (web/slides/tasks.js): node runs tests/tasks_slide.test.mjs. Skipped when node isn't installed."""

    def test_quadrant_rows(self):
        node = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "--test", str(ROOT / "tests" / "tasks_slide.test.mjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()

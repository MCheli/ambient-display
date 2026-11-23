"""Drives idle_kiosk.main() on a fake clock with the Mac (idle time, Chrome, the page's visibility) stubbed out.

    .venv/bin/python -m unittest discover -s tests
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import idle_kiosk as k  # noqa: E402


class Stop(Exception):
    pass


class FakeProc:
    pids = iter(range(1000, 2000))

    def __init__(self):
        self.pid, self.dead = next(self.pids), False

    def poll(self):
        return 0 if self.dead else None


class Mac:
    """Scripted world: idle(t) gives HID idle seconds at time t, visible(t) what the page reports (True/False/None)."""

    def __init__(self, idle, visible=lambda t: True, front="Claude", requests=(), server=lambda t: True):
        self.t, self.idle, self.visible, self.front = 0.0, idle, visible, front
        self.requests = list(requests)  # times at which the menu bar asks to start the display
        self.server = server
        self.shown, self.hidden, self.reasons, self.reports = [], [], [], []

    def run(self, seconds):
        def sleep(s):
            self.t += s
            if self.t >= seconds:
                raise Stop

        def show(why=None):
            self.shown.append(self.t)
            self.reasons.append(why)
            return FakeProc()

        def take_show_request():
            due = [r for r in self.requests if r <= self.t]
            for r in due:
                self.requests.remove(r)
            return bool(due)

        patches = [
            mock.patch.object(k.time, "time", lambda: self.t),
            mock.patch.object(k.time, "sleep", sleep),
            mock.patch.object(k, "idle_seconds", lambda: self.idle(self.t)),
            mock.patch.object(k, "server_up", lambda: self.server(self.t)),
            mock.patch.object(k.st, "take_show_request", take_show_request),
            mock.patch.object(k, "report", lambda **kw: self.reports.append((self.t, kw))),
            mock.patch.object(k, "last_input_was_space", lambda idle: False),
            mock.patch.object(k, "kill_strays", lambda: None),
            mock.patch.object(k, "show", show),
            mock.patch.object(k, "hide", lambda p, why="input detected": self.hidden.append((self.t, why))),
            mock.patch.object(k, "kiosk_visible", lambda pid: (self.visible(self.t), self.front)),
            mock.patch.object(k.signal, "signal", lambda *a: None),
            mock.patch("builtins.print", lambda *a, **kw: None),
        ]
        for p in patches:
            p.start()
        try:
            k.main()
        except Stop:
            pass
        finally:
            for p in reversed(patches):
                p.stop()
        return self


THRESHOLD = k.IDLE_MINUTES * 60


class Watcher(unittest.TestCase):
    def test_shows_after_idle_and_stays_up_while_visible(self):
        mac = Mac(idle=lambda t: t).run(THRESHOLD + 600)
        self.assertEqual(len(mac.shown), 1)
        self.assertEqual(mac.hidden, [])

    def test_input_hides(self):
        # idle until 100 s past the threshold, then someone touches the Mac
        touch = THRESHOLD + 100
        mac = Mac(idle=lambda t: t if t < touch else 0.5).run(touch + 10)
        self.assertEqual(len(mac.shown), 1)
        self.assertEqual([why for _, why in mac.hidden], ["input detected"])

    def test_covered_without_input_is_relaunched(self):
        # the bug: an app comes to the front by itself an hour in; nobody touches the Mac
        covered_at = THRESHOLD + 3600
        mac = Mac(idle=lambda t: t, visible=lambda t: t < covered_at).run(covered_at + 20)
        self.assertEqual(len(mac.shown), 2)
        self.assertEqual(len(mac.hidden), 1)
        t, why = mac.hidden[0]
        self.assertIn("covered by Claude", why)
        self.assertLessEqual(t - covered_at, (k.HIDDEN_POLLS + 1) * k.POLL_S)

    def test_one_hidden_poll_is_not_enough(self):
        blip = THRESHOLD + 600
        mac = Mac(idle=lambda t: t, visible=lambda t: not (blip <= t < blip + k.POLL_S)).run(blip + 60)
        self.assertEqual(len(mac.shown), 1)

    def test_unknown_visibility_never_relaunches(self):
        mac = Mac(idle=lambda t: t, visible=lambda t: None).run(THRESHOLD + 3600)
        self.assertEqual(len(mac.shown), 1)

    def test_keeps_getting_covered_backs_off(self):
        start = THRESHOLD + 600
        mac = Mac(idle=lambda t: t, visible=lambda t: t < start).run(start + 1800)
        gaps = [b - a for a, b in zip(mac.shown[1:], mac.shown[2:])]
        self.assertTrue(gaps, "should have relaunched more than once")
        self.assertTrue(all(b >= a for a, b in zip(gaps, gaps[1:])), gaps)
        self.assertGreaterEqual(gaps[-1], k.RESHOW_BACKOFF_S[-2])
        self.assertLess(len(mac.shown), 15)

    def test_input_resets_backoff(self):
        # covered long enough to reach a long backoff, then real input, then covered again: relaunch promptly
        covered, touch = THRESHOLD + 600, THRESHOLD + 1200
        again = touch + THRESHOLD + 600
        mac = Mac(idle=lambda t: t if t < touch else t - touch,
                  visible=lambda t: not (covered <= t < touch) and t < again).run(again + 40)
        self.assertIn("input detected", [why for _, why in mac.hidden])
        first_after = min(t for t in mac.shown if t >= again)
        self.assertLessEqual(first_after - again, (k.HIDDEN_POLLS + 1) * k.POLL_S)

    def test_crashed_chrome_comes_back(self):
        procs = []
        orig = FakeProc.__init__

        def init(self):
            orig(self)
            procs.append(self)

        with mock.patch.object(FakeProc, "__init__", init):
            mac = Mac(idle=lambda t: t)
            crash = THRESHOLD + 300
            vis = mac.visible

            def visible(t):
                if t >= crash and len(procs) == 1:
                    procs[0].dead = True
                return vis(t)

            mac.visible = visible
            mac.run(crash + 20)
        self.assertEqual(len(mac.shown), 2)


class StartNow(unittest.TestCase):
    def test_menu_request_shows_before_idle_threshold(self):
        asked = 30.0
        mac = Mac(idle=lambda t: t, requests=[asked]).run(asked + 60)
        self.assertEqual(len(mac.shown), 1)
        self.assertLessEqual(mac.shown[0] - asked, k.POLL_S)
        self.assertIn("menu bar", mac.reasons[0])
        self.assertEqual(mac.hidden, [])

    def test_request_needs_the_server(self):
        mac = Mac(idle=lambda t: t, requests=[30.0], server=lambda t: False).run(90)
        self.assertEqual(mac.shown, [])

    def test_input_after_a_requested_start_still_closes_it(self):
        asked, touch = 30.0, 60.0
        mac = Mac(idle=lambda t: t if t < touch else 0.5, requests=[asked]).run(touch + 10)
        self.assertEqual([why for _, why in mac.hidden], ["input detected"])

    def test_status_is_reported(self):
        mac = Mac(idle=lambda t: t).run(THRESHOLD + 120)
        showing = [kw["showing"] for _, kw in mac.reports if "showing" in kw]
        self.assertEqual(showing, [False, True])
        times = [t for t, _ in mac.reports]
        self.assertGreater(len(times), 5)
        self.assertTrue(all(b - a <= k.HEARTBEAT_S + k.POLL_S for a, b in zip(times, times[1:])), times)


class KioskVisible(unittest.TestCase):
    def test_page_answer_wins(self):
        with mock.patch.object(k, "front_app", lambda: (42, "Google Chrome")), \
             mock.patch.object(k, "page_visible", lambda: False):
            self.assertEqual(k.kiosk_visible(42), (False, "Google Chrome"))

    def test_falls_back_to_frontmost(self):
        with mock.patch.object(k, "page_visible", lambda: None):
            with mock.patch.object(k, "front_app", lambda: (42, "Google Chrome")):
                self.assertEqual(k.kiosk_visible(42), (True, "Google Chrome"))
            with mock.patch.object(k, "front_app", lambda: (7, "Terminal")):
                self.assertEqual(k.kiosk_visible(42), (False, "Terminal"))

    def test_locked_screen_is_unknown(self):
        with mock.patch.object(k, "front_app", lambda: (179, "loginwindow")), \
             mock.patch.object(k, "page_visible", lambda: False):
            self.assertEqual(k.kiosk_visible(42), (None, "loginwindow"))


if __name__ == "__main__":
    unittest.main()

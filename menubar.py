"""Menu bar icon for the home display: is it running, which version, what's on screen, plus two controls.

    Ambient display 1.1.0 (abc1234)
    Server: running for 3 h 12 min
    Display: on screen for 4 min, showing Calendar      (or: off, starts after 2 min idle)
    Last shown: today 10:42
    Slides: 8 in rotation
    ----
    Start display now          leaves a request the idle watcher picks up within 2 s
    Privacy mode               the whole house's toggle in Home Assistant: hides slides marked "private" (To do,
                               Spending) on every display and stops the transcriber listening
    ----
    Open slideshow preview / Open logs

The icon is an outline monitor while idle, a filled one while the display is up, and a crossed-out one when the
server or the idle watcher isn't running. Status comes from the server's /api/status, polled in the background so a
slow answer never freezes the menu; when the server is down the idle watcher's own status file still shows.

Run by the LaunchAgent com.markcheli.ambient-menubar (KeepAlive). Needs rumps (in .venv, see pyproject.toml).
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import AppKit  # pyobjc, installed with rumps
import rumps

import ambient_state as st

URL = "http://127.0.0.1:8765/"
HERE = Path(__file__).resolve().parent
ICONS = {k: str(HERE / "menubar" / f"icon-{k}.png") for k in ("idle", "showing", "trouble")}
LOGS = Path.home() / "Library/Logs/ambient-display"
POLL_S = 3.0


def ago(seconds: float) -> str:
    m = int(seconds // 60)
    if m < 1:
        return "under a minute"
    if m < 60:
        return f"{m} min"
    h, m = divmod(m, 60)
    if h < 48:
        return f"{h} h {m} min" if m else f"{h} h"
    return f"{h // 24} days"


def clock(ts: float | None) -> str:
    if not ts:
        return "not yet"
    t = time.localtime(ts)
    day = "today" if time.strftime("%F", t) == time.strftime("%F") else time.strftime("%a %b %-d", t)
    return f"{day} {time.strftime('%-I:%M %p', t)}"


class Poller(threading.Thread):
    """Fetches /api/status every few seconds off the main thread; the menu only ever reads .latest."""

    def __init__(self):
        super().__init__(daemon=True)
        self.latest: dict | None = None
        self.wake = threading.Event()

    def run(self):
        while True:
            try:
                self.latest = json.loads(urllib.request.urlopen(URL + "api/status", timeout=2).read())
            except Exception:
                self.latest = None
            self.wake.wait(POLL_S)
            self.wake.clear()


class AmbientMenu(rumps.App):
    def __init__(self):
        super().__init__("Ambient display", icon=ICONS["idle"], template=True, quit_button=None)
        self.i_version = rumps.MenuItem("Ambient display")
        self.i_server = rumps.MenuItem("Server: checking…")
        self.i_display = rumps.MenuItem("Display: checking…")
        self.i_last = rumps.MenuItem("Last shown: …")
        self.i_slides = rumps.MenuItem("Slides: …")
        self.i_start = rumps.MenuItem("Start display now", callback=self.start_now)
        self.i_privacy = rumps.MenuItem("Privacy mode", callback=self.toggle_privacy)
        self.menu = [self.i_version, self.i_server, self.i_display, self.i_last, self.i_slides, None,
                     self.i_start, self.i_privacy, None,
                     rumps.MenuItem("Open slideshow preview", callback=lambda _: subprocess.run(["/usr/bin/open", URL])),
                     rumps.MenuItem("Open logs", callback=lambda _: subprocess.run(["/usr/bin/open", str(LOGS)]))]
        self.poller = Poller()
        self.poller.start()
        self.local_version = f"{st.version()} ({st.commit()})"
        self.asked_at = 0.0
        self.privacy_failed_at = 0.0   # the last privacy click that didn't reach Home Assistant
        self.shown_icon = ICONS["idle"]
        rumps.Timer(self.refresh, 1.0).start()

    # ---------------------------------------------------------------- actions
    def start_now(self, _):
        st.request_show()
        self.asked_at = time.time()
        self.i_display.title = "Display: starting…"
        self.poller.wake.set()

    def toggle_privacy(self, _):
        on = not (self.poller.latest or {}).get("privacy", False)

        def send():   # off the main thread: Home Assistant may take a few seconds, or not answer
            try:
                req = urllib.request.Request(URL + "api/privacy", data=json.dumps({"on": on}).encode(), method="POST")
                urllib.request.urlopen(req, timeout=12).read()
            except Exception:
                self.privacy_failed_at = time.time()
            self.poller.wake.set()

        threading.Thread(target=send, daemon=True).start()

    # ---------------------------------------------------------------- display
    def refresh(self, _):
        s = self.poller.latest
        privacy = bool((s or {}).get("privacy"))
        self.i_privacy.state = 1 if privacy else 0
        kiosk = (s or {}).get("kiosk") or st.read_json(st.KIOSK)
        alive = time.time() - kiosk.get("heartbeat", 0) < st.KIOSK_STALE_S if kiosk else False

        if s:
            self.i_version.title = f"Ambient display {s.get('version', '?')} ({s.get('commit', '?')})"
            self.i_server.title = f"Server: running for {ago(s.get('uptime', 0))}"
            private = s.get("slides", {}).get("private", [])
            n = s.get("slides", {}).get("enabled", 0)
            hidden = f", {', '.join(private)} hidden" if privacy and private else ""
            self.i_slides.title = f"Slides: {n - (len(private) if privacy else 0)} in rotation{hidden}"
            unreachable = not s.get("privacy_known", True) or time.time() - self.privacy_failed_at < 20
            self.i_privacy.title = ("Privacy mode (Home Assistant isn't answering)" if unreachable else
                                    f"Privacy mode, whole house (hide {', '.join(private)})" if private else
                                    "Privacy mode, whole house")
        else:
            self.i_version.title = f"Ambient display {self.local_version}"
            self.i_server.title = "Server: not answering (see Open logs)"
            self.i_slides.title = "Slides: unknown while the server is down"

        if not alive:
            self.i_display.title = "Display: idle watcher not running"
        elif kiosk.get("showing"):
            slide = ((s or {}).get("showing") or {}).get("title")
            self.i_display.title = (f"Display: on screen for {ago(time.time() - kiosk.get('since', time.time()))}"
                                    + (f", showing {slide}" if slide else ""))
        elif time.time() - self.asked_at < 8:
            self.i_display.title = "Display: starting…"
        else:
            mins = kiosk.get("idle_minutes")
            self.i_display.title = f"Display: off, starts after {mins:g} min idle" if mins else "Display: off"
        self.i_last.title = f"Last shown: {clock(kiosk.get('last_shown'))}"

        icon = ICONS["trouble"] if not (s and alive) else ICONS["showing"] if kiosk.get("showing") else ICONS["idle"]
        if icon != self.shown_icon:
            self.icon, self.shown_icon = icon, icon


def main() -> None:
    # A menu bar app, not a Dock app: set before NSApplication starts (a plain python has no Info.plist to say it).
    AppKit.NSBundle.mainBundle().infoDictionary()["LSUIElement"] = "1"
    AmbientMenu().run()


if __name__ == "__main__":
    main()

"""Screen-saver-style launcher for the home display.

Watches the Mac's HID idle time. After IDLE_MINUTES with no keyboard or mouse input it
opens http://127.0.0.1:8765/ in a full-screen Chrome kiosk window (separate profile, so
it never touches the everyday Chrome or the Claude extension). As soon as there is input
again it closes that window. Replaces WebViewScreenSaver, whose Homebrew cask was
disabled on 2026-10-12 for failing Gatekeeper.

While it is up it also checks that the window can really be seen. An app that comes to the
front by itself, with no keyboard or mouse input (the Claude desktop app relaunching after
an auto-update, a Terminal window, a browser tab opened by a script), covers the kiosk, and
since nobody touched the Mac it would otherwise stay hidden until the next input. When the
page reports itself hidden for a few polls in a row, the kiosk is relaunched on top.

The menu bar app (menubar.py) can start the display early: it leaves a request file (ambient_state.SHOW_NOW) that
this loop picks up within a poll. What the watcher is doing goes to ambient_state.KIOSK for the menu bar to show.

Run by the LaunchAgent com.markcheli.ambient-kiosk. Logs to stdout.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import ambient_state as st

IDLE_MINUTES = float(os.environ.get("AMBIENT_IDLE_MINUTES", "5"))
URL = os.environ.get("AMBIENT_URL", "http://127.0.0.1:8765/")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE = Path.home() / "Library/Application Support/ambient-display/kiosk-chrome"
POLL_S = 2.0
WAKE_IDLE_S = 3.0  # idle time below this while showing = someone touched the Mac
KEY_MATCH_S = 0.75  # last input this close to a Space the page reported = it was that Space (skip slide, stay up)
DEBUG = "http://127.0.0.1:9223"  # the kiosk's local debugging port (see show())
SETTLE_S = 10.0  # give a fresh window this long to load and come to the front before checking it
HIDDEN_POLLS = 3  # page hidden this many polls in a row with no input = something covered it: relaunch on top
RESHOW_BACKOFF_S = (30, 60, 120, 300, 600)  # wait before each further relaunch if it keeps getting covered
NOT_COVERING = {"loginwindow", "ScreenSaverEngine"}  # locked screen: nothing to win back
HEARTBEAT_S = 30.0  # rewrite the status file at least this often, so the menu bar can tell the watcher is alive


def idle_seconds() -> float:
    try:
        out = subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem", "-d", "4"],
                             capture_output=True, text=True, timeout=10).stdout
    except subprocess.TimeoutExpired:
        return 0.0  # treat as "just touched": never opens or keeps the display on a reading we couldn't take
    m = re.search(r'"HIDIdleTime" = (\d+)', out)
    return int(m.group(1)) / 1e9 if m else 0.0


def server_up() -> bool:
    try:
        urllib.request.urlopen(URL + "healthz", timeout=3).read()
        return True
    except Exception:
        return False


def last_input_was_space(idle: float) -> bool:
    """The page posts every Space press/release to the server (it skips a slide). If the Mac's most recent
    input happened at the same moment as the last reported Space, that Space was all there was: keep showing.
    Any other key, the mouse, or a Space typed into another app (the page never sees it) still closes the display."""
    try:
        last = json.loads(urllib.request.urlopen(URL + "api/key", timeout=1).read())["last"]
    except Exception:
        return False
    return abs((time.time() - idle) - last) < KEY_MATCH_S


def page_visible() -> bool | None:
    """Ask the kiosk page itself, over Chrome's local debugging port, whether it can be seen. Chrome reports it
    hidden when another app or Space covers the window; no page at our URL (window closed, error page) counts as
    hidden too. None = couldn't ask (debug port not answering), so no conclusion either way."""
    try:
        import websocket  # websocket-client, in .venv

        targets = json.loads(urllib.request.urlopen(DEBUG + "/json", timeout=2).read())
        pages = [t for t in targets if t.get("type") == "page" and t.get("url", "").startswith(URL)]
        if not pages:
            return False
        ws = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], timeout=3)
        try:
            ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                                "params": {"expression": "document.visibilityState", "returnByValue": True}}))
            while True:
                r = json.loads(ws.recv())
                if r.get("id") == 1:
                    return r["result"]["result"].get("value") == "visible"
        finally:
            ws.close()
    except Exception:
        return None


def front_app() -> tuple[int, str] | None:
    """PID and name of the frontmost app, from LaunchServices (needs no Accessibility permission)."""
    try:
        asn = subprocess.run(["/usr/bin/lsappinfo", "front"], capture_output=True, text=True, timeout=5).stdout
        info = subprocess.run(["/usr/bin/lsappinfo", "info", asn.strip().rstrip(":")],
                              capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return None
    pid, name = re.search(r"\bpid = (\d+)", info), re.search(r'^"([^"]*)"', info)
    return (int(pid.group(1)), name.group(1) if name else "?") if pid else None


def kiosk_visible(pid: int) -> tuple[bool | None, str]:
    """Can the kiosk window be seen? (answer, name of the frontmost app). The page's own visibility is the main
    signal; if the debug port doesn't answer, fall back to whether the kiosk is the frontmost app. None = unknown,
    including a locked screen, where relaunching wouldn't help."""
    front = front_app()
    name = front[1] if front else "?"
    if name in NOT_COVERING:
        return None, name
    seen = page_visible()
    if seen is None and front:
        seen = front[0] == pid
    return seen, name


def clear_cache() -> None:
    """Never let the kiosk show a stale copy of the page: drop its HTTP and code caches before each launch."""
    for sub in ("Default/Cache", "Default/Code Cache", "Default/GPUCache", "Default/Service Worker"):
        shutil.rmtree(PROFILE / sub, ignore_errors=True)


def kill_strays() -> None:
    """Chrome helpers sometimes outlive the main process; anything still using the kiosk profile goes."""
    # pattern must not start with "-" (pkill would read it as an option); the profile dir name is unique enough
    subprocess.run(["/usr/bin/pkill", "-f", "ambient-display/kiosk-chrome"], capture_output=True)
    time.sleep(1)
    subprocess.run(["/usr/bin/pkill", "-9", "-f", "ambient-display/kiosk-chrome"], capture_output=True)


def show(why: str | None = None) -> subprocess.Popen:
    PROFILE.mkdir(parents=True, exist_ok=True)
    kill_strays()
    clear_cache()
    args = [CHROME, f"--user-data-dir={PROFILE}", "--kiosk", f"--app={URL}", "--no-first-run",
            "--no-default-browser-check", "--noerrdialogs", "--disable-session-crashed-bubble",
            "--disable-features=Translate,MediaRouter", "--autoplay-policy=no-user-gesture-required",
            "--hide-crash-restore-bubble", "--disk-cache-size=1",
            "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=9223"]  # local only; lets us inspect what the kiosk shows
    print(time.strftime("%F %T"), why or f"idle {idle_seconds():.0f}s", "-> showing display", flush=True)
    p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    # Hold a "prevent display sleep" assertion for as long as the kiosk window lives. macOS will not
    # start its own screen saver (and screen lock) on top of the display while this is held.
    # caffeinate -w exits by itself when the Chrome process ends.
    subprocess.Popen(["/usr/bin/caffeinate", "-d", "-w", str(p.pid)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return p


def hide(p: subprocess.Popen, why: str = "input detected") -> None:
    print(time.strftime("%F %T"), why, "-> hiding display", flush=True)
    try:
        os.killpg(p.pid, signal.SIGTERM)
        p.wait(timeout=5)
    except Exception:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            pass
    kill_strays()


_status: dict = {}


def report(**changes) -> None:
    """Record what the watcher is doing in the status file the menu bar reads. Never lets a write error stop the loop."""
    _status.update(changes, heartbeat=time.time())
    try:
        st.write_json(st.KIOSK, _status)
    except Exception:
        pass


def main() -> None:
    proc: subprocess.Popen | None = None
    shown_at = 0.0
    hidden_polls = 0   # consecutive polls the page has reported itself hidden
    reshows = 0        # relaunches because it was covered, since the last real input
    next_reshow = 0.0  # no further relaunch before this time (backoff, in case something keeps covering it)
    last_report = 0.0
    signal.signal(signal.SIGTERM, lambda *_: (proc and hide(proc, "stopping"), report(showing=False), sys.exit(0)))
    print(time.strftime("%F %T"), f"watching idle (threshold {IDLE_MINUTES} min)", flush=True)
    kill_strays()  # a kiosk left by an earlier run of this watcher is one nobody is watching
    st.take_show_request()  # a start request left from before this run is stale
    report(pid=os.getpid(), started=time.time(), idle_minutes=IDLE_MINUTES, version=st.version(), showing=False)

    def opened(why: str) -> None:
        nonlocal shown_at, hidden_polls, last_report
        shown_at, hidden_polls, last_report = time.time(), 0, time.time()
        report(showing=True, since=shown_at, why=why, last_shown=shown_at)

    def closed(why: str) -> None:
        nonlocal last_report
        last_report = time.time()
        report(showing=False, since=time.time(), why=why, last_hidden=time.time())

    while True:
        idle = idle_seconds()
        if proc is None:
            asked = st.take_show_request()
            if (asked or idle >= IDLE_MINUTES * 60) and server_up():
                why = "start requested from the menu bar" if asked else f"idle {idle:.0f}s"
                proc = show(why)
                opened("started from the menu bar" if asked else "Mac idle")
            elif asked:
                print(time.strftime("%F %T"), "start requested but the server isn't answering", flush=True)
                closed("start requested but the server isn't answering")
        else:
            st.take_show_request()               # already showing: nothing to start
            if proc.poll() is not None:          # window closed by hand or crashed
                proc = None
                closed("window closed")
            elif time.time() - shown_at > 4 and idle < WAKE_IDLE_S and not last_input_was_space(idle):
                hide(proc)
                proc, reshows, next_reshow = None, 0, 0.0
                closed("input detected")
            elif time.time() - shown_at > SETTLE_S:
                seen, front = kiosk_visible(proc.pid)
                hidden_polls = hidden_polls + 1 if seen is False else 0
                if hidden_polls >= HIDDEN_POLLS and time.time() >= next_reshow and server_up():
                    hide(proc, f"display covered by {front} without any input")
                    proc = show(f"relaunch after cover by {front}")
                    opened(f"relaunched: covered by {front}")
                    next_reshow = time.time() + RESHOW_BACKOFF_S[min(reshows, len(RESHOW_BACKOFF_S) - 1)]
                    reshows += 1
        if time.time() - last_report >= HEARTBEAT_S:
            last_report = time.time()
            report()
        time.sleep(POLL_S)


if __name__ == "__main__":
    main()

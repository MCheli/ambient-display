"""Screen-saver-style launcher for the home display.

Watches the Mac's HID idle time. After IDLE_MINUTES with no keyboard or mouse input it
opens http://127.0.0.1:8765/ in a full-screen Chrome kiosk window (separate profile, so
it never touches the everyday Chrome or the Claude extension). As soon as there is input
again it closes that window. Replaces WebViewScreenSaver, whose Homebrew cask was
disabled on 2026-10-12 for failing Gatekeeper.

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

IDLE_MINUTES = float(os.environ.get("AMBIENT_IDLE_MINUTES", "5"))
URL = os.environ.get("AMBIENT_URL", "http://127.0.0.1:8765/")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE = Path.home() / "Library/Application Support/ambient-display/kiosk-chrome"
POLL_S = 2.0
WAKE_IDLE_S = 3.0  # idle time below this while showing = someone touched the Mac
KEY_MATCH_S = 0.75  # last input this close to a Space the page reported = it was that Space (skip slide, stay up)


def idle_seconds() -> float:
    out = subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True).stdout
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


def show() -> subprocess.Popen:
    PROFILE.mkdir(parents=True, exist_ok=True)
    kill_strays()
    clear_cache()
    args = [CHROME, f"--user-data-dir={PROFILE}", "--kiosk", f"--app={URL}", "--no-first-run",
            "--no-default-browser-check", "--noerrdialogs", "--disable-session-crashed-bubble",
            "--disable-features=Translate,MediaRouter", "--autoplay-policy=no-user-gesture-required",
            "--hide-crash-restore-bubble", "--disk-cache-size=1",
            "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=9223"]  # local only; lets us inspect what the kiosk shows
    print(time.strftime("%F %T"), "idle", f"{idle_seconds():.0f}s", "-> showing display", flush=True)
    p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    # Hold a "prevent display sleep" assertion for as long as the kiosk window lives. macOS will not
    # start its own screen saver (and screen lock) on top of the display while this is held.
    # caffeinate -w exits by itself when the Chrome process ends.
    subprocess.Popen(["/usr/bin/caffeinate", "-d", "-w", str(p.pid)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return p


def hide(p: subprocess.Popen) -> None:
    print(time.strftime("%F %T"), "input detected -> hiding display", flush=True)
    try:
        os.killpg(p.pid, signal.SIGTERM)
        p.wait(timeout=5)
    except Exception:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            pass
    kill_strays()


def main() -> None:
    proc: subprocess.Popen | None = None
    shown_at = 0.0
    signal.signal(signal.SIGTERM, lambda *_: (proc and hide(proc), sys.exit(0)))
    print(time.strftime("%F %T"), f"watching idle (threshold {IDLE_MINUTES} min)", flush=True)
    while True:
        idle = idle_seconds()
        if proc is None:
            if idle >= IDLE_MINUTES * 60 and server_up():
                proc, shown_at = show(), time.time()
        else:
            if proc.poll() is not None:          # window closed by hand or crashed
                proc = None
            elif time.time() - shown_at > 4 and idle < WAKE_IDLE_S and not last_input_was_space(idle):
                hide(proc)
                proc = None
        time.sleep(POLL_S)


if __name__ == "__main__":
    main()

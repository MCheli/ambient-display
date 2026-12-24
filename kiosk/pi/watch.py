#!/usr/bin/python3
"""Runs every minute as the desktop user: note how much memory the wall screen uses, and restart its browser when it
uses too much or stops answering.

    watch.py           one check (the timer)
    watch.py --health  exit 0 if the browser answers, both pages (or their waiting page) are open and the one in front
                       still draws; changes nothing
    watch.py --report  what the log shows so far

The log is ~/.local/state/wall-kiosk/memory.csv, one line a minute, the last 60 days. "browser_mb" is the memory only
the browser's own processes hold (RssAnon in /proc/<pid>/status), so shared libraries aren't counted once per process.
"open_files" is the process with the most open files. The limits can be set in ~/.config/wall-kiosk.env
(WALL_BROWSER_MAX_MB, WALL_FREE_MIN_MB, WALL_FILES_MAX).
"""
import base64
import csv
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

UNIT = "wall-browser.service"
STATE = Path.home() / ".local/state/wall-kiosk"
LOG, MEMO = STATE / "memory.csv", STATE / "watch.json"
FIELDS = ["time", "pi_up_min", "browser_up_min", "free_mb", "browser_mb", "biggest_process_mb", "processes", "swap_mb", "temp_c",
          "open_files"]
BROWSER_MAX_MB = int(os.environ.get("WALL_BROWSER_MAX_MB", "2500"))
FREE_MIN_MB = int(os.environ.get("WALL_FREE_MIN_MB", "1000"))
FILES_MAX = int(os.environ.get("WALL_FILES_MAX", "20000"))   # the unit allows 65536
STRIKES = 3               # this many bad checks in a row before a restart
COOLDOWN_S = 30 * 60      # never restart more often than this
START_GRACE_S = 120       # a browser this young is still loading its pages
KEEP_LINES = 60 * 24 * 60
PAGES = ("https://wall.ops.markcheli.com/", "http://192.168.1.121:8123/")


def show(prop: str) -> str:
    return subprocess.run(["systemctl", "--user", "show", UNIT, "-p", prop, "--value"],
                          capture_output=True, text=True, timeout=20).stdout.strip()


def fields(path: str) -> dict[str, int]:
    """/proc files made of "Name:  123 kB" lines, as MB."""
    out = {}
    for line in Path(path).read_text().splitlines():
        name, _, rest = line.partition(":")
        if rest.strip().endswith("kB"):
            out[name] = int(rest.split()[0]) // 1024
    return out


def browser_pids() -> list[int]:
    """The browser and everything it started. By parent and not by cgroup: Chromium moves its main process into a
    scope of its own."""
    children: dict[int, list[int]] = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            children.setdefault(int(stat.read_text().rpartition(")")[2].split()[1]), []).append(int(stat.parent.name))
        except OSError:
            pass   # the process ended meanwhile
    main = int(show("MainPID") or 0)
    found = [main] if main else []
    for pid in found:
        found += children.get(pid, [])
    return found


def sample() -> dict:
    up = float(Path("/proc/uptime").read_text().split()[0])
    sizes, files = [], [0]
    for pid in browser_pids():
        try:
            sizes.append(fields(f"/proc/{pid}/status").get("RssAnon", 0))
            files.append(len(os.listdir(f"/proc/{pid}/fd")))
        except OSError:
            pass   # the process ended meanwhile
    mem = fields("/proc/meminfo")
    started = int(show("ActiveEnterTimestampMonotonic") or 0) / 1e6
    try:
        temp = round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000)
    except OSError:
        temp = ""
    return {"time": time.strftime("%Y-%m-%d %H:%M"), "pi_up_min": int(up // 60),
            "browser_up_min": int((up - started) // 60) if sizes and started else 0,
            "free_mb": mem["MemAvailable"], "browser_mb": sum(sizes), "biggest_process_mb": max(sizes, default=0),
            "processes": len(sizes), "swap_mb": mem["SwapTotal"] - mem["SwapFree"], "temp_c": temp,
            "open_files": max(files)}


def healthy() -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:9222/json/list", timeout=10) as r:
            pages = [t for t in json.load(r) if t.get("type") == "page"]
    except (OSError, ValueError):
        return False
    urls = [t["url"] for t in pages]
    waiting = sum("/offline.html?" in u for u in urls)
    if len({p for p in PAGES for u in urls if u.startswith(p)}) + waiting < len(PAGES):
        return False
    # One page is in front. If the monitor is off nothing draws, and that is fine.
    return not screen_on() or any(ask(t["webSocketDebuggerUrl"], DRAWS) is True for t in pages)


def screen_on() -> bool:
    for out in Path("/sys/class/drm").glob("card*-*/status"):
        try:
            if out.read_text().strip() == "connected" and (out.parent / "dpms").read_text().strip() == "On":
                return True
        except OSError:
            pass
    return False


# True once a new picture is drawn, false if the page is behind or nothing comes for 5 seconds. A page can stop drawing
# while its code runs on and answers, which looks like a frozen Pi.
DRAWS = """document.visibilityState === "visible" && new Promise(done => {
  requestAnimationFrame(() => requestAnimationFrame(() => done(true)));
  setTimeout(() => done(false), 5000);
})"""


def ask(address: str, code: str):
    """The value of a piece of JavaScript in a page, over the browser's local debugging port; None if there's no answer."""
    host, _, path = address.removeprefix("ws://").partition("/")
    name, _, port = host.partition(":")
    message = json.dumps({"id": 1, "method": "Runtime.evaluate",
                          "params": {"expression": code, "awaitPromise": True, "returnByValue": True}}).encode()
    try:
        with socket.create_connection((name, int(port)), timeout=10) as s, s.makefile("rb") as answer:
            key = base64.b64encode(os.urandom(16)).decode()
            s.sendall(f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
            if b" 101 " not in answer.readline():
                return None
            while answer.readline().strip():
                pass
            # One text frame, masked with zeros (a client has to mask), longer than 125 bytes and shorter than 64 KB.
            s.sendall(b"\x81\xfe" + len(message).to_bytes(2, "big") + bytes(4) + message)
            size = answer.read(2)[1]
            if size > 125:
                size = int.from_bytes(answer.read(2 if size == 126 else 8), "big")
            return json.loads(answer.read(size))["result"]["result"].get("value")
    except (OSError, ValueError, KeyError, IndexError):
        return None


def write_log(row: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    new = not LOG.exists()
    if not new:   # a log from before a column was added gets the new header line
        head, _, rest = LOG.read_text().partition("\n")
        if head.strip() != ",".join(FIELDS):
            LOG.write_text(",".join(FIELDS) + "\n" + rest)
    with LOG.open("a", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    if row["pi_up_min"] % 1440 == 5:   # about once a day
        lines = LOG.read_text().splitlines()
        if len(lines) > KEEP_LINES + 1:
            LOG.write_text("\n".join([lines[0], *lines[-KEEP_LINES:]]) + "\n")


def check() -> None:
    row = sample()
    write_log(row)
    try:
        memo = json.loads(MEMO.read_text())
    except (OSError, ValueError):
        memo = {}
    why = None
    if show("ActiveState") == "active" and row["browser_up_min"] * 60 >= START_GRACE_S:
        if row["browser_mb"] > BROWSER_MAX_MB:
            why = f"the browser holds {row['browser_mb']} MB (limit {BROWSER_MAX_MB})"
        elif row["free_mb"] < FREE_MIN_MB:
            why = f"only {row['free_mb']} MB is free (limit {FREE_MIN_MB})"
        elif row["open_files"] > FILES_MAX:
            why = f"a browser process has {row['open_files']} open files (limit {FILES_MAX})"
        elif not healthy():
            why = "the browser doesn't answer, lost a page or stopped drawing"
    # Uptime and not the clock: the Pi has no clock battery, so the time jumps after a start.
    up = float(Path("/proc/uptime").read_text().split()[0])
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    strikes = memo.get("strikes", 0) + 1 if why else 0
    last = memo.get("restarted_at") if memo.get("boot") == boot else None
    if why and strikes >= STRIKES and (last is None or up - last > COOLDOWN_S):
        print(f"restarting the browser: {why}", flush=True)
        with (STATE / "restarts.log").open("a") as f:
            f.write(f"{row['time']} {why}\n")
        subprocess.run(["systemctl", "--user", "restart", UNIT], timeout=120)
        strikes, last = 0, up
    elif why:
        print(f"check {strikes}: {why}", flush=True)
    MEMO.write_text(json.dumps({"strikes": strikes, "restarted_at": last, "boot": boot}))


def report() -> None:
    rows = list(csv.DictReader(LOG.open()))
    print(f"{len(rows)} checks, {rows[0]['time']} to {rows[-1]['time']}")
    for name in ("browser_mb", "biggest_process_mb", "free_mb", "swap_mb", "temp_c", "open_files"):
        v = [float(r[name]) for r in rows if r[name]] or [0]
        print(f"{name:20} first {v[0]:6.0f}   last {v[-1]:6.0f}   low {min(v):6.0f}   high {max(v):6.0f}")
    log = STATE / "restarts.log"
    print("early restarts:", *(log.read_text().splitlines() if log.exists() else ["none"]), sep="\n  ")


if __name__ == "__main__":
    if "--health" in sys.argv:
        sys.exit(0 if healthy() else 1)
    report() if "--report" in sys.argv else check()

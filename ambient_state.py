"""Small shared state for the home display's three processes: the data server, the idle watcher and the menu bar app.

Everything lives as plain files in ~/Library/Application Support/ambient-display/ (AMBIENT_STATE_DIR overrides it,
for tests), so each process works without the others and nothing new listens on a port:

    state.json   {"privacy": bool}   privacy mode when no house-wide switch is set (tests, a copy without Home
                                     Assistant); off when the file is missing or unreadable, see PRIVACY_DEFAULT
    kiosk.json   what the idle watcher is doing (showing or not, since when, last reason), plus a heartbeat
    show-now     a start request from the menu bar; the idle watcher consumes it and opens the display early

The version is the VERSION file plus the git commit the checkout is on, read once when a process starts.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SHOW_NOW_MAX_AGE_S = 30  # a start request older than this is stale (e.g. made while the watcher was down): ignored
KIOSK_STALE_S = 90       # the watcher writes kiosk.json at least every 30 s; older than this = watcher not running
PRIVACY_DEFAULT = False  # privacy mode while state.json is missing, unreadable or silent
HOUSE_STALE_S = 300      # Home Assistant silent this long: the private slides are hidden until it answers again


def use_dir(path) -> None:
    """Point every state file at `path`. Tests call this after importing: AMBIENT_STATE_DIR only counts if it's set
    before the first import of this module, and another test module may have imported it already (then the tests
    wrote the real state.json, and the last one left privacy mode on, until 1.5.4)."""
    global STATE_DIR, STATE, KIOSK, SHOW_NOW
    STATE_DIR = Path(path)
    STATE = STATE_DIR / "state.json"
    KIOSK = STATE_DIR / "kiosk.json"
    SHOW_NOW = STATE_DIR / "show-now"


use_dir(os.environ.get("AMBIENT_STATE_DIR") or Path.home() / "Library/Application Support/ambient-display")


def read_json(path: Path) -> dict:
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def write_json(path: Path, obj: dict) -> None:
    """Atomic write (temp file + rename), so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, indent=1))
    os.replace(tmp, path)


# --------------------------------------------------------------- privacy ----
# Privacy mode is one switch for the whole house, a toggle in Home Assistant (slides.json "privacyEntity"), which the
# server reads every few seconds and reports here. The transcriber follows the same toggle.
_house: dict = {"entity": "", "on": None, "at": 0.0}   # on: the last answer (None = none yet), at: time.monotonic()


def follow_house(entity: str | None) -> None:
    """Take privacy mode from this Home Assistant toggle from now on; empty = from state.json."""
    _house.update(entity=entity or "", on=None, at=0.0)


def house_entity() -> str:
    return _house["entity"]


def house_answer(on: bool) -> None:
    _house.update(on=bool(on), at=time.monotonic())


def house_known() -> bool:
    """False when there is no answer yet, or none for HOUSE_STALE_S."""
    return _house["on"] is not None and time.monotonic() - _house["at"] <= HOUSE_STALE_S


def privacy_on() -> bool:
    """With a house toggle: its last answer, through short gaps; without a usable answer, private."""
    if _house["entity"]:
        return _house["on"] if house_known() else True
    return bool(read_json(STATE).get("privacy", PRIVACY_DEFAULT))


def set_privacy(on: bool) -> None:
    write_json(STATE, {**read_json(STATE), "privacy": bool(on), "privacy_changed": time.time()})


def is_private(slide: dict) -> bool:
    """Slides marked "private": true in config/slides.json are left out of the slideshow while privacy mode is on."""
    return bool(slide.get("private"))


# ------------------------------------------------------------- start now ----
def request_show() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    SHOW_NOW.write_text(str(time.time()))


def take_show_request(now: float | None = None) -> bool:
    """True if the menu bar asked for the display to start (and the request is fresh). Consumes the request."""
    try:
        made = SHOW_NOW.stat().st_mtime
    except FileNotFoundError:
        return False
    try:
        SHOW_NOW.unlink()
    except FileNotFoundError:
        return False  # another reader got it first
    return ((now if now is not None else time.time()) - made) <= SHOW_NOW_MAX_AGE_S


# --------------------------------------------------------------- version ----
def version() -> str:
    try:
        return (ROOT / "VERSION").read_text().strip() or "?"
    except Exception:
        return "?"


def commit() -> str:
    """Short git commit of the checkout, or "unknown". /usr/bin/git because launchd gives these processes no PATH.
    AMBIENT_COMMIT (set in the wall server's image, which has no git) wins."""
    if os.environ.get("AMBIENT_COMMIT"):
        return os.environ["AMBIENT_COMMIT"][:7]
    try:
        out = subprocess.run(["/usr/bin/git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"

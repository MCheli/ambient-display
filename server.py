"""Local data server for the home display slideshow.

Serves web/ on http://127.0.0.1:8765/ plus:
  GET /api/config          the slideshow definition (config/slides.json)
  GET /api/slide/<id>      data for one slide, from the source the slide names (?fixture=1: fake sample data, FIXTURES)
  GET /healthz
  GET /api/status          version, uptime, privacy mode, the slide on screen, the idle watcher's state (menu bar)
  POST /api/key            the page saw Space (skip slide); GET returns when, for idle_kiosk.py
  POST /api/showing        the page reports the slide it just put on screen

  POST /api/privacy        {"on": bool} from the Mac's menu bar: flips the house-wide toggle in Home Assistant

Privacy mode (ambient_state.privacy_on(), one toggle in Home Assistant for the whole house) leaves slides marked "private": true out of
/api/config, refuses their data and stops warming them, so nothing from them reaches the screen while it's on.
/api/config also carries "_privacy" for slides that stay on but show less in privacy mode (the knowledge slide).
A slide whose source needs a secret that isn't in the vault (REQUIRES) is left out of /api/config quietly.

Data sources live in SOURCES below. Each is a function (options) -> dict that may be
slow; results are cached per (source, options) for the source's TTL, and a background
thread keeps every enabled slide warm so switching slides is instant. To add a source:
write a function, register it in SOURCES with a TTL, and point a slide at it.

Secrets come from the 1Password vault "Agents" through `op read`, using the read-only
service account token in the login Keychain (OP_SERVICE_ACCOUNT_TOKEN). They are kept in
memory only and never logged. Every source fails soft: an error goes back to the page,
which shows it on that slide only.

Settings from the environment (all optional; unset = the Mac mini's behaviour, unchanged). The wall server
(MCheli/homelab-k8s apps/ambient-wall, README "Wall server") sets them:
  AMBIENT_HOST            address to listen on (default 127.0.0.1)
  AMBIENT_PORT            port (default 8765)
  AMBIENT_CONFIG          slideshow file, relative to this folder or absolute (default config/slides.json)
  AMBIENT_ALLOWED_HOSTS   comma list of extra names the page may be opened by (Host header), e.g.
                          "wall.ops.markcheli.com"; their http:// and https:// origins may POST too. An entry
                          written as an origin ("https://wall.ops.markcheli.com") adds just that origin and its host
  AMBIENT_SECRET_<NAME>   a secret's value (NAME = a SECRETS key upper-cased: HA, ICS_PERSONAL, ...), used before
                          `op`. Without it and without `op` (Linux) the secret is just missing: no `security`, no `op`
  AMBIENT_PROMETHEUS_URL  the "server" slide queries this Prometheus itself (the queries in probe-metrics.sh)
                          instead of reading the files that probe leaves in AMBIENT_METRICS_DIR
  AMBIENT_KNOWLEDGE_PROXY the knowledge app's address as this server reaches it. When set, the page gets the
                          knowledge slide from this server (/ambient and the few paths that page needs, see
                          knowledge_proxy) and the key stays here; unset, the browser opens the app itself with it
  AMBIENT_PRIVACY_ENTITY  the Home Assistant toggle privacy mode follows, instead of "privacyEntity" in the slideshow
                          file; set but empty = follow none, privacy mode is state.json's (previews, tests)
"""
from __future__ import annotations

import datetime as dt
import http.server
import json
import logging
import math
import os
import re
import socketserver
import statistics
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

import ambient_state as st

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
DATA = ROOT / "data"


def settings(env=None) -> dict:
    """The environment settings (see the top of this file), defaults = the Mac mini's."""
    env = os.environ if env is None else env
    hosts, origins = set(), set()
    for item in (env.get("AMBIENT_ALLOWED_HOSTS") or "").split(","):
        item = item.strip().rstrip("/")
        if not item:
            continue
        if "://" in item:
            origins.add(item)
            hosts.add(urllib.parse.urlparse(item).netloc)
        else:
            hosts.add(item)
            origins.update({f"http://{item}", f"https://{item}"})
    cfg = Path(env.get("AMBIENT_CONFIG") or "config/slides.json")
    return {"host": env.get("AMBIENT_HOST") or "127.0.0.1", "port": int(env.get("AMBIENT_PORT") or "8765"),
            "config": cfg if cfg.is_absolute() else ROOT / cfg,
            "hosts": hosts, "origins": origins,
            "prometheus": (env.get("AMBIENT_PROMETHEUS_URL") or "").rstrip("/"),
            "knowledge_proxy": (env.get("AMBIENT_KNOWLEDGE_PROXY") or "").rstrip("/")}


_SETTINGS = settings()
CONFIG = _SETTINGS["config"]
HOST, PORT = _SETTINGS["host"], _SETTINGS["port"]
EXTRA_HOSTS, EXTRA_ORIGINS = _SETTINGS["hosts"], _SETTINGS["origins"]   # besides 127.0.0.1/localhost:PORT
PROMETHEUS_URL = _SETTINGS["prometheus"]
KNOWLEDGE_PROXY = _SETTINGS["knowledge_proxy"]
TZ = ZoneInfo("America/New_York")
OP = "/opt/homebrew/bin/op"

HA_URL = "https://home.markcheli.com"
TASKS_URL = "https://tasks.markcheli.com"
TALLIED_URL = "https://money.markcheli.com/api/v1"
KNOWLEDGE_URL = "https://knowledge.markcheli.com/ambient"   # the knowledge app's kiosk page, framed by the knowledge slide
KUMA_URL = "https://status.markcheli.com/api/status-page/heartbeat/homelab"
HOLIDAYS_ICS = "https://calendar.google.com/calendar/ical/en.usa%23holiday%40group.v.calendar.google.com/public/basic.ics"
SECRETS = {
    "ha": "op://Agents/HA agent token/credential",
    "tasks": "op://Agents/Tasks API key/credential",
    "tallied": "op://Agents/Tallied API key/credential",   # read-only key "ambient-display"
    "knowledge": "op://Agents/Ambient Knowledge Key/credential",   # the knowledge app's screensaver key (kn_…)
    # Item "Google Calendar iCal (personal)", referenced by ID because op:// paths can't contain "(".
    "ics_personal": "op://Agents/g2hiv5u6aarvysgjtawefw254m/credential",
}
# source -> the secret it can't work without. A slide whose secret isn't in the vault (yet) is left out of the
# slideshow quietly (screen_config) instead of putting an error on the screen, and logged once.
REQUIRES = {"knowledge": "knowledge"}
SECRET_RETRY_S = 300   # a secret `op` couldn't read stays "missing" this long before it's asked for again
INDOOR_TEMPS = [  # averaged for "Inside" on the status slide
    "sensor.bedroom_motion_sensor_temperature",
    "sensor.top_of_stairs_sensor_temperature",
    "sensor.hue_motion_sensor_5_temperature",
    "sensor.master_bathroom_motion_temperature",
]
LOCKS = {"lock.front": "Front", "lock.back": "Back", "lock.basement": "Basement"}

log = logging.getLogger("ambient")
_secrets: dict[str, str | None] = {}
_secret_missing: dict[str, float] = {}   # name -> time.time() of the last failed read (see SECRET_RETRY_S)
_missing_logged: set[str] = set()         # secrets whose absence has been logged once already
_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.Lock()
_last_key = 0.0   # time.time() of the last Space press/release the kiosk page reported
_showing: dict = {}  # the slide the page last reported on screen: {"id", "title", "at"}
VERSION, COMMIT = st.version(), st.commit()


# ---------------------------------------------------------------- helpers ----
def _op_token() -> str | None:
    tok = os.environ.get("OP_SERVICE_ACCOUNT_TOKEN")
    if tok:
        return tok
    if sys.platform != "darwin":   # the login Keychain is a Mac thing; elsewhere there is no `security` to ask
        return None
    r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "OP_SERVICE_ACCOUNT_TOKEN", "-w"],
                       capture_output=True, text=True)
    return r.stdout.strip() or None


def _have_op() -> bool:
    return os.path.exists(OP)


def secret(name: str) -> str | None:
    """Read a secret once per process. A failed read (item not in the vault, op down) is remembered for
    SECRET_RETRY_S so callers that run often (/api/config every 5 s) don't spawn `op` every time."""
    if _secrets.get(name):
        return _secrets[name]
    env_val = (os.environ.get(f"AMBIENT_SECRET_{name.upper()}") or "").strip()
    if env_val:   # the wall server's pod: from a Kubernetes Secret (External Secrets, 1Password Agents)
        return env_val
    if time.time() - _secret_missing.get(name, 0) < SECRET_RETRY_S:
        return None
    if not _have_op():   # no 1Password CLI here (Linux): the secret is missing, quietly
        _secret_missing[name] = time.time()
        return None
    tok = _op_token()
    if not tok:
        return None
    env = {"PATH": "/usr/bin:/bin", "HOME": os.environ.get("HOME", ""), "OP_SERVICE_ACCOUNT_TOKEN": tok}
    try:
        r = subprocess.run([OP, "read", SECRETS[name]], capture_output=True, text=True, env=env, timeout=30)
        val = r.stdout.strip() if r.returncode == 0 else None
    except Exception:
        val = None
    _secrets[name] = val
    if val is None:
        _secret_missing[name] = time.time()
    return val


def available(slide: dict) -> bool:
    """False for a slide whose source needs a secret (REQUIRES) that isn't readable: the slide is skipped quietly."""
    need = REQUIRES.get(slide.get("source") or "")
    if not need or secret(need):
        return True
    if need not in _missing_logged:
        _missing_logged.add(need)
        log.info("slide %s skipped: the 1Password item for secret %r is not available", slide.get("id"), need)
    return False


def get(url: str, headers: dict | None = None, timeout: float = 15.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "ambient-display/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def ha_get(path: str, timeout: float = 30) -> object:
    tok = secret("ha")
    if not tok:
        raise RuntimeError("no Home Assistant token")
    return json.loads(get(f"{HA_URL}{path}", {"Authorization": f"Bearer {tok}"}, timeout=timeout))


PRIVACY_EVERY = 3   # seconds between reads of the house-wide privacy toggle


def privacy_entity(env=None) -> str:
    env = os.environ if env is None else env
    if "AMBIENT_PRIVACY_ENTITY" in env:
        return env["AMBIENT_PRIVACY_ENTITY"].strip()
    return load_config().get("privacyEntity") or ""


def privacy_once() -> None:
    """Read the toggle once. Anything but a plain on or off (Home Assistant starting, no such toggle) is no answer."""
    state = ha_get(f"/api/states/{st.house_entity()}", timeout=5).get("state")
    if state in ("on", "off"):
        st.house_answer(state == "on")


def privacy_set(on: bool) -> None:
    """Flip the toggle for the whole house, then read it back."""
    tok = secret("ha")
    if not tok:
        raise RuntimeError("no Home Assistant token")
    req = urllib.request.Request(f"{HA_URL}/api/services/input_boolean/turn_{'on' if on else 'off'}",
                                 data=json.dumps({"entity_id": st.house_entity()}).encode(), method="POST",
                                 headers={"User-Agent": "ambient-display/1.0", "Authorization": f"Bearer {tok}",
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        r.read()
    privacy_once()


def privacy_follower() -> None:
    known = None
    while True:
        try:
            privacy_once()
        except Exception as e:
            log.debug("privacy toggle not read: %s", type(e).__name__)
        if st.house_known() != known:
            known = st.house_known()
            log.info("privacy toggle %s: %s", st.house_entity(),
                     "answering" if known else "no answer, private slides hidden until there is one")
        time.sleep(PRIVACY_EVERY)


def now() -> dt.datetime:
    return dt.datetime.now(TZ)


def today() -> dt.date:
    return now().date()


def load_config(path: Path | None = None) -> dict:
    """The slideshow file. One that names a "base" file and a "keep" list of slide ids (config/wall.json) is that
    base file with only those slides, in the base's order; its other keys replace the base's."""
    path = path or CONFIG
    cfg = json.loads(path.read_text())
    if "base" not in cfg:
        return cfg
    base = load_config(path.parent / cfg["base"])
    keep = set(cfg.get("keep") or [])
    extra = {k: v for k, v in cfg.items() if k not in ("base", "keep")}
    return {**base, **extra, "slides": [s for s in base.get("slides", []) if s.get("id") in keep]}


STARTED = str(int(time.time()))


def build_id() -> str:
    """Changes whenever the server restarts or any file under web/ changes; the page reloads itself on change."""
    newest = max((p.stat().st_mtime for p in WEB.rglob("*") if p.is_file()), default=0)
    return f"{STARTED}-{int(newest)}"


def screen_config(cfg: dict | None = None) -> dict:
    """The slideshow as the screen may show it right now: private slides are left out while privacy mode is on,
    and slides whose secret isn't in the vault (available()) are left out always. `_privacy` tells the page the
    mode, for slides that stay on in privacy mode but show less (knowledge)."""
    cfg = cfg if cfg is not None else load_config()
    privacy = st.privacy_on()
    slides = [s for s in cfg.get("slides", []) if available(s) and not (privacy and st.is_private(s))]
    return {**cfg, "_privacy": privacy, "slides": slides}


def status() -> dict:
    """Everything the menu bar shows. Reads only local state: never waits on a data source."""
    cfg = load_config()
    slides = cfg.get("slides", [])
    on = [s for s in slides if s.get("enabled", True)]
    kiosk = st.read_json(st.KIOSK)
    if kiosk:
        kiosk["alive"] = time.time() - kiosk.get("heartbeat", 0) < st.KIOSK_STALE_S
    return {
        "version": VERSION, "commit": COMMIT, "started": int(STARTED), "uptime": int(time.time() - int(STARTED)),
        "privacy": st.privacy_on(), "privacy_known": not st.house_entity() or st.house_known(),
        "slides": {"enabled": len(on), "private": [s.get("title") or s["id"] for s in on if st.is_private(s)]},
        "showing": _showing, "kiosk": kiosk,
    }


# ---------------------------------------------------------------- sources ----
def ics_events(text: str, start: dt.date, end: dt.date, kind: str | None = None) -> list[dict]:
    import icalendar
    import recurring_ical_events
    cal = icalendar.Calendar.from_ical(text)
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        s = ev.get("DTSTART").dt
        title = str(ev.get("SUMMARY", "")).strip()
        if not title:
            continue
        if isinstance(s, dt.datetime):
            s = s.astimezone(TZ) if s.tzinfo else s.replace(tzinfo=TZ)
            out.append({"start": s.isoformat(), "title": title, "allDay": False, "kind": kind})
        else:
            out.append({"start": s.isoformat(), "title": title, "allDay": True, "kind": kind})
    return out


def src_calendar(opts: dict) -> dict:
    t0 = today()
    start, end = t0 - dt.timedelta(days=1), t0 + dt.timedelta(days=int(opts.get("days", 400)))
    events: list[dict] = []
    notes: dict = {}

    try:  # holidays: keep the well-known ones
        hol = ics_events(get(HOLIDAYS_ICS).decode("utf-8", "replace"), start, end, "holiday")
        noisy = re.compile(r"(first day of|daylight saving|tax day|flag day|groundhog|earth day|arbor|"
                           r"election day|patriot|pearl harbor|tax|national|women's|black history)", re.I)
        events += [e for e in hol if not noisy.search(e["title"])]
    except Exception as e:
        notes["holidays"] = type(e).__name__

    url = secret("ics_personal")
    if url:
        try:
            events += ics_events(get(url).decode("utf-8", "replace"), start, end)
        except Exception as e:
            notes["personal"] = type(e).__name__
    else:
        try:
            snap = json.loads((DATA / "events-snapshot.json").read_text())
            events += [e for e in snap.get("events", []) if dt.date.fromisoformat(e["start"][:10]) >= start]
            notes["personal"] = "snapshot " + snap.get("exported", "?")
        except Exception as e:
            notes["personal"] = type(e).__name__

    try:  # yearly birthdays and anniversaries
        for it in json.loads((DATA / "annual.json").read_text())["items"]:
            m, d = map(int, it["md"].split("-"))
            for y in (t0.year, t0.year + 1):
                try:
                    day = dt.date(y, m, d)
                except ValueError:  # Feb 29
                    day = dt.date(y, 2, 28)
                if start <= day <= end:
                    title = it["title"]
                    if it.get("year") and it["kind"] == "anniversary" and y - it["year"] > 0:
                        title += f" · {y - it['year']} yr"
                    events.append({"start": day.isoformat(), "title": title, "allDay": True, "kind": it["kind"]})
    except Exception as e:
        notes["annual"] = type(e).__name__

    # "Dad's Birthday" -> birthday "Dad" so it merges with annual.json; drop Google's self "Happy birthday!"
    bday = re.compile(r"^\s*(.+?)['’]?s?\s+(birthday|brithday|bday|b-day)\s*!?\s*$", re.I)
    cleaned = []
    for e in events:
        if not e.get("kind"):
            if re.fullmatch(r"\s*happy birthday!?\s*", e["title"], re.I):
                continue
            m = bday.match(e["title"])
            if m:
                name = re.sub(r"['’]s$", "", m.group(1).strip()).rstrip(" -–—:").strip()
                e = {**e, "title": name, "kind": "birthday"}
        cleaned.append(e)

    seen, uniq = set(), []
    for e in sorted(cleaned, key=lambda x: x["start"]):
        key = (e["start"][:10], e["title"].lower())
        if key not in seen:
            seen.add(key)
            uniq.append(e)
    return {"events": uniq, "notes": notes}


# The Tasks app has a second, "agent" to-do list beside Mark's own. One query asks for both lists; each task
# carries "owner" ("human" | "agent"), "status" (the app's open | completed | canceled) and, for agent items,
# "agent_status" (open | in_progress | blocked | done), which is the marker shown. An older API ignores the
# parameter and sends only Mark's tasks without those fields, which lands them all in "mine".
TASKS_QUERY = {"owner": "all"}
TASK_OWNERS = {"human": "mine", "agent": "agents"}   # API owner -> quadrant key; a missing owner means Mark's


def split_tasks(open_tasks: list[dict], now: dt.datetime | None = None) -> dict:
    """The open tasks of one category as {"mine": [...], "agents": [...]}, each item {title, daysOpen, pushed, status?}.
    Anything already done is left out; the lists are in the app's own order."""
    nowu = now or dt.datetime.now(dt.timezone.utc)
    out: dict = {"mine": [], "agents": []}
    for t in sorted(open_tasks or [], key=lambda x: x.get("position", 0)):
        state = t.get("agent_status") or t.get("status")   # the agent work state; the app status as fallback
        if (state or "open") in ("done", "completed", "canceled") or t.get("status") in ("completed", "canceled") \
                or t.get("completed_at"):
            continue
        days = 0
        try:
            days = max(0, (nowu - dt.datetime.fromisoformat(t["created_at"].replace("Z", "+00:00"))).days)
        except Exception:
            pass
        item = {"title": t.get("title") or "(untitled)", "daysOpen": days, "pushed": int(t.get("push_forward_count") or 0)}
        if state:
            item["status"] = str(state)
        out[TASK_OWNERS.get(t.get("owner") or "human", "mine")].append(item)
    return out


def src_tasks(opts: dict) -> dict:
    """Open tasks per category, split by owner: {personal: {mine, agents, done, since}, professional: {...}}."""
    key = secret("tasks")
    if not key:
        raise RuntimeError("no tasks API key")
    out: dict = {}
    for cat in ("personal", "professional"):
        q = urllib.parse.urlencode({"category": cat, **TASKS_QUERY})
        d = json.loads(get(f"{TASKS_URL}/api/cycles/current?{q}", {"X-API-Key": key, "Accept": "application/json"}))
        tasks = d.get("tasks", {}) or {}
        out[cat] = {**split_tasks(tasks.get("open", []) or []),
                    "done": len(tasks.get("completed", []) or []), "since": (d.get("cycle") or {}).get("started_at")}
    return out


def fixture_tasks(opts: dict) -> dict:
    """Clearly fake To do data for previews (`?fixture=1`), so the slide's look can be checked without putting any
    real task on a screenshot. Covers every state at once: a short list, agent statuses, an overflowing list, empty."""
    ago = lambda days: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat()
    task = lambda title, days, owner=None, status=None, pushed=0: {
        "title": title, "created_at": ago(days), "push_forward_count": pushed,
        **({"owner": owner} if owner else {}), **({"status": status} if status else {})}
    personal = [task("Sample: book the car's inspection", 3), task("Sample: return library books", 1, pushed=1),
                task("Sample: fix the porch light", 16, pushed=2), task("Sample: plan the trip", 0),
                task("Sample: rotate the backup drive", 5, "agent", "in_progress"),
                task("Sample: draft the holiday card list", 2, "agent", "open"),
                task("Sample: renew the domain (needs a card)", 9, "agent", "blocked"),
                task("Sample: already finished", 4, "agent", "done")]
    professional = [task(f"Sample: {w}", i * 2, pushed=1 if i in (2, 6) else 0) for i, w in enumerate(
        ["review the quarterly plan", "write the design note", "prepare the demo", "reply to the vendor",
         "tidy the backlog", "schedule the retro", "update the roadmap", "read the spec", "file the expense report",
         "book the conference travel", "mentor session prep"])]
    return {"personal": {**split_tasks(personal), "done": 2, "since": ago(6)},
            "professional": {**split_tasks(professional), "done": 5, "since": ago(6)},
            "fixture": True}


def src_status(opts: dict) -> dict:
    """Home Assistant snapshot plus homelab health (the old rotating tiles)."""
    out: dict = {"home": {}, "homelab": {}}
    states = {s["entity_id"]: s for s in ha_get("/api/states")}

    def num(eid):
        try:
            return float(states[eid]["state"])
        except Exception:
            return None

    temps = [v for v in (num(e) for e in INDOOR_TEMPS) if v is not None]
    person = states.get("person.mark_cheli", {}).get("state")
    lock_states = {name: states.get(eid, {}).get("state") for eid, name in LOCKS.items()}
    unlocked = [n for n, s in lock_states.items() if s == "unlocked"]
    doors = "All locked" if all(s == "locked" for s in lock_states.values()) else (
        ", ".join(unlocked) + " unlocked" if unlocked else "Unknown")
    watts, nas = num("sensor.total_mains_watts"), num("sensor.marksnas_volume_2_volume_used")
    out["home"] = {
        "inside": f"{round(statistics.mean(temps))}°" if temps else None,
        "people": {"home": "Mark home", "not_home": "Mark away"}.get(person, f"Mark · {person}" if person else None),
        "power": (f"{watts / 1000:.1f} kW" if watts >= 1000 else f"{round(watts)} W") if watts is not None else None,
        "doors": doors, "doorsOk": doors == "All locked",
        "nas": f"{round(nas)}% used" if nas is not None else None, "nasPct": nas,
    }

    lab: dict = {}
    try:
        hb = json.loads(get(KUMA_URL)).get("heartbeatList", {})
        up = sum(1 for v in hb.values() if v and v[-1].get("status") == 1)
        lab.update(monitors=f"{up}/{len(hb)}", monitorsOk=up == len(hb) and len(hb) > 0)
    except Exception as e:
        lab["kumaError"] = type(e).__name__
    # Containers, last backup and /storage come from probe-homelab.sh (LaunchAgent com.markcheli.ambient-probe,
    # every 15 min). The server can't ssh itself: macOS Local Network privacy blocks LAN traffic from processes
    # this launchd-run Python spawns.
    try:
        probe = Path.home() / "Library/Caches/ambient-display/homelab.txt"
        kv = dict(line.split("=", 1) for line in probe.read_text().splitlines() if "=" in line)
        if kv.get("ERR"):
            lab["sshError"] = kv["ERR"]
        if kv.get("AT") and time.time() - float(kv["AT"]) > 7200:
            lab["probeStale"] = True
        data = {}
        if kv.get("C"):
            run, tot = (kv["C"].split("/") + ["0"])[:2]
            data.update(containers=kv["C"], containersOk=run == tot)
        m = re.match(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]", kv.get("B", ""))
        if m:
            ok = "successfully" in kv["B"]
            when = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).astimezone(TZ)
            age = (today() - when.date()).days
            hhmm = when.strftime("%-I:%M %p")
            label = hhmm if age == 0 else (f"yest {hhmm}" if age == 1 else f"{age}d ago")
            data.update(backup=label if ok else "FAILED " + label,
                        backupOk=ok and (now() - when) < dt.timedelta(hours=26))
        if kv.get("D", "").isdigit():
            data["storage"] = kv["D"] + "%"
        lab.update(data)
    except FileNotFoundError:
        lab["sshError"] = "probe has not run yet"
    except Exception as e:
        lab["sshError"] = type(e).__name__
    out["homelab"] = lab
    return out


def src_ha_history(opts: dict) -> dict:
    """Numeric history for a list of entities (optionally an attribute), bucketed, plus night spans."""
    hours = float(opts.get("hours", 24))
    bucket_s = int(opts.get("bucketMinutes", 10)) * 60
    series_cfg = opts.get("series", [])
    end = now()
    start = end - dt.timedelta(hours=hours)
    ids = [s["entity"] for s in series_cfg]
    if opts.get("nightShading"):
        ids.append("sun.sun")
    q = urllib.parse.urlencode({"filter_entity_id": ",".join(ids), "end_time": end.isoformat()})
    raw = ha_get(f"/api/history/period/{urllib.parse.quote(start.isoformat())}?{q}")
    by_id = {lst[0]["entity_id"]: lst for lst in raw if lst}

    t0, n = start.timestamp(), int(hours * 3600 // bucket_s) + 1
    series = []
    for s in series_cfg:
        pts: list[tuple[float, float]] = []
        for st in by_id.get(s["entity"], []):
            v = st.get("attributes", {}).get(s["attribute"]) if s.get("attribute") else st.get("state")
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            ts = dt.datetime.fromisoformat(st["last_changed"]).timestamp()
            pts.append((max(ts, t0), v))
        # step-hold into fixed buckets (HA records changes, not samples)
        vals: list[float | None] = []
        j, cur = 0, None
        for k in range(n):
            bt = t0 + k * bucket_s
            while j < len(pts) and pts[j][0] <= bt:
                cur = pts[j][1]
                j += 1
            vals.append(round(cur, 1) if cur is not None else None)
        nums = [v for v in vals if v is not None]
        series.append({"label": s.get("label") or s["entity"], "entity": s["entity"], "values": vals,
                       "now": nums[-1] if nums else None,
                       "min": min(nums) if nums else None, "max": max(nums) if nums else None})

    nights = []
    if opts.get("nightShading"):
        cur_start = None
        for st in by_id.get("sun.sun", []):
            ts = max(dt.datetime.fromisoformat(st["last_changed"]).timestamp(), t0)
            if st["state"] == "below_horizon" and cur_start is None:
                cur_start = ts
            elif st["state"] == "above_horizon" and cur_start is not None:
                nights.append([cur_start, ts]); cur_start = None
        if cur_start is not None:
            nights.append([cur_start, end.timestamp()])
    return {"start": t0, "bucketSeconds": bucket_s, "end": end.timestamp(), "series": series,
            "nights": nights, "unit": opts.get("unit", "")}


def src_money(opts: dict) -> dict:
    """Tallied's "Spending this month" pace and last week's recap. Only spending figures go to the screen:
    the recap's net worth and income fields are dropped here on purpose (Mark's call, 2026-10-30)."""
    key = secret("tallied")
    if not key:
        raise RuntimeError("no Tallied API key")
    hdr = {"X-API-Key": key, "Accept": "application/json"}
    pace = json.loads(get(f"{TALLIED_URL}/recap/month-pace", hdr))
    week = json.loads(get(f"{TALLIED_URL}/recap/weekly", hdr))
    keep_pace = ("month", "last_month", "days_in_month", "this_month", "last_month_series", "this_total",
                 "same_day_last_month", "last_month_total")
    keep_week = ("week_start", "week_end", "complete", "spending", "prior_weekly_avg", "transaction_count",
                 "uncategorized", "categories", "largest", "upcoming_bills")
    return {"pace": {k: pace.get(k) for k in keep_pace}, "week": {k: week.get(k) for k in keep_week}}


def src_knowledge(opts: dict) -> dict:
    """The address of the knowledge app's ambient page (a 3D graph of Mark's notes drifting through space), for the
    iframe in web/slides/knowledge.js. The key goes only in the URL fragment: a fragment is never sent to any
    server, and the page reads it and sends it as an X-API-Key header itself. Never a query string (it would land in
    access logs). Privacy is the slide's business (`&privacy=1` in the fragment plus a postMessage), so this data
    doesn't depend on privacy mode and can be cached for a long time.

    With AMBIENT_KNOWLEDGE_PROXY (the wall server) the address is this server's own copy of the page and the key
    never leaves the server: the page insists on something shaped like a key, so it gets a stand-in."""
    key = secret("knowledge")
    if not key:
        raise RuntimeError("no knowledge ambient key")
    if KNOWLEDGE_PROXY:
        return {"src": f"/ambient#key={KNOWLEDGE_STAND_IN}"}
    return {"src": f"{opts.get('url') or KNOWLEDGE_URL}#key={urllib.parse.quote(key, safe='')}"}


KNOWLEDGE_STAND_IN = "kn_the-wall-server-adds-the-real-one"
# What the ambient page asks for, and nothing else: path -> (path and query upstream, with the key?). The queries are
# fixed here, so nobody on the network can use this server to ask the knowledge app for more than the slide shows.
KNOWLEDGE_PATHS = {
    "/ambient": ("/ambient", False),
    "/theme-init.js": ("/theme-init.js", False),
    "/favicon.svg": ("/favicon.svg", False),
    "/manifest.webmanifest": ("/manifest.webmanifest", False),
    "/api/me": ("/api/me", True),
    "/api/graph": ("/api/graph?scope=default&include_diary=false", True),
    "/api/graph/layout": ("/api/graph/layout?scope=default", True),
}


def knowledge_proxy(path: str) -> tuple[bytes, dict] | None:
    """The knowledge app's answer for one of the ambient page's paths as (body, headers), with the key added on the
    way out where it's needed. None when the path isn't one of them, or the slide isn't on this display."""
    if not KNOWLEDGE_PROXY:
        return None
    if re.fullmatch(r"/assets/[\w-][\w.-]*", path):
        upstream, keyed = path, False
    elif path in KNOWLEDGE_PATHS:
        upstream, keyed = KNOWLEDGE_PATHS[path]
    else:
        return None
    if not any(s.get("source") == "knowledge" and available(s) for s in load_config()["slides"]):
        return None
    hdr = {"User-Agent": "ambient-display/1.0", **({"X-API-Key": secret("knowledge")} if keyed else {})}
    with urllib.request.urlopen(urllib.request.Request(KNOWLEDGE_PROXY + upstream, headers=hdr), timeout=20) as r:
        body, got = r.read(), r.headers
    if path == "/api/me":   # says who the key belongs to; the page only wants the flight mode
        body = json.dumps({"ambient_mode": json.loads(body).get("ambient_mode")}).encode()
    if path == "/api/graph" and st.privacy_on():   # titles only, as the page shows it then: the text stays here
        graph = json.loads(body)
        for node in graph.get("nodes") or [] if isinstance(graph, dict) else []:
            if isinstance(node, dict):
                node.pop("summary_short", None)
        body = json.dumps(graph).encode()
    headers = {"Content-Type": got.get("Content-Type") or "application/octet-stream",
               "Cache-Control": (got.get("Cache-Control") if path.startswith("/assets/") else None) or "no-store"}
    csp = got.get("Content-Security-Policy")
    if csp:   # the page is framed by this server's own slideshow, and by nothing else
        headers["Content-Security-Policy"] = re.sub(r"frame-ancestors [^;]*", "frame-ancestors 'self'", csp)
    return body, headers


LOCAL_QUOTES = [  # fallback when ZenQuotes is down; same list as the daily report's
    ("The best way out is always through.", "Robert Frost"),
    ("Success is not final, failure is not fatal: it is the courage to continue that counts.", "Winston Churchill"),
    ("Do the hard jobs first. The easy jobs will take care of themselves.", "Dale Carnegie"),
    ("It does not matter how slowly you go as long as you do not stop.", "Confucius"),
    ("Quality is not an act, it is a habit.", "Aristotle"),
    ("Make it work, make it right, make it fast.", "Kent Beck"),
    ("Simplicity is the ultimate sophistication.", "Leonardo da Vinci"),
    ("Discipline equals freedom.", "Jocko Willink"),
]
_daily: dict[str, tuple[str, dict]] = {}   # source -> (local date, data): things that change once a day


def src_quote(opts: dict) -> dict:
    """ZenQuotes' quote of the day (free, no key; credit required), the same source as the daily report."""
    day = today().isoformat()
    if _daily.get("quote", ("",))[0] == day:
        return _daily["quote"][1]
    try:
        q = json.loads(get("https://zenquotes.io/api/today", timeout=10))[0]
        data = {"quote": q["q"], "author": q["a"], "source": "zenquotes"}
        _daily["quote"] = (day, data)
    except Exception:
        q, a = LOCAL_QUOTES[today().toordinal() % len(LOCAL_QUOTES)]
        data = {"quote": q, "author": a, "source": "local"}   # not cached, so ZenQuotes is retried
    return data


def src_onthisday(opts: dict) -> dict:
    """Wikipedia's curated "On this day" events for today's date (the Main Page selection, so they're the
    notable ones). The page picks one per showing. Each event carries its main article's summary and image."""
    t = today()
    if _daily.get("onthisday", ("",))[0] == t.isoformat():
        return _daily["onthisday"][1]
    raw = json.loads(get(f"https://en.wikipedia.org/api/rest_v1/feed/onthisday/selected/{t.month:02d}/{t.day:02d}",
                         {"Accept": "application/json"}, timeout=20))
    events = []
    for e in raw.get("selected", []):
        pages = [p for p in e.get("pages", []) if p.get("extract")]
        # year must be a plain number: it goes to the page as one, and anything else isn't an event we can date
        if type(e.get("year")) is not int or not e["year"] or not pages:
            continue
        # The feed doesn't say which linked article is the event itself; the one whose summary mentions the
        # date and year usually is ("...held on October 30, 2010"), otherwise the first link.
        mname = dt.date(2000, t.month, 1).strftime("%B")
        date_re = re.compile(rf"\b({mname} {t.day}\b|{t.day} {mname}\b)")
        def score(i_p):
            i, p = i_p
            ex = p["extract"]
            return (3 * bool(date_re.search(ex)) + 2 * (str(e["year"]) in ex) + (str(e["year"]) in p["titles"]["normalized"]), -i)
        main = max(enumerate(pages), key=score)[1]
        pages = [main] + [p for p in pages if p is not main]
        img = None
        for p in pages:
            o, th = p.get("originalimage") or {}, p.get("thumbnail") or {}
            if o.get("source"):
                # a 960 px rendition is plenty for half the screen; small originals are used as-is. Wikimedia only
                # serves its standard thumbnail widths (e.g. 500, 960, 1280); others such as 1000 get HTTP 400.
                img = {"src": re.sub(r"/\d+px-", "/960px-", th["source"]) if o.get("width", 0) > 960 and th.get("source") else o["source"],
                       "fallback": o["source"],
                       "w": o.get("width"), "h": o.get("height"), "title": p["titles"]["normalized"]}
                break
        events.append({"year": e["year"], "text": e["text"], "title": main["titles"]["normalized"],
                       "description": main.get("description", ""), "extract": main["extract"], "image": img,
                       "related": [{"title": p["titles"]["normalized"], "description": p.get("description", "")}
                                   for p in pages[1:4]]})
    data = {"month": t.month, "day": t.day, "events": events}
    if events:
        _daily["onthisday"] = (t.isoformat(), data)
    return data


ACTIVE_STATES = {"on", "unlocked", "open", "home", "detected", "playing"}


def src_ha_timeline(opts: dict) -> dict:
    """On/off style history (locks, motion, occupancy, people) as merged state spans per entity.
    Options: hours, nightShading, groups: [{label, rows: [{entity, label, kind?}]}]; kind "location" = a person
    entity whose every zone is drawn (home, named places, away), not just on/off."""
    hours = float(opts.get("hours", 12))
    end = now()
    start = end - dt.timedelta(hours=hours)
    groups = opts.get("groups", [])
    ids = [r["entity"] for g in groups for r in g.get("rows", [])]
    if opts.get("nightShading"):
        ids.append("sun.sun")
    q = urllib.parse.urlencode({"filter_entity_id": ",".join(ids), "end_time": end.isoformat()})
    raw = ha_get(f"/api/history/period/{urllib.parse.quote(start.isoformat())}?{q}")
    by_id = {lst[0]["entity_id"]: lst for lst in raw if lst}
    t0, t1 = start.timestamp(), end.timestamp()

    def spans(eid: str) -> list[list]:
        out: list[list] = []   # [start, end, state]
        for st in by_id.get(eid, []):
            ts = max(dt.datetime.fromisoformat(st["last_changed"]).timestamp(), t0)
            if out and out[-1][2] == st["state"]:
                continue
            if out:
                out[-1][1] = ts
            out.append([ts, t1, st["state"]])
        return [s for s in out if s[1] > s[0]]

    out_groups = []
    for g in groups:
        rows = []
        for r in g.get("rows", []):
            sp = spans(r["entity"])
            active = [s for s in sp if s[2] in ACTIVE_STATES]
            rows.append({"label": r.get("label") or r["entity"], "entity": r["entity"], "kind": r.get("kind"),
                         "spans": [[round(a), round(b), s] for a, b, s in sp],
                         "state": sp[-1][2] if sp else None,
                         "events": sum(1 for s in active if s[0] > t0),
                         "activeMinutes": round(sum(b - a for a, b, _ in active) / 60)})
        out_groups.append({"label": g.get("label", ""), "rows": rows})

    nights = []
    if opts.get("nightShading"):
        nights = [[a, b] for a, b, s in spans("sun.sun") if s == "below_horizon"]
    return {"start": t0, "end": t1, "groups": out_groups, "nights": nights}


METRICS = Path(os.environ.get("AMBIENT_METRICS_DIR") or Path.home() / "Library/Caches/ambient-display/metrics")
DISK_LABELS = {"/": "System", "/data": "Data", "/storage": "Storage", "/mnt/nas": "NAS"}


PROBE_METRICS = ROOT / "probe-metrics.sh"
_prom_last: dict[str, dict] = {}   # query name -> last good answer (AMBIENT_PROMETHEUS_URL), like the probe's files


def prometheus_queries(script: Path = PROBE_METRICS) -> tuple[dict[str, str], dict[str, str]]:
    """The "server" slide's (instant, range) Prometheus queries, read from probe-metrics.sh so the list lives in
    one place: its `instant=( ... )` and `range=( ... )` zsh arrays of `name 'query'` / `name "query"` lines, with
    $NET filled in."""
    text = script.read_text()
    net = re.search(r"^NET='([^']*)'", text, re.M).group(1)

    def block(name):
        body = re.search(rf"^{name}=\((.*?)^\)", text, re.M | re.S).group(1)
        out = {}
        for line in body.splitlines():
            m = re.fullmatch(r"\s*(\w+)\s+(?:'([^']*)'|\"([^\"]*)\")\s*", line)
            if m:
                out[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3).replace("$NET", net)
        return out
    return block("instant"), block("range")


def prometheus_fetch(base: str = "", now_ts: float | None = None) -> tuple[dict, dict]:
    """What probe-metrics.sh does, from Python (the wall server; no Local Network privacy in a pod): every query
    against `base` (AMBIENT_PROMETHEUS_URL, no login in-cluster). A failed query keeps its last good answer.
    Returns (status like _status.json, name -> the API's JSON)."""
    base = base or PROMETHEUS_URL
    end = int(now_ts or time.time())
    instant, ranges = prometheus_queries()
    jobs = [(k, "query", {"query": q}) for k, q in instant.items()] + [
        (k, "query_range", {"query": q, "start": end - 3 * 3600, "end": end, "step": 60}) for k, q in ranges.items()]
    failed = 0
    for name, ep, params in jobs:
        try:
            d = json.loads(get(f"{base}/api/v1/{ep}?{urllib.parse.urlencode(params)}", timeout=15))
            if d.get("status") != "success":
                raise ValueError("not success")
            _prom_last[name] = d
        except Exception:
            failed += 1
    if failed == len(jobs):
        return {"error": "Prometheus unreachable", "at": end}, _prom_last
    return {"at": end, "failed": failed}, _prom_last


def src_server(opts: dict) -> dict:
    """83rr-poweredge stats from the Prometheus query results probe-metrics.sh leaves in METRICS
    (LaunchAgent com.markcheli.ambient-metrics, every minute; see that script for why it's separate),
    or, with AMBIENT_PROMETHEUS_URL set, from the same queries asked here (prometheus_fetch)."""
    fetched = None
    if PROMETHEUS_URL:
        status, fetched = prometheus_fetch()
    else:
        status = json.loads((METRICS / "_status.json").read_text())
    if status.get("error"):
        raise RuntimeError(status["error"])

    def res(name):
        if fetched is not None:
            if name not in fetched:
                raise RuntimeError(f"no Prometheus answer for {name}")
            return fetched[name]["data"]["result"]
        return json.loads((METRICS / f"{name}.json").read_text())["data"]["result"]

    def one(name):
        r = res(name)
        return float(r[0]["value"][1]) if r else None

    def series(name):
        r = res(name)
        return [[int(t), round(float(v), 2)] for t, v in r[0]["values"]] if r else []

    size = {r["metric"]["mountpoint"]: float(r["value"][1]) for r in res("disks")}
    free = {r["metric"]["mountpoint"]: float(r["value"][1]) for r in res("disksFree")}
    disks = [{"mount": m, "label": DISK_LABELS.get(m, m), "sizeBytes": size[m],
              "usedPct": round(100 * (1 - free.get(m, 0) / size[m]), 1)}
             for m in DISK_LABELS if size.get(m)]
    load = {r["metric"]["__name__"]: round(float(r["value"][1]), 2) for r in res("load")}
    return {
        "at": status.get("at"), "stale": time.time() - status.get("at", 0) > 300, "failed": status.get("failed", 0),
        "cpu": one("cpu"), "mem": one("mem"), "memTotal": one("memTotal"), "cores": one("cores"),
        "netIn": one("netIn"), "netOut": one("netOut"), "containers": one("containers"),
        "uptime": one("uptime"), "targetsUp": one("targetsUp"), "targetsDown": one("targetsDown"),
        "load": [load.get("node_load1"), load.get("node_load5"), load.get("node_load15")],
        "disks": disks,
        "topCpu": [{"name": r["metric"].get("name"), "value": round(float(r["value"][1]), 1)} for r in res("topCpu")],
        "topMem": [{"name": r["metric"].get("name"), "value": float(r["value"][1])} for r in res("topMem")],
        "series": {"netIn": series("netInSeries"), "netOut": series("netOutSeries"),
                   **{r["metric"]["__name__"].removeprefix("node_"): [[int(t), round(float(v), 2)] for t, v in r["values"]]
                      for r in res("loadSeries")}},   # load1, load5, load15
    }


CONTROL_STALE_S = 150    # the map probe writes every 30 s; older than this shows "stale" on the slides
ALERT_WINDOW_S = 24 * 3600
INCIDENTS_FRESH_S = 600


def _alert_counts(alerts: list[dict], names: dict[str, set[str]], since: float) -> dict[str, int]:
    """namespace -> how many alerts in the window mention it (its name, an app or a workload in it, as a whole word).
    ntfy alerts aren't tagged with a namespace, so a mention is the best link there is."""
    out: dict[str, int] = {}
    texts = [" ".join([str(a.get("title") or ""), str(a.get("message") or ""), " ".join(map(str, a.get("tags") or []))]).lower()
             for a in alerts if (a.get("epoch") or 0) >= since]
    for ns, words in names.items():
        pats = [re.compile(rf"(?<![\w-]){re.escape(w.lower())}(?![\w-])") for w in words if len(w) >= 3]
        n = sum(1 for t in texts if any(p.search(t) for p in pats))
        if n:
            out[ns] = n
    return out


ALERT_LIST_MAX = 3        # alerts the 3D slide lists for the namespace the camera is on
_RECOVERED_WORDS = re.compile(r"\b(recovered|resolved|back up|is up|succeeded again|ok again)\b|\u2705", re.I)
_STATE_RANK = {"firing": 0, "alert": 1, "quiet": 1, "recovered": 2}
# Grafana titles start with "🚨 [FIRING:2]" or "✅ [RESOLVED]", which would contradict the state the slide shows
# beside them, and carry the folder name; both go.
_GRAFANA_PREFIX = re.compile(r"^\W*\[(firing(:\d+)?|resolved)\]\s*", re.I)


_NS_LABEL = re.compile(r"\bnamespace\s*[=:]\s*([a-z0-9][a-z0-9-]*)")


def _alert_title(title) -> str:
    t = _GRAFANA_PREFIX.sub("", str(title or "Alert")).replace(" Homelab alerts", "").strip()
    return _clip(t or "Alert", 100)


def _clip(text, n: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "\u2026"


def _ns_patterns(words) -> list[re.Pattern]:
    return [re.compile(rf"(?<![\w-]){re.escape(w.lower())}(?![\w-])") for w in words if len(w) >= 3]


def _alert_items(incidents: list[dict] | None, alerts: list[dict], since: float) -> list[tuple[str, dict]]:
    """(text to match, what the slide shows) per alert in the window. From the control page's incidents when the
    probe has them (failure and recovery joined, its triage status and note), else from the raw ntfy alerts with
    repeats of one title folded together."""
    items: list[tuple[str, dict]] = []
    if incidents is not None:
        for inc in incidents:
            last = inc.get("last_epoch") or 0
            if last < since:
                continue
            sub = inc.get("alerts") or []
            text = " ".join([str(inc.get("title") or ""), *(f"{a.get('title') or ''} {a.get('message') or ''} "
                                                             f"{' '.join(map(str, a.get('tags') or []))}" for a in sub)])
            back = next((a.get("epoch") for a in sub if a.get("recovery")), None)
            tri = inc.get("triage") or {}
            status = inc.get("status") or "open"
            items.append((text.lower(), {
                "title": _alert_title(inc.get("title")), "state": inc.get("state") or "firing",
                "first": inc.get("first_epoch") or last, "last": last, "back": back,
                "count": int(inc.get("failures") or inc.get("count") or 1),
                "review": None if status == "open" else status, "note": _clip(tri.get("note"), 160) or None,
            }))
        return items
    folded: dict[str, tuple[str, dict]] = {}
    for a in sorted(alerts, key=lambda a: a.get("epoch") or 0):
        ep = a.get("epoch") or 0
        if ep < since:
            continue
        title = str(a.get("title") or "Alert")
        text = f"{title} {a.get('message') or ''} {' '.join(map(str, a.get('tags') or []))}".lower()
        if title in folded:
            t, it = folded[title]
            folded[title] = (f"{t} {text}", {**it, "last": ep, "count": it["count"] + 1})
        else:
            folded[title] = (text, {"title": _alert_title(title), "first": ep, "last": ep, "back": None, "count": 1,
                                    "review": None, "note": None,
                                    "state": "recovered" if _RECOVERED_WORDS.search(title) else "alert"})
    return list(folded.values())


def _alert_lists(items: list[tuple[str, dict]], names: dict[str, set[str]]) -> dict[str, list[dict]]:
    """namespace -> its alerts, still firing first, then newest: an alert belongs to every namespace whose name, app
    or workload it names as a whole word (ntfy alerts carry no namespace)."""
    out: dict[str, list[dict]] = {}
    # A Grafana alert names its namespace as a label; then it belongs there alone, not to every namespace its
    # text happens to mention (its "grafana" source tag would otherwise put it under the grafana namespace too).
    labelled = [{m for m in _NS_LABEL.findall(text)} for text, _ in items]
    for ns, words in names.items():
        pats = _ns_patterns(words)
        hits = [it for (text, it), own in zip(items, labelled)
                if (ns in own if own else any(p.search(text) for p in pats))]
        if hits:
            out[ns] = sorted(hits, key=lambda it: (_STATE_RANK.get(it["state"], 1), -it["last"]))
    return out


def map_payload(raw: dict, alerts: dict | None, status: dict, now_ts: float, incidents: dict | None = None) -> dict:
    """The control page's /api/map, cut down to what the hexagon slides draw: per pod its health and the numbers
    behind each colour mode, per namespace its alerts in the last 24 h (the count, and the first few for the 3D
    slide to list: title, still firing or recovered, when, and the triage note once someone wrote one), plus totals.
    No pod specs, images or URLs."""
    alert_list = (alerts or {}).get("alerts") or []
    since = now_ts - ALERT_WINDOW_S
    namespaces, names = [], {}
    for ns in raw.get("namespaces") or []:
        pods = []
        for p in ns.get("pods") or []:
            rx, tx = p.get("net_rx_bytes_per_s"), p.get("net_tx_bytes_per_s")
            pods.append({
                "uid": p.get("uid") or f"{ns.get('name')}/{p.get('name')}", "name": p.get("name"),
                "workload": "/".join((p.get("owner") or "").split("/")[1:]) or p.get("name"),
                "app": p.get("app"), "health": p.get("health") or "warn", "status": p.get("status"),
                "ready": p.get("ready"), "restarts": int(p.get("restarts") or 0),
                # The control page's honest flag: a back-off now or a restart in the last hour, leaving out the
                # restarts a node boot causes. A page without it: failing pods only, never "every pod that restarted".
                "restarting": bool(p.get("restarting", p.get("health") == "bad")),
                # Last restart was the node booting: the Restarts colour leaves that one out.
                "bootRestart": bool(p.get("boot_restart")),
                "mem": p.get("memory_bytes"), "cpu": p.get("cpu_cores"),
                "net": None if rx is None and tx is None else (rx or 0) + (tx or 0),
                "hostNet": bool(p.get("host_network")), "deployAge": p.get("deploy_age_seconds"),
                # For the "just deployed" ring: when the revision rolled out (checked against the boot window), and
                # whether it's a Job's pod (a CronJob run isn't a deploy).
                "deployedAt": p.get("deployed_at"), "job": (p.get("owner") or "").startswith("Job/"),
            })
        names[ns.get("name")] = {ns.get("name") or "", *(ns.get("apps") or []), *(p["workload"] for p in pods)}
        namespaces.append({"name": ns.get("name"), "apps": ns.get("apps") or [], "mem": ns.get("memory_bytes"),
                           "cpu": ns.get("cpu_cores"), "pods": pods})
    inc_list = (incidents or {}).get("incidents") if isinstance(incidents, dict) else None
    lists = _alert_lists(_alert_items(inc_list, alert_list, since), names)
    per_ns = _alert_counts(alert_list, names, since)
    for ns in namespaces:
        listed = lists.get(ns["name"], [])
        # With incidents a repeat or a recovery doesn't count twice; without them it's the raw mentions, as before.
        ns["alerts"] = len(listed) if inc_list is not None else per_ns.get(ns["name"], 0)
        ns["alertList"] = listed[:ALERT_LIST_MAX]
        ns["alertMore"] = max(0, len(listed) - ALERT_LIST_MAX)
    every = [p for ns in namespaces for p in ns["pods"]]
    recent = [a for a in alert_list if (a.get("epoch") or 0) >= since]
    at = status.get("at") or 0
    notes = [f"{k}: {'unavailable' if not v.get('available') else 'last good data'}"
             for k, v in (raw.get("sources") or {}).items() if isinstance(v, dict) and (not v.get("available") or v.get("stale"))]
    return {
        "at": at, "age": round(now_ts - at) if at else None,
        "stale": bool(status.get("error")) or now_ts - at > CONTROL_STALE_S, "error": status.get("error"),
        "metricsAvailable": bool(raw.get("metrics_available")), "notes": notes,
        "boot": {"at": raw.get("node_boot_at"), "settle": raw.get("boot_settle_seconds")},
        "totals": {
            "pods": len(every), "namespaces": len(namespaces),
            "mem": sum(p["mem"] or 0 for p in every), "cpu": sum(p["cpu"] or 0 for p in every),
            "restarts": sum(p["restarts"] for p in every),
            "restarting": sum(1 for p in every if p["restarting"]),
            "health": {h: sum(1 for p in every if p["health"] == h) for h in ("ok", "warn", "bad", "done")},
            "alerts24h": len(recent), "alertsHigh24h": sum(1 for a in recent if (a.get("priority") or 3) >= 4),
        },
        "namespaces": namespaces,
    }


CONTROL3D_URL = "https://server.ops.markcheli.com/?view=3d&kiosk=1"


def src_control3d(opts: dict) -> dict:
    """The Cluster 3D slide: just the control page's kiosk address (the page itself, in an iframe, draws the 3D map;
    the display's Chrome reaches the LAN, unlike this server). `options.url` overrides it."""
    return {"src": opts.get("url") or CONTROL3D_URL}


def src_servermap(opts: dict) -> dict:
    """The 83rr control page's cluster map (one hexagon per pod, grouped by namespace) for the "servermap" slide,
    from the files probe-map.sh leaves in METRICS every 30 s. The files outlive a failed probe, so the slide keeps
    the last good map and says it's stale."""
    try:
        raw = json.loads((METRICS / "control-map.json").read_text())
    except FileNotFoundError:
        raise RuntimeError("map probe has not run yet")
    def optional(name):
        try:
            return json.loads((METRICS / name).read_text())
        except (OSError, ValueError):
            return {}
    status = optional("_control.json") or {"at": (METRICS / "control-map.json").stat().st_mtime}
    # Incidents (alerts joined with their recovery and triage note) are newer than the map; a file the probe hasn't
    # refreshed in 10 min (page without the endpoint, or it failing) is ignored, and the raw alerts are used.
    inc_file = METRICS / "control-incidents.json"
    try:
        fresh = time.time() - inc_file.stat().st_mtime < INCIDENTS_FRESH_S
    except OSError:
        fresh = False
    incidents = optional("control-incidents.json") if fresh else None
    return map_payload(raw, optional("control-alerts.json"), status, time.time(), incidents or None)


def fixture_servermap(opts: dict) -> dict:
    """Clearly fake cluster map for previews and screenshots (`?fixture=1`): about 60 pods in 38 namespaces like the
    real one, every health state, restarts, a host-network pod and alerts, with fixed random numbers."""
    import random
    rnd = random.Random(83)
    groups = {"monitoring": ["prometheus", "grafana", "loki", "alertmanager", "node-exporter", "kube-state-metrics"],
              "kube-system": ["coredns", "traefik", "metrics-server", "local-path-provisioner", "svclb-traefik"],
              "argocd": ["argocd-server", "argocd-repo-server", "argocd-application-controller"],
              "logging": ["opensearch", "opensearch-dashboards", "fluent-bit"],
              "deptrack": ["deptrack-apiserver", "deptrack-frontend", "deptrack-postgres"],
              "control": ["control-page", "control-actions"], "knowledge": ["knowledge", "knowledge-db"],
              "tallied": ["tallied", "tallied-db"], "seafile": ["seafile", "seafile-db"], "tasks": ["tasks", "tasks-db"]}
    for name in ["ntfy", "plex", "registry", "uptime-kuma", "home-assistant", "cookbook", "website", "rigready",
                 "mqtt", "zigbee2mqtt", "vaultwarden", "immich", "paperless", "jellyfin", "sonarr", "radarr",
                 "prowlarr", "basic-memory", "cert-manager", "sealed-secrets", "backup", "speedtest", "ollama",
                 "wiki", "n8n", "minio", "cloudflared", "renovate"]:
        groups[name] = [name] + ([f"{name}-worker"] if rnd.random() < .12 else [])
    namespaces = []
    for ns, workloads in groups.items():
        pods = []
        for w in workloads:
            mem = math.exp(rnd.uniform(math.log(6e6), math.log(5e9)))
            pods.append({"uid": f"sample-{ns}-{w}", "name": f"{w}-{rnd.randrange(16**5):05x}", "owner": f"Deployment/{w}",
                         "app": ns, "health": "ok", "status": "Running", "ready": "1/1",
                         "restarts": rnd.choice([0] * 12 + [1, 2, 3]), "memory_bytes": mem,
                         "cpu_cores": math.exp(rnd.uniform(math.log(5e-4), math.log(1.8))),
                         "net_rx_bytes_per_s": math.exp(rnd.uniform(math.log(50), math.log(2e6))),
                         "net_tx_bytes_per_s": math.exp(rnd.uniform(math.log(50), math.log(1e6))),
                         "host_network": w in ("plex", "registry"),
                         "deploy_age_seconds": math.exp(rnd.uniform(math.log(600), math.log(40 * 86400)))})
        namespaces.append({"name": ns, "apps": [ns], "pods": pods,
                           "memory_bytes": sum(p["memory_bytes"] for p in pods), "cpu_cores": sum(p["cpu_cores"] for p in pods)})
    by = {p["uid"]: p for ns in namespaces for p in ns["pods"]}
    for p in by.values():
        p["restarting"] = False   # the sample's 1-3 restarts are old ones (or the node booting)
    by["sample-tasks-tasks-db"].update(health="bad", status="CrashLoopBackOff", ready="0/1", restarts=14, restarting=True,
                                       memory_bytes=None, cpu_cores=None)
    by["sample-immich-immich"].update(health="warn", status="ContainerCreating", ready="0/1", restarts=0)
    by["sample-logging-opensearch"].update(health="warn", status="Running", ready="0/1", restarts=3)
    by["sample-backup-backup"].update(health="done", status="Completed", ready="0/1", cpu_cores=None, net_rx_bytes_per_s=None, net_tx_bytes_per_s=None)
    now_ts = time.time()
    alerts = {"alerts": [{"title": "Sample: tasks-db is crash-looping", "message": "", "epoch": now_ts - 900, "priority": 4},
                         {"title": "Sample: plex transcode queue high", "message": "", "epoch": now_ts - 7200, "priority": 3},
                         {"title": "Sample: tasks backup slow", "message": "", "epoch": now_ts - 20000, "priority": 3}]}
    def inc(title, state, first, last=None, back=None, status="open", note=None, failures=1):
        last = last or first
        sub = [{"title": title, "message": "", "epoch": now_ts - first, "recovery": False}]
        if back:
            sub.insert(0, {"title": f"{title} recovered", "message": "", "epoch": now_ts - back, "recovery": True})
        return {"title": title, "state": state, "first_epoch": now_ts - first, "last_epoch": now_ts - (back or last),
                "failures": failures, "status": status, "alerts": sub,
                "triage": {"status": status, "note": note} if note or status != "open" else None}
    incidents = {"incidents": [
        inc("Sample: tasks-db is crash-looping", "firing", 2400, 300, failures=6),
        inc("Sample: tasks backup slow", "recovered", 20000, back=18500, status="resolved",
            note="Sample note: the nightly disk scrub ran at the same time; moved the backup an hour later."),
        inc("Sample: tasks API 5xx above 1%", "recovered", 9000, back=8400),
        inc("Sample: tasks certificate renews in 7 days", "quiet", 40000),
        inc("Sample: plex transcode queue high", "quiet", 7200, status="investigating"),
    ]}
    raw = {"metrics_available": True, "sources": {}, "namespaces": namespaces}
    return {**map_payload(raw, alerts, {"at": now_ts - 12}, now_ts, incidents), "fixture": True}


# name -> (function, cache TTL seconds). What the screen shows can be up to TTL + WARM_EVERY old.
SOURCES = {
    "calendar": (src_calendar, 300),
    "tasks": (src_tasks, 30),   # short: agents add and update items all the time, and it's two quick calls
    "status": (src_status, 120),
    "ha_history": (src_ha_history, 300),
    "ha_timeline": (src_ha_timeline, 120),
    "money": (src_money, 900),
    "quote": (src_quote, 600),
    "onthisday": (src_onthisday, 600),
    "server": (src_server, 30),
    "servermap": (src_servermap, 15),   # the flat Cluster map slide; the probe writes every 30 s
    "control3d": (src_control3d, 3600),   # only an address: the control page in an iframe draws Cluster 3D
    "knowledge": (src_knowledge, 3600),   # only an address; the key doesn't change
}
# Fake data per source for `GET /api/slide/<id>?fixture=1` (the page passes `?fixture=1` on). Never cached, never
# fetched from anywhere, so a slide's look can be checked without real data on the screen or in a screenshot.
FIXTURES = {
    "tasks": fixture_tasks,
    "servermap": fixture_servermap,
}


def slide_data(slide: dict, force: bool = False) -> dict:
    name = slide.get("source")
    if not name:
        return {}
    if name not in SOURCES:
        raise KeyError(f"unknown source {name!r}")
    fn, ttl = SOURCES[name]
    key = name + json.dumps(slide.get("options", {}), sort_keys=True)
    with _cache_lock:
        hit = _cache.get(key)
    if hit and not force and time.time() - hit[0] < ttl:
        return hit[1]
    data = fn(slide.get("options", {}))
    with _cache_lock:
        _cache[key] = (time.time(), data)
    return data


WARM_EVERY = 15   # seconds between warmer passes; a pass only refetches what is past its TTL


def warm_once() -> None:
    """One warmer pass: drop private data while privacy mode is on, refetch every enabled slide's expired data."""
    if st.privacy_on():
        drop = {s.get("source") for s in load_config().get("slides", []) if st.is_private(s)}
        with _cache_lock:
            for key in [k for k in _cache if any(k.startswith(str(n) + "{") for n in drop)]:
                del _cache[key]
    for s in screen_config().get("slides", []):
        if s.get("enabled", True):
            try:
                slide_data(s)
            except Exception as e:
                log.warning("warm %s failed: %s", s.get("id"), type(e).__name__)


def warmer() -> None:
    """Keep every enabled slide's data fresh so slide changes never wait on a network call."""
    while True:
        try:
            warm_once()
        except Exception as e:
            log.warning("config unreadable: %s", e)
        time.sleep(WARM_EVERY)


# ----------------------------------------------------------------- server ----
class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WEB), **kw)

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _bad_host(self) -> bool:
        # Refuse any other Host so a web page can't DNS-rebind its name to 127.0.0.1 and read the slide data.
        # AMBIENT_ALLOWED_HOSTS adds the wall server's name (behind the edge nginx).
        host = self.headers.get("Host", "")
        if host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}") or host in EXTRA_HOSTS:
            return False
        self._json({"error": "bad host"}, 421)
        return True

    def _bad_origin(self) -> bool:
        # Browsers send Origin on every POST; refuse one from another site so a page open elsewhere on this Mac
        # can't post to the API (a simple cross-site POST needs no preflight). No Origin = a local script or test.
        origin = self.headers.get("Origin")
        if origin is None or origin in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}") or origin in EXTRA_ORIGINS:
            return False
        self._json({"error": "bad origin"}, 403)
        return True

    def do_GET(self):
        if self._bad_host():
            return
        path = urllib.parse.urlparse(self.path).path
        if path == "/healthz":
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok"); return
        if path == "/api/key":
            return self._json({"last": _last_key})
        if path == "/api/status":
            try:
                return self._json(status())
            except Exception as e:
                return self._json({"error": f"status: {type(e).__name__}"}, 500)
        if path == "/api/config":
            try:
                return self._json({**screen_config(), "_build": build_id()})
            except Exception as e:
                return self._json({"error": f"config: {e}"}, 500)
        m = re.fullmatch(r"/api/slide/([\w-]+)", path)
        if m:
            try:
                slide = next(s for s in load_config()["slides"] if s["id"] == m.group(1))
            except StopIteration:
                return self._json({"error": "no such slide"}, 404)
            if st.is_private(slide) and st.privacy_on():
                return self._json({"error": "hidden in privacy mode"}, 403)
            if not available(slide):
                return self._json({"error": "unavailable"}, 404)
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if query.get("fixture") and slide.get("source") in FIXTURES:
                return self._json({"generated": now().isoformat(timespec="seconds"), "fixture": True,
                                   "data": FIXTURES[slide["source"]](slide.get("options", {}))})
            try:
                return self._json({"generated": now().isoformat(timespec="seconds"), "data": slide_data(slide)})
            except Exception as e:
                log.warning("slide %s failed: %s", slide["id"], type(e).__name__)
                return self._json({"error": f"{type(e).__name__}"}, 502)
        if KNOWLEDGE_PROXY:
            try:
                page = knowledge_proxy(path)
            except Exception as e:
                log.warning("knowledge page %s failed: %s", path, type(e).__name__)
                return self._json({"error": f"knowledge: {type(e).__name__}"}, 502)
            if page:
                body, headers = page
                self.send_response(200)
                for k, v in {**headers, "Content-Length": str(len(body))}.items():
                    self.send_header(k, v)
                super().end_headers()   # its own Cache-Control, not this server's
                self.wfile.write(body)
                return
        if path.endswith((".js", ".html", ".json", ".css")):
            self.extensions_map.update({".js": "text/javascript"})
        return super().do_GET()

    def do_POST(self):
        global _last_key
        if self._bad_host() or self._bad_origin():
            return
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/key":
            _last_key = time.time()
            return self._json({"ok": True})
        if path == "/api/privacy":
            # Only the Mac's own menu bar. The wall has no login, so whoever opens it can't change the house;
            # its button is on the Home Assistant dashboard behind the tap.
            if HOST not in ("127.0.0.1", "localhost"):
                return self._json({"error": "not here"}, 403)
            try:
                on = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 256)))["on"]
                if not isinstance(on, bool):
                    raise ValueError
            except Exception:
                return self._json({"error": "bad body"}, 400)
            try:
                if st.house_entity():
                    privacy_set(on)
                else:
                    st.set_privacy(on)
            except Exception as e:
                return self._json({"error": type(e).__name__}, 502)
            return self._json({"privacy": st.privacy_on()})
        if path == "/api/showing":
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096)) or b"{}")
                _showing.clear()
                _showing.update(id=str(body.get("id", ""))[:64], title=str(body.get("title", ""))[:80], at=time.time())
            except Exception:
                return self._json({"error": "bad body"}, 400)
            return self._json({"ok": True})
        return self._json({"error": "not found"}, 404)

    def end_headers(self):
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store")   # the kiosk must never run a stale page
        super().end_headers()

    def log_message(self, *a):
        pass


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    st.follow_house(privacy_entity())
    if st.house_entity():
        threading.Thread(target=privacy_follower, daemon=True).start()
    threading.Thread(target=warmer, daemon=True).start()
    log.info("ambient-display %s (%s) serving %s on http://%s:%d/ (config %s%s)", VERSION, COMMIT, WEB, HOST, PORT,
             CONFIG.name, ", Prometheus direct" if PROMETHEUS_URL else "")
    Server((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()

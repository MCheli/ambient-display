"""Local data server for the home display (screen saver page).

Serves web/ on http://127.0.0.1:8765/ and /api/dashboard.json, an aggregate of:
  - events:  US holidays (public Google iCal), personal calendar (private iCal from
             1Password if present, else data/events-snapshot.json), and yearly
             birthdays/anniversaries from data/annual.json
  - home:    Home Assistant (location, indoor temperature, door locks, power, NAS)
  - tasks:   open tasks from tasks.markcheli.com (personal + professional)
  - homelab: Uptime Kuma status page, plus a cheap SSH probe of the server
             (running containers, last backup result) every 30 minutes

Secrets come from the 1Password vault "Agents" through `op read`, using the
read-only service account token in the login Keychain (OP_SERVICE_ACCOUNT_TOKEN).
They are kept in memory only and never logged. Every source fails soft: a broken
source shows "—" on the page and an entry in "errors", nothing else breaks.
"""
from __future__ import annotations

import datetime as dt
import http.server
import json
import logging
import os
import re
import socketserver
import statistics
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
DATA = ROOT / "data"
HOST, PORT = "127.0.0.1", int(os.environ.get("AMBIENT_PORT", "8765"))
TZ = ZoneInfo("America/New_York")
OP = "/opt/homebrew/bin/op"

HA_URL = "https://home.markcheli.com"
TASKS_URL = "https://tasks.markcheli.com"
KUMA_URL = "https://status.markcheli.com/api/status-page/heartbeat/homelab"
HOLIDAYS_ICS = "https://calendar.google.com/calendar/ical/en.usa%23holiday%40group.v.calendar.google.com/public/basic.ics"
SECRETS = {
    "ha": "op://Agents/HA agent token/credential",
    "tasks": "op://Agents/Tasks API key/credential",
    # Item "Google Calendar iCal (personal)", referenced by ID because op:// paths can't contain "(".
    "ics_personal": "op://Agents/g2hiv5u6aarvysgjtawefw254m/credential",
}
INDOOR_TEMPS = [  # averaged for "Inside"
    "sensor.bedroom_motion_sensor_temperature",
    "sensor.top_of_stairs_sensor_temperature",
    "sensor.hue_motion_sensor_5_temperature",
    "sensor.master_bathroom_motion_temperature",
]
LOCKS = {"lock.front": "Front", "lock.back": "Back", "lock.basement": "Basement"}

log = logging.getLogger("ambient")
_lock = threading.Lock()
_state: dict = {"generated": None, "events": [], "home": {}, "tasks": [], "homelab": {}, "errors": {}}
_secrets: dict[str, str | None] = {}
_ssh_cache: dict = {"at": 0.0, "data": {}}


# ---------------------------------------------------------------- helpers ----
def _op_token() -> str | None:
    tok = os.environ.get("OP_SERVICE_ACCOUNT_TOKEN")
    if tok:
        return tok
    r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "OP_SERVICE_ACCOUNT_TOKEN", "-w"],
                       capture_output=True, text=True)
    return r.stdout.strip() or None


def secret(name: str) -> str | None:
    """Read a secret once per process (re-tried if it failed)."""
    if _secrets.get(name):
        return _secrets[name]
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
    return val


def get(url: str, headers: dict | None = None, timeout: float = 12.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "ambient-display/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def today() -> dt.date:
    return dt.datetime.now(TZ).date()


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


def src_events() -> list[dict]:
    t0 = today()
    start, end = t0 - dt.timedelta(days=1), t0 + dt.timedelta(days=400)
    events: list[dict] = []
    errors = {}

    # Holidays: keep public holidays and well-known observances, drop the long tail
    try:
        hol = ics_events(get(HOLIDAYS_ICS).decode("utf-8", "replace"), start, end, "holiday")
        noisy = re.compile(r"(first day of|daylight saving|tax day|flag day|groundhog|earth day|arbor|"
                           r"election day|patriot|pearl harbor|tax|national|women's|black history)", re.I)
        events += [e for e in hol if not noisy.search(e["title"])]
    except Exception as e:
        errors["holidays"] = type(e).__name__

    # Personal calendar: live iCal if configured, else the exported snapshot
    url = secret("ics_personal")
    if url:
        try:
            events += ics_events(get(url).decode("utf-8", "replace"), start, end)
        except Exception as e:
            errors["personal_ics"] = type(e).__name__
    else:
        try:
            snap = json.loads((DATA / "events-snapshot.json").read_text())
            events += [e for e in snap.get("events", []) if dt.date.fromisoformat(e["start"][:10]) >= start]
            errors["personal_ics"] = "not configured (using snapshot " + snap.get("exported", "?") + ")"
        except Exception as e:
            errors["personal_ics"] = type(e).__name__

    # Yearly birthdays and anniversaries
    try:
        items = json.loads((DATA / "annual.json").read_text())["items"]
        for it in items:
            m, d = map(int, it["md"].split("-"))
            for y in (t0.year, t0.year + 1):
                try:
                    day = dt.date(y, m, d)
                except ValueError:  # Feb 29
                    day = dt.date(y, 2, 28)
                if start <= day <= end:
                    title = it["title"]
                    if it.get("year") and it["kind"] == "anniversary":
                        title += f" · {y - it['year']} yr" if y - it["year"] > 0 else ""
                    events.append({"start": day.isoformat(), "title": title, "allDay": True, "kind": it["kind"]})
    except Exception as e:
        errors["annual"] = type(e).__name__

    # Calendar entries like "Dad's Birthday" / "Mom's Brithday" become birthday items named "Dad" / "Mom",
    # so they merge with data/annual.json. Google's self-birthday "Happy birthday!" is dropped.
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
    events = cleaned

    # Drop duplicates (same day + same title, case-insensitive)
    seen, uniq = set(), []
    for e in sorted(events, key=lambda x: x["start"]):
        key = (e["start"][:10], e["title"].lower())
        if key not in seen:
            seen.add(key)
            uniq.append(e)
    _state["errors"].update(errors)
    return uniq


def src_home() -> dict:
    tok = secret("ha")
    if not tok:
        raise RuntimeError("no HA token")
    states = {s["entity_id"]: s for s in json.loads(get(f"{HA_URL}/api/states", {"Authorization": f"Bearer {tok}"}))}

    def num(eid):
        try:
            return float(states[eid]["state"])
        except Exception:
            return None

    temps = [v for v in (num(e) for e in INDOOR_TEMPS) if v is not None]
    person = states.get("person.mark_cheli", {}).get("state")
    who = {"home": "Mark home", "not_home": "Mark away"}.get(person, f"Mark · {person}" if person else None)
    lock_states = {name: states.get(eid, {}).get("state") for eid, name in LOCKS.items()}
    unlocked = [n for n, s in lock_states.items() if s == "unlocked"]
    if all(s == "locked" for s in lock_states.values()):
        doors = "All locked"
    elif unlocked:
        doors = ", ".join(unlocked) + " unlocked"
    else:
        doors = "Unknown"
    watts = num("sensor.total_mains_watts")
    nas = num("sensor.marksnas_volume_2_volume_used")
    return {
        "inside": f"{round(statistics.mean(temps))}°" if temps else None,
        "people": who,
        "power": (f"{watts / 1000:.1f} kW" if watts >= 1000 else f"{round(watts)} W") if watts is not None else None,
        "doors": doors,
        "doorsOk": doors == "All locked",
        "nas": f"{round(nas)}% used" if nas is not None else None,
        "nasPct": nas,
    }


def src_tasks() -> list[dict]:
    key = secret("tasks")
    if not key:
        raise RuntimeError("no tasks key")
    out = []
    for cat, label in (("personal", "Personal"), ("professional", "Work")):
        d = json.loads(get(f"{TASKS_URL}/api/cycles/current?" + urllib.parse.urlencode({"category": cat}),
                           {"X-API-Key": key, "Accept": "application/json"}))
        for t in sorted(d.get("tasks", {}).get("open", []) or [], key=lambda x: x.get("position", 0)):
            out.append({"title": t.get("title") or "(untitled)", "cat": label,
                        "pushed": int(t.get("push_forward_count") or 0)})
    return out


def src_homelab() -> dict:
    out: dict = {}
    try:
        k = json.loads(get(KUMA_URL))
        hb = k.get("heartbeatList", {})
        up = sum(1 for v in hb.values() if v and v[-1].get("status") == 1)
        out["monitors"] = f"{up}/{len(hb)}"
        out["monitorsOk"] = up == len(hb) and len(hb) > 0
    except Exception as e:
        _state["errors"]["kuma"] = type(e).__name__

    if time.time() - _ssh_cache["at"] > 1800:
        try:
            cmd = ("echo C=$(docker ps -q | wc -l)/$(docker ps -aq | wc -l); "
                   "L=$(grep -E 'Backup completed (successfully|WITH)' ~/83rr-poweredge/logs/backup.log | tail -1); echo \"B=$L\"; "
                   "echo D=$(df --output=pcent /storage 2>/dev/null | tail -1 | tr -d ' %')")
            r = subprocess.run(["/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ControlMaster=no",
                                "-o", "ControlPath=none", "-o", "VisualHostKey=no", "83rr-poweredge", cmd],
                               capture_output=True, text=True, timeout=25)
            kv = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
            data = {}
            if kv.get("C"):
                data["containers"] = kv["C"]
                run, tot = (kv["C"].split("/") + ["0"])[:2]
                data["containersOk"] = run == tot
            b = kv.get("B", "")
            m = re.match(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]", b)
            if m:
                ok = "successfully" in b
                # the server logs in UTC
                when = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).astimezone(TZ)
                age = (today() - when.date()).days
                hhmm = when.strftime("%-I:%M %p")
                label = hhmm if age == 0 else (f"yest {hhmm}" if age == 1 else f"{age}d ago")
                data["backup"] = label if ok else "FAILED " + label   # color shows OK
                data["backupOk"] = ok and (dt.datetime.now(TZ) - when) < dt.timedelta(hours=26)
            if kv.get("D", "").isdigit():
                data["storage"] = kv["D"] + "%"
            _ssh_cache.update(at=time.time(), data=data)
        except Exception as e:
            _state["errors"]["ssh"] = type(e).__name__
    out.update(_ssh_cache["data"])
    return out


def refresh_once() -> None:
    with _lock:
        _state["errors"] = {}
        for key, fn in (("events", src_events), ("home", src_home), ("tasks", src_tasks), ("homelab", src_homelab)):
            try:
                _state[key] = fn()
            except Exception as e:
                _state["errors"][key] = type(e).__name__
                log.warning("source %s failed: %s", key, type(e).__name__)
        _state["generated"] = dt.datetime.now(TZ).isoformat(timespec="seconds")


def refresher() -> None:
    while True:
        refresh_once()
        time.sleep(300)


# ----------------------------------------------------------------- server ----
class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WEB), **kw)

    def do_GET(self):
        if self.path.split("?")[0] == "/api/dashboard.json":
            with _lock:
                body = json.dumps(_state).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.split("?")[0] == "/healthz":
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok"); return
        return super().do_GET()

    def log_message(self, *a):
        pass


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    threading.Thread(target=refresher, daemon=True).start()
    log.info("serving %s on http://%s:%d/", WEB, HOST, PORT)
    Server((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()

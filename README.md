# ambient-display

Full-screen "home display" for the Mac mini (Marks-Mac-Mini), shown full-screen whenever the Mac has been idle for 2 minutes, like a screen saver. Replaces the old DAKboard.

Why not a real screen saver: the WebViewScreenSaver Homebrew cask was disabled on 2026-10-12 because it fails Gatekeeper, and bypassing Gatekeeper is off the table. `idle_kiosk.py` watches the HID idle time and opens the page in a separate-profile Chrome window in kiosk mode, then closes it on the first keyboard or mouse input.

![Home display](docs/mockup-2026-10-25.png)

## What it shows

- **Date and time:** large date, month progress bar, week and day of year, live clock, current weather.
- **Calendars:** this month plus the next two, with dots for events (blue) and birthdays or anniversaries (pink).
- **Coming up:** the next 60 days of events, holidays, birthdays and anniversaries.
- **Rotating panel, every 20 s:** 6-day weather, Home (indoor temperature, who's home, power, door locks, NAS, outside), open tasks, homelab (containers, Uptime Kuma monitors, last backup, server storage, NAS).
- **Always-on care:** the layout drifts a few pixels every 3 minutes against burn-in; data refreshes every 5 minutes; the page reloads nightly at 03:30.

## How it works

```
idle_kiosk.py (Chrome kiosk after 2 idle min) ──> http://127.0.0.1:8765/  ──> web/index.html
                                   └── /api/dashboard.json  <── server.py (refresh every 5 min)
```

`server.py` (Python 3, stdlib plus `icalendar` and `recurring-ical-events` in `.venv`) aggregates:

| Source | How |
|---|---|
| US holidays | Google's public holiday iCal |
| Personal calendar | private iCal URL from 1Password `op://Agents/Google Calendar iCal (personal)/credential`; until that item exists, `data/events-snapshot.json` |
| Birthdays, anniversaries | `data/annual.json` (yearly; edit by hand) |
| Home | Home Assistant REST, token `op://Agents/HA agent token/credential` |
| Tasks | tasks.markcheli.com, key `op://Agents/Tasks API key/credential` |
| Homelab | Uptime Kuma public status page; `ssh 83rr-poweredge` every 30 min for containers, last backup, `/storage` use |
| Weather | Open-Meteo, fetched by the page itself (no key) |

Secrets are read with the read-only 1Password service account (token in the login Keychain item `OP_SERVICE_ACCOUNT_TOKEN`), kept in memory, never logged. Every source fails soft; failures show in the footer.

`data/` is git-ignored because it holds personal names and dates.

## Running

```bash
cd ~/repos/ambient-display && .venv/bin/python server.py        # foreground
open http://127.0.0.1:8765/                                      # preview
open "http://127.0.0.1:8765/?slide=3"                           # preview a rotating slide
```

As login items: `./install.sh` loads `launchd/com.markcheli.ambient-display.plist` (server) and `launchd/com.markcheli.ambient-kiosk.plist` (idle watcher), both RunAtLoad and KeepAlive, logs in `~/Library/Logs/ambient-display/`. `./install.sh --uninstall` removes them. Change the idle delay with `AMBIENT_IDLE_MINUTES` in the kiosk plist.

## Going live on the personal calendar

Copy "Secret address in iCal format" from Google Calendar → Settings → Mark's Personal Calendar → Integrate calendar, then on the Mac mini:

```bash
~/.local/bin/op-item-store.sh "Google Calendar iCal (personal)"
```

Restart the server; the footer stops mentioning the snapshot.

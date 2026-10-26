# ambient-display

Full-screen "home display" for the Mac mini (Marks-Mac-Mini), shown full-screen whenever the Mac has been idle for 2 minutes, like a screen saver. Replaces the old DAKboard.

Why not a real screen saver: the WebViewScreenSaver Homebrew cask was disabled on 2026-10-12 because it fails Gatekeeper, and bypassing Gatekeeper is off the table. `idle_kiosk.py` watches the HID idle time and opens the page in a separate-profile Chrome window in kiosk mode, then closes it on the first keyboard or mouse input.

![Calendar](docs/slide-calendar.png)
![Temperature](docs/slide-temperature.png)
![To do](docs/slide-tasks.png)

## What it shows

A slideshow. Slides, their order and timing live in `config/slides.json`; edits are picked up within a minute, no restart.

| Slide (`id`) | Type | Source | What's on it |
|---|---|---|---|
| `calendar` | `calendar` | `calendar` | Big date and clock, month progress, this month plus the next two, coming-up list (events, holidays, birthdays, anniversaries), 6-day weather |
| `temperature` | `ha-history` | `ha_history` | 24 h line chart of 4 room sensors, the outdoor station and two mini-splits (same set as HA's Monitoring → Temperature view), night shaded; "now" column with each sensor's 24 h low and high |
| `tasks` | `tasks` | `tasks` | Open tasks, Personal and Professional side by side, with days open and push-forward count |
| `status` | `status` | `status` | Home Assistant tiles and homelab health. **Disabled**; set `"enabled": true` to add it |

Always-on care: the stage drifts a few pixels every 3 minutes against burn-in, slides cross-fade, and the page reloads nightly at 03:30.

## How it works

```
idle_kiosk.py (Chrome kiosk after 2 idle min) ──> http://127.0.0.1:8765/  (web/index.html: slideshow engine)
                                                     ├── /api/config          config/slides.json
                                                     ├── /api/slide/<id>      server.py SOURCES[slide.source](slide.options), cached
                                                     └── slides/<type>.js     one file per slide look
probe-homelab.sh (every 15 min) ──> ~/Library/Caches/ambient-display/homelab.txt ──> status source
```

`server.py` (Python 3, stdlib plus `icalendar`, `recurring-ical-events`, `websocket-client` in `.venv`) has one function per data source in `SOURCES`, each with a cache TTL. A background thread keeps every enabled slide's data warm so slide changes never wait.

| Source | Gets data from |
|---|---|
| `calendar` | Google public US-holiday iCal; personal calendar's private iCal (1Password `Google Calendar iCal (personal)`, read by item ID); yearly birthdays/anniversaries in `data/annual.json`; calendar titles like "Dad's Birthday" become birthdays and merge |
| `ha_history` | Home Assistant REST `/api/history/period`, bucketed (default 10 min), `sun.sun` for night shading. Options: `hours`, `bucketMinutes`, `unit`, `nightShading`, `series: [{entity, attribute?, label}]` |
| `tasks` | tasks.markcheli.com `/api/cycles/current` (personal, professional), key `op://Agents/Tasks API key/credential` |
| `status` | Home Assistant `/api/states`, Uptime Kuma public status page, and the probe file (containers, last backup, `/storage`) |
| weather | Open-Meteo, fetched by the page itself (no key) |

Secrets come from the read-only 1Password service account (token in the login Keychain item `OP_SERVICE_ACCOUNT_TOKEN`), stay in memory and are never logged. A failing source only blanks its own slide.

**Why the probe is separate:** macOS Local Network privacy blocks LAN connections from processes the launchd-run Python spawns ("No route to host"), while `ssh` started by launchd directly is allowed. So `probe-homelab.sh` runs as its own LaunchAgent.

## Changing the slideshow

- **Reorder, retime, hide:** edit `config/slides.json` (`seconds`, `enabled`, order of the array). Takes effect within a minute.
- **Another Home Assistant chart:** copy the `temperature` entry, give it a new `id`, `title`, and `options.series` (any numeric entities; `attribute` for things like `current_temperature`). Up to 8 series; colors come from the validated palette in order.
- **A new kind of slide:** add `web/slides/<type>.js` exporting `render(el, data, slide)` (return `{ tick }` for a per-second update), and if it needs new data, add a function to `SOURCES` in `server.py` and restart the server (`launchctl kickstart -k gui/$(id -u)/com.markcheli.ambient-display`).
- **Preview one slide:** `http://127.0.0.1:8765/?slide=<id>` (no fade). Render it headless at the monitor's size with Chrome `--headless=new --window-size=2560,1440 --screenshot=out.png`.

- **Check the real screen:** `.venv/bin/python check_kiosk.py` opens the kiosk window (if it isn't up), reads the slideshow state and any JavaScript errors through Chrome's local debugging port (127.0.0.1:9223), and closes it again. Run `node --check` on changed `.js` files first; a syntax error blanks the whole display.

`data/` is git-ignored because it holds personal names and dates.

## Running

```bash
cd ~/repos/ambient-display && .venv/bin/python server.py        # foreground
open http://127.0.0.1:8765/                                      # preview
open "http://127.0.0.1:8765/?slide=3"                           # preview a rotating slide
```

As login items: `./install.sh` loads `launchd/com.markcheli.ambient-display.plist` (server), `launchd/com.markcheli.ambient-kiosk.plist` (idle watcher) and `launchd/com.markcheli.ambient-probe.plist` (homelab probe, every 15 min), logs in `~/Library/Logs/ambient-display/`. `./install.sh --uninstall` removes them. Change the idle delay with `AMBIENT_IDLE_MINUTES` in the kiosk plist.

## Going live on the personal calendar

Copy "Secret address in iCal format" from Google Calendar → Settings → Mark's Personal Calendar → Integrate calendar, then on the Mac mini:

```bash
~/.local/bin/op-item-store.sh "Google Calendar iCal (personal)"
```

Restart the server; the footer stops mentioning the snapshot.

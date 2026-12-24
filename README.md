# ambient-display

Full-screen "home display" for the Mac mini (Marks-Mac-Mini), shown full-screen whenever the Mac has been idle for 2 minutes, like a screen saver. Replaces the old DAKboard.

Why not a real screen saver: the WebViewScreenSaver Homebrew cask was disabled on 2026-10-12 because it fails Gatekeeper, and bypassing Gatekeeper is off the table. `idle_kiosk.py` watches the HID idle time and opens the page in a separate-profile Chrome window in kiosk mode, then closes it on the first keyboard or mouse input.

**Chrome is started through `open` (LaunchServices), not as a child process.** macOS Local Network privacy charges a process's LAN connections to its *responsible process*. Started directly by `idle_kiosk.py`, the kiosk Chrome's LAN traffic was charged to the launchd-run Homebrew Python, and that Python's permission is lost every time `brew upgrade` replaces its binary: on 2026-12-09 (python@3.15 3.15.2 → 3.15.3) the Cluster 3D slide went to "Control page unreachable" because Chrome could no longer reach `server.ops.markcheli.com` (192.168.1.179). With `open -n -a "Google Chrome" --args …` Chrome is its own responsible process and uses Chrome's own Local Network permission. `open` returns at once, so the watcher then finds the kiosk's main process with `pgrep` (the Chrome binary with the kiosk profile, no `--type=`) and uses that PID for the `caffeinate -d -w` display-sleep assertion, the "still running?" check and closing it; if the PID can't be found it logs that, keeps looking, and the profile-wide `pkill` cleanup still closes the window.

![Calendar](docs/slide-calendar.png)
![Temperature](docs/slide-temperature.png)
![To do](docs/slide-tasks.png)
![Around the house](docs/slide-presence.png)
![Server](docs/slide-server.png)
![Cluster map](docs/screenshots/servermap-memory.png)
![Cluster 3D](docs/screenshots/control3d-embed.png)

More: [Cluster map, Health mode](docs/screenshots/servermap-health.png), [Since deploy mode](docs/screenshots/servermap-deploy.png) (sample data). Cluster 3D is the control page's kiosk view, live, taken from the real display on 2026-12-09 (the blue ripple going out from Uptime Kuma, the namespace shown); [the card it shows when the control page can't be reached](docs/screenshots/control3d-unreachable.png).

## What it shows

A slideshow. Slides, their order and timing live in `config/slides.json`; edits are picked up within a minute, no restart.

| Slide (`id`) | Type | Source | What's on it |
|---|---|---|---|
| `calendar` | `calendar` | `calendar` | Big date and clock, month progress, this month plus the next two, coming-up list (events, holidays, birthdays, anniversaries), 6-day weather |
| `temperature` | `ha-history` | `ha_history` | 24 h line chart of 4 room sensors, the outdoor station and two mini-splits (same set as HA's Monitoring → Temperature view), night shaded; "now" column with each sensor's 24 h low and high |
| `tasks` | `tasks` | `tasks` | Open tasks in four quadrants: Personal and Professional across, Mark's own list ("Mine") above the agents' list. Days open and push-forward count per item; agent items show their status (in progress, blocked). A full quadrant ends in "+ N more", an empty one says "Nothing open". Option `maxPerQuadrant` (default 8) |
| `quote` | `quote` | `quote` | Quote of the day from ZenQuotes (same source as the daily report), large serif type |
| `onthisday` | `onthisday` | `onthisday` | One of Wikipedia's curated "On this day" events for today, a different one each time round: year, how many years ago, the event, its article's summary and picture |
| `knowledge` | `knowledge` | `knowledge` | The knowledge app's ambient page (knowledge.markcheli.com/ambient, a 3D graph of Mark's notes drifting through space) full screen in an iframe that stays alive between rotations. 90 s by default (`seconds`). Not private: in privacy mode the graph stays and only its text preview cards go (see below). Skipped quietly while the 1Password item "Ambient Knowledge Key" doesn't exist |
| `presence` | `ha-timeline` | `ha_timeline` | 12 h timeline of the 3 door locks, 5 motion sensors and 6 room-occupancy sensors (same set as HA's Monitoring → History view), night shaded, current state and activity count per row |
| `money` | `money` | `money` | Tallied: this month's running spending total against last month's, and last week's recap (spent vs 4-week average, top categories, largest purchases). Spending only: net worth and income are dropped server-side |
| `server` | `server` | `server` | 83rr-poweredge from Prometheus: CPU, memory, containers, network, 3 h load average (1/5/15 min) and network charts at 1-minute resolution, disks, busiest containers (a calmer take on Grafana's Infrastructure Overview) |
| `servermap` | `servermap` | `servermap` | The 83rr control page's Map tab for the wall: one hexagon per pod, grouped by namespace in its honeycomb, cycling every `modeSeconds` (6) through its colour modes (Memory, CPU, Network, Health, Restarts, Since deploy) with the fills cross-fading (Restarts leaves out the restart a node reboot caused). Big mode name, explanation and heat legend; side list of the top pods for the mode, the top one outlined in white. `?mode=<key>` pins a mode. **Disabled** since 1.4.1 (Cluster 3D won); the code stays, set `"enabled": true` on it in `config/slides.json` to bring it back |
| `server3d` | `control3d` | `control3d` | **Cluster 3D: the 83rr control page's kiosk view** (`https://server.ops.markcheli.com/?view=3d&kiosk=1`, `options.url`) full screen in an iframe, so the 3D cluster map is written once, in MCheli/83rr-control (`frontend/components/ClusterMap3D.vue`), and looks the same here as on the server page: columns per pod (height = memory), the auto tour with its info panel, the blue highlight and one-shot ripple on the namespace being shown, rings, beams, ◆ alerts, and the kiosk's colour-mode cycle. The frame is kept alive between showings (like the knowledge frame), so the tour carries on from where it was; the page is told `{type: "visible"}` as the slide comes and goes and stops drawing and polling while off screen. Privacy mode: `privacy=1` on the address and `{type: "privacy"}` messages after that; the page then shows only how many alerts each namespace has, no titles or triage notes. If the control page doesn't answer (a no-cors probe of its `/api/map` every 20 s, 8 s timeout), the frame is hidden and a plain "Control page unreachable" card shows; when it answers again the frame reloads. The display's own Chrome reaches the LAN, unlike `server.py`, as long as it is started through `open` (1.6.2; see the top of this README). The control page sends no `X-Frame-Options`/`frame-ancestors`, so framing needs nothing there. Until 1.6.0 this slide was a copy of the 3D code (`web/slides/server3d.js` and three.js vendored here), retired. The cluster slide in rotation |
| `status` | `status` | `status` | Home Assistant tiles and homelab health. **Disabled**; set `"enabled": true` to add it |

**Space skips to the next slide** without closing the display: the page posts each Space to `/api/key`, and `idle_kiosk.py` ignores input that lines up with the last reported Space. Any other key, the mouse, or a Space typed into another app still closes it.

**It wins the screen back.** An app that comes to the front on its own, with no keyboard or mouse input (the Claude desktop app relaunching after an auto-update, a Terminal window, a tab a script opens), would otherwise cover the display until somebody touched the Mac. While it's up, `idle_kiosk.py` asks the page over the debugging port whether it's visible (falling back to "is the kiosk the frontmost app?" if the port doesn't answer). After 3 polls in a row hidden, it relaunches the kiosk on top and logs `display covered by <app> without any input`. If the display keeps getting covered, it waits 30 s, 1, 2, 5, then 10 min between relaunches until the next real input. A locked screen doesn't count as covered.

## Menu bar icon and privacy mode

`menubar.py` puts a small monitor icon in the Mac's menu bar (outline when idle, filled while the display is up, crossed out when the server or the idle watcher isn't running). Its menu shows the version (`VERSION` plus the git commit the checkout is on), how long the server has been up, whether the display is on screen and which slide it's showing, when it was last shown and how many slides are in rotation. Two controls:

- **Start display now** opens the display without waiting for the idle timer. Like the idle start, the next keyboard or mouse input closes it (after a 4 s grace, so the click itself doesn't).
- **Privacy mode** is one switch for the whole house: the toggle `input_boolean.privacy_mode` in Home Assistant (`"privacyEntity"` in `config/slides.json`, so the wall server follows the same one). This menu item, the button beside the microphone on the Room Control dashboard and any automation flip the same toggle; the house transcriber stops listening while it's on; Home Assistant turns it off at 4 AM. While it's on, every slide marked `"private": true` in `config/slides.json` (today: To do and Spending) is out of the slideshow. The server reads the toggle every 3 s, drops those slides from `/api/config`, refuses their data and stops fetching it, and a slide already on screen is replaced within about 8 s. If Home Assistant doesn't answer, the last answer holds for 5 minutes (`HOUSE_STALE_S`), then the private slides stay hidden until it does, and they are hidden from a server start until its first answer. `POST /api/privacy` is what the menu uses; the wall server refuses it, because its page has no login. `AMBIENT_PRIVACY_ENTITY=` (set but empty) follows no toggle and uses the local `state.json` instead, for previews. Mark another slide private to hide it too. The Knowledge slide is the one slide that stays on but shows less: `/api/config` carries `_privacy`, the page keeps it on `<html data-privacy>` and fires an `ambient-privacy` event when it changes (`privacyOn()` / `onPrivacy()` in `web/lib.js`), and the slide passes it to the knowledge page (`&privacy=1` in the iframe's URL fragment, then `postMessage({type: "privacy", value})` on changes, no reload), which then draws the graph and titles without the preview text cards.

The three processes share a little state as files in `~/Library/Application Support/ambient-display/` (`state.json` for a local privacy mode when no Home Assistant toggle is followed, `kiosk.json` for what the idle watcher is doing, `show-now` for a start request), so each keeps working when another is down; see `ambient_state.py`. The menu reads the server's `GET /api/status`. Icons are drawn by `menubar/make_icons.py`.

Bump `VERSION` when a change is worth noticing on the menu.

Always-on care: the stage drifts a few pixels every 3 minutes against burn-in, slides cross-fade, and the page reloads nightly at 03:30.

## How it works

```
idle_kiosk.py (Chrome kiosk after 2 idle min) ──> http://127.0.0.1:8765/  (web/index.html: slideshow engine)
                                                     ├── /api/config          config/slides.json
                                                     ├── /api/slide/<id>      server.py SOURCES[slide.source](slide.options), cached
                                                     └── slides/<type>.js     one file per slide look
probe-homelab.sh (every 15 min) ──> ~/Library/Caches/ambient-display/homelab.txt ──> status source
probe-metrics.sh (every minute) ──> ~/Library/Caches/ambient-display/metrics/*.json ──> server source
  └─ probe-map.sh (twice a minute) ──> metrics/control-*.json ──> servermap source
```

`server.py` (Python 3, stdlib plus `icalendar`, `recurring-ical-events`, `websocket-client` in `.venv`, pinned in `pyproject.toml` and locked in `uv.lock`) has one function per data source in `SOURCES`, each with a cache TTL. A background thread keeps every enabled slide's data warm so slide changes never wait (a pass every 15 s refetches whatever is past its TTL, so data on screen is at most TTL + 15 s old; To do uses 30 s, so an item an agent adds shows within 45 s).

| Source | Gets data from |
|---|---|
| `calendar` | Google public US-holiday iCal; personal calendar's private iCal (1Password `Google Calendar iCal (personal)`, read by item ID); yearly birthdays/anniversaries in `data/annual.json`; calendar titles like "Dad's Birthday" become birthdays and merge |
| `ha_history` | Home Assistant REST `/api/history/period`, bucketed (default 10 min), `sun.sun` for night shading. Options: `hours`, `bucketMinutes`, `unit`, `nightShading`, `series: [{entity, attribute?, label}]` |
| `tasks` | tasks.markcheli.com `/api/cycles/current?category=…&owner=all` (personal, professional), key `op://Agents/Tasks API key/credential`. Open tasks are split by `owner` (`human` → Mine, `agent` → Agents; no owner = Mine) and any with `status` `done` are dropped; an API that ignores `owner=all` just leaves the agent quadrants empty. The parameter lives in `TASKS_QUERY` in `server.py` |
| `quote` | zenquotes.io `/api/today` (free, no key, credit shown), cached for the day; built-in list if it's down |
| `onthisday` | Wikipedia REST `/feed/onthisday/selected/MM/DD` (no key), cached for the day; the main article per event is the linked one whose summary mentions the date |
| `ha_timeline` | Home Assistant `/api/history/period`, merged into state spans per entity. Options: `hours`, `nightShading`, `groups: [{label, activeLabel, words?, rows: [{entity, label}]}]`; colored = on / unlocked / home |
| `money` | money.markcheli.com `/api/v1/recap/month-pace` and `/recap/weekly`, read-only key "ambient-display" (`op://Agents/Tallied API key/credential`) |
| `server` | Prometheus query results left by `probe-metrics.sh` (login: Keychain item `ambient-display-prometheus`, a copy of 1Password Agents/"PowerEdge Basic Auth"; re-copy with `./install.sh --prometheus-login`) |
| `servermap` | The 83rr control page's read-only JSON on the LAN (no login): `/api/map` (the Map tab's data), plus `/api/alerts` and `/api/alerts/incidents?days=1` (alerts joined with their recovery and triage note, control page 83rr-control #19) for each namespace's alerts in the last 24 h: those whose text names the namespace, one of its apps or workloads as a whole word. The incidents file is used only while it's under 10 min old; otherwise the raw alerts are counted and listed. `probe-map.sh`, started by `probe-metrics.sh`, fetches it twice a minute from `https://server.ops.markcheli.com` (the NodePort `http://192.168.1.179:30220` if that fails) into `metrics/control-*.json`; `map_payload()` in `server.py` cuts it down to health and the numbers per pod (no images, links or specs). A failed probe keeps the last good files: the slide shows them marked stale once they're over 150 s old. The flat Cluster map slide uses it (Cluster 3D is the control page itself); `?fixture=1` gives clearly fake sample data (38 namespaces, every state) |
| `control3d` | No fetch: just the control page's kiosk address (`options.url`, default `CONTROL3D_URL` in `server.py`). The display's Chrome loads it in an iframe; no login, LAN only |
| `knowledge` | No fetch: just the iframe address `https://knowledge.markcheli.com/ambient#key=…` with the key from `op://Agents/Ambient Knowledge Key/credential` in the URL **fragment** (never a query string: a fragment is never sent to any server; the page reads it, keeps it in sessionStorage and sends it as an `X-API-Key` header). The address only ever travels from this server to the page over 127.0.0.1. While the item doesn't exist the slide is left out of `/api/config` (`REQUIRES` in `server.py`), one line is logged, and nothing shows on screen. **The knowledge server must allow framing from the display page's origin, `http://127.0.0.1:8765`**: today it sends `X-Frame-Options: DENY` and a CSP with `frame-ancestors 'none'` for `/ambient`, so it needs `KNOWLEDGE_AMBIENT_FRAME_ANCESTORS=http://127.0.0.1:8765` (CSP `frame-ancestors http://127.0.0.1:8765`) and the `X-Frame-Options` header left off `/ambient`; until then the frame shows Chrome's "refused to connect" page |
| `status` | Home Assistant `/api/states`, Uptime Kuma public status page, and the probe file (containers, last backup, `/storage`) |
| weather | Open-Meteo, fetched by the page itself (no key) |

Secrets come from the read-only 1Password service account (token in the login Keychain item `OP_SERVICE_ACCOUNT_TOKEN`), stay in memory and are never logged. A failing source only blanks its own slide.

**Why the probes are separate:** the Mac mini is on the home LAN, but macOS Local Network privacy refuses LAN connections (anything resolving to 192.168.x, including `*.ops.markcheli.com`) from the launchd-run Homebrew Python and anything it spawns ("No route to host"), even with both "Python" entries switched on in Settings → Privacy & Security → Local Network (tested 2026-10-30 with three different Pythons). Apple-signed tools started by launchd itself (`/usr/bin/ssh`, `/usr/bin/curl`) are exempt. So LAN fetches run in their own LaunchAgents (`probe-homelab.sh`, `probe-metrics.sh` and the `probe-map.sh` it starts) and leave files for the server; everything reached through Cloudflare (Home Assistant, tasks, Tallied) is fetched by the server directly.

## Changing the slideshow

- **Reorder, retime, hide:** edit `config/slides.json` (`seconds`, `enabled`, order of the array). Takes effect within a minute.
- **Another Home Assistant chart:** copy the `temperature` entry, give it a new `id`, `title`, and `options.series` (any numeric entities; `attribute` for things like `current_temperature`). Up to 8 series; colors come from the validated palette in order.
- **A new kind of slide:** add `web/slides/<type>.js` exporting `render(el, data, slide)` (return `{ tick }` for a per-second update), and if it needs new data, add a function to `SOURCES` in `server.py` and restart the server (`launchctl kickstart -k gui/$(id -u)/com.markcheli.ambient-display`). A slide that needs a secret that may not exist yet goes in `REQUIRES` so it skips itself instead of showing an error.
- **Something that should stay alive between showings** (the knowledge iframe): the engine builds a fresh layer per showing and removes the old one, and moving an iframe reloads it, so keep the element beside the layers in `#stage` (`el.parentElement`) and show or hide it with the layer; `web/slides/knowledge.js` shows how.
- **Preview one slide:** `http://127.0.0.1:8765/?slide=<id>` (no fade). Render it headless at the monitor's size with Chrome `--headless=new --window-size=2560,1440 --screenshot=out.png`.
- **Preview with sample data:** add `&fixture=1` (`http://127.0.0.1:8765/?slide=tasks&fixture=1`). The server answers from `FIXTURES` in `server.py` instead of the real source: clearly fake "Sample: …" items covering every state (short list, agent statuses, an overflowing list, an empty quadrant), with the subtitle "Sample data". To do and the two cluster slides have fixtures. Use this, never the live slide, for any screenshot of To do. Privacy mode still hides the slide, fixture or not.

- **Check the real screen:** `.venv/bin/python check_kiosk.py` opens the kiosk window (if it isn't up), reads the slideshow state and any JavaScript errors through Chrome's local debugging port (127.0.0.1:9223), and closes it again. Run `node --check` on changed `.js` files first; a syntax error blanks the whole display.

`data/` is git-ignored because it holds personal names and dates.

## Running

Setup is one command: `make setup` (= `uv sync --frozen`, needs `brew install uv`) builds `.venv` from `uv.lock` with Homebrew's python@3.15 (`.python-version`; `pyproject.toml` prefers the system Python), and `./install.sh` runs the same sync before loading the login items. Change a dependency in `pyproject.toml`, then `make lock` and commit `uv.lock`. `make test` runs the tests, `make run` the server in the foreground.

```bash
cd ~/repos/ambient-display && .venv/bin/python server.py        # foreground
open http://127.0.0.1:8765/                                      # preview
open "http://127.0.0.1:8765/?slide=3"                           # preview a rotating slide
.venv/bin/python -m unittest discover -s tests                   # idle watcher (fake clock, nothing opens), privacy and status, To do, Knowledge and cluster-map sources (plus the node tests for the slides)
```

As login items: `./install.sh` loads `launchd/com.markcheli.ambient-display.plist` (server), `launchd/com.markcheli.ambient-kiosk.plist` (idle watcher), `launchd/com.markcheli.ambient-menubar.plist` (menu bar icon), `launchd/com.markcheli.ambient-probe.plist` (homelab probe, every 15 min) and `launchd/com.markcheli.ambient-metrics.plist` (Prometheus, every minute), logs in `~/Library/Logs/ambient-display/`. `./install.sh --uninstall` removes them. Change the idle delay with `AMBIENT_IDLE_MINUTES` in the kiosk plist.

## Going live on the personal calendar

Copy "Secret address in iCal format" from Google Calendar → Settings → Mark's Personal Calendar → Integrate calendar, then on the Mac mini:

```bash
~/.local/bin/op-item-store.sh "Google Calendar iCal (personal)"
```

Restart the server; the footer stops mentioning the snapshot.

## Wall server (wall.ops.markcheli.com)

Since 1.7.0 the same `server.py` and `web/` also run on the house server (R630, k3s), so a wall screen (a Raspberry Pi touchscreen) can open **https://wall.ops.markcheli.com** from anywhere on the home network. It's a proof of concept; the Mac mini doesn't use any of it.

- **What's on it:** `config/wall.json`, which names `slides.json` as its `base` and lists the slides to `keep`, so the options are written once. Since 1.8.0 that is every slide the Mac shows (Mark's experiment, 2026-12-24); Cluster map and Home & homelab are off on both. **The page has no login**: anyone on the home network who opens the address can read all of it, To do and Spending included. Privacy mode works as on the Mac (those two leave the slideshow and answer 403, Knowledge drops its text), and follows the same Home Assistant toggle, which the tap on the wall leads to (Room Control, beside the microphone). `/api/slide/<an id not in keep>` is 404. Take an id out of `keep` to take a slide off the wall.
- **Knowledge without its key:** the page has no login, so no secret may reach it, and on the Mac this slide's address carries one. With `AMBIENT_KNOWLEDGE_PROXY` set (the knowledge app's in-cluster address), the slide opens this server's own `/ambient`: `knowledge_proxy()` fetches the page, its files and its three data calls from the app and adds the key itself. The queries are fixed in `KNOWLEDGE_PATHS`, `/api/me` is cut down to the flight mode, and every other path is refused.
- **Settings, all opt-in by environment variable** (unset = the Mac's behaviour, tested in `tests/test_wall_server.py`): `AMBIENT_HOST` (default `127.0.0.1`), `AMBIENT_PORT`, `AMBIENT_CONFIG` (default `config/slides.json`), `AMBIENT_ALLOWED_HOSTS` (extra `Host` names; their `http://`/`https://` origins may POST), `AMBIENT_SECRET_<NAME>` (a secret's value, used before `op`: `AMBIENT_SECRET_HA`, `AMBIENT_SECRET_ICS_PERSONAL`, `AMBIENT_SECRET_TASKS`, `AMBIENT_SECRET_TALLIED`, `AMBIENT_SECRET_KNOWLEDGE`), `AMBIENT_PROMETHEUS_URL`, `AMBIENT_KNOWLEDGE_PROXY`, `AMBIENT_PRIVACY_ENTITY`, `AMBIENT_COMMIT` (the menu's commit, set by the image). Without `op` (Linux) a secret is just missing: the server never runs `security` or `op` there.
- **Server slide:** with `AMBIENT_PROMETHEUS_URL` set the server asks Prometheus itself (in the cluster, no login: `http://prometheus.prometheus.svc.cluster.local:9090`) the same queries `probe-metrics.sh` runs; `prometheus_queries()` reads them out of that script, so the list stays in one place. A failed query keeps its last good answer.
- **Calendar:** holidays and the personal calendar (secret from 1Password through External Secrets). `data/annual.json` (birthdays) isn't in git and isn't in the image, so the wall shows no birthdays or anniversaries; the slide works without it.
- **Image:** `Dockerfile` (Debian trixie slim with uv's CPython 3.15.3, user 10001, no git/op), published by `.github/workflows/image.yml` to `ghcr.io/mcheli/ambient-display` (`:latest` and the short sha) on every push to main after the tests and a smoke test pass, and rebuilt weekly. Pull requests build and smoke-test it without pushing.
- **Deploy:** MCheli/homelab-k8s `apps/ambient-wall` (namespace, Deployment, NodePort 30125, NetworkPolicy, ExternalSecret `ambient-wall-secrets` from the 1Password Agents items "HA agent token", "Google Calendar iCal (personal)", "Tasks API key", "Tallied API key" and "Ambient Knowledge Key"), Argo CD Application + Image Updater following `:latest`, and the LAN-only `wall.ops.markcheli.com` vhost in `apps/edge`. A merge here is live on the wall within a few minutes.
- **Roll back:** the Mac is unaffected either way. To take the wall back a version, pin the previous digest in the Argo CD Application (or revert the commit here and let the image rebuild); to take it down, scale `ambient-wall` to 0 or remove `argocd/applications/ambient-wall.yaml`.

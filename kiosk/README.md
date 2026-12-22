# Wall kiosk (prototype, not used by the Mac mini)

`extension/` turns plain Chromium into the wall screen: two tabs stay open, the slideshow in front and Home
Assistant warm behind it. A tap brings Home Assistant forward, two quiet minutes (or "Show display") bring the
slides back. A page that can't load becomes a local clock page that retries; a page that stops answering is
replaced by the 30-second watchdog. Addresses are in `extension/config.js` and `manifest.json` (test values now).

Why an extension: Home Assistant refuses to be framed (`X-Frame-Options: SAMEORIGIN`), and the slideshow page
can't see touches on another site, so neither page can do this alone.

`lab/` is how it was tested on 2026-12-22 in Chromium on a virtual 1024x600 screen against a real Home Assistant
2026.12.3 container, with made-up slide data: `fake_server.py` (slides), `flow.cjs` (boot, tap, quiet return, back
button, server down and back, kill and restart), `freeze.cjs` (watchdog), `shots.cjs` (layout at each size).
Start Chromium with `--password-store=basic`: it then never asks for the desktop keyring.
Not tested yet: a real Pi, its GPU, touch panel, or the screen's power control.

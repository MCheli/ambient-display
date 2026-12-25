# Wall screen for a Raspberry Pi 5 with a touchscreen

The slideshow from the house server (`https://wall.ops.markcheli.com`, this repo's own server) in full screen. A tap
opens Home Assistant, two quiet minutes or the "Show display" button bring the slides back. Runs on plain Raspberry Pi
OS with the desktop and automatic sign-in; the Mac mini doesn't use any of this.

## Install, undo

    sudo git clone https://github.com/MCheli/ambient-display /opt/wall-kiosk
    sudo /opt/wall-kiosk/kiosk/pi/install.sh <desktop user>     # then restart the Pi
    sudo /opt/wall-kiosk/kiosk/pi/uninstall.sh                  # back to the normal desktop

Home Assistant needs one sign-in, once, with a user that isn't an admin; the browser's own profile keeps it. The Pi goes
straight to Home Assistant's address at home, so that part works without the internet.

## What runs

| Unit | Runs as | Does |
|---|---|---|
| `wall-browser.service` | desktop user | Chromium in full screen with `extension/`, started again whenever it ends |
| `wall-watch.timer` | desktop user | every minute: logs memory, restarts the browser if it grows too big, opens too many files, stops answering or stops drawing |
| `wall-nightly.timer` | root | 4 AM: system updates, newest `main` of this repo, then a restart of the whole Pi. Not when the Pi started under 30 minutes ago or its clock isn't synchronised (`pi/due.sh`): without a clock battery, the clock correction after a power cut would otherwise fire it at once |
| `wall-check.timer` | root | 2 min after a start: keeps last night's code only if the screen works, otherwise goes back |
| watchdog | systemd | the Pi's hardware watchdog restarts it if the whole system hangs |

Logs: `python3 /opt/wall-kiosk/kiosk/pi/watch.py --report` (memory so far), `/var/lib/wall-kiosk/nightly.log`
(updates), `journalctl --user -u wall-browser`. The nightly job by hand, now: `sudo touch /run/wall-kiosk-nightly-now &&
sudo systemctl start wall-nightly` (without the file it still checks `due.sh`). Limits: `~/.config/wall-kiosk.env` (see `pi/watch.py`).

A system update that breaks the start, or a power cut in the middle of one, is not undone by itself: that needs the
two-copy image (AI Context note "Pi wall displays plan"), parked for now.

## The extension

`extension/` keeps two tabs open, the slideshow in front and Home Assistant warm behind it. It is an extension because
Home Assistant refuses to be framed (`X-Frame-Options: SAMEORIGIN`) and the slideshow page can't see touches on
another site. A page that can't load becomes a local clock page that retries; a page that stops answering or
stops drawing is replaced within a minute, and one stuck loading for 75 seconds or more becomes the clock page too. Addresses and the quiet time are in `extension/config.js` (and `manifest.json`).

`lab/` tests it in Chromium on a virtual screen against a Home Assistant container and made-up slides: `flow.cjs`
(start, tap, quiet return, button, server down and back, kill and restart), `freeze.cjs` (a frozen page) and `stuck.cjs`
(a server that takes the connection and stays silent; it writes STOP or CONT to `lab/hang`, for you to send to the slides
server as a signal). `frozen.cjs` stops the browser's graphics process, so pages run on without drawing; it needs
`--privileged` and a copy of `pi/watch.py` for the test addresses as `lab/watch_test.py`. `fds.cjs` counts the open files
of the pages over 48 slide changes (steady is right). Give the container real shared memory (`docker run --shm-size=1g`), or pages fail with ERR_INSUFFICIENT_RESOURCES.

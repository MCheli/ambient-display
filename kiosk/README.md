# Wall screen for a Raspberry Pi 5 with a touchscreen

The slideshow from the house server (`https://wall.ops.markcheli.com`, this repo's own server) in full screen. A tap
opens Home Assistant, two quiet minutes or the "Show display" button bring the slides back. Runs on plain Raspberry Pi
OS with the desktop and automatic sign-in; the Mac mini doesn't use any of this.

## Install, undo

    sudo git clone https://github.com/MCheli/ambient-display /opt/wall-kiosk
    sudo /opt/wall-kiosk/kiosk/pi/install.sh <desktop user>     # then restart the Pi
    sudo /opt/wall-kiosk/kiosk/pi/uninstall.sh                  # back to the normal desktop

## A further screen

A fresh memory card, written on a wall screen that already works (its card slot is free; it starts from its SSD).

**Mark:** put the card (16 GB or more; everything on it is erased) in the working screen's slot. Later, with the new
screen switched off, move the card over and switch it on. Within about 15 minutes it shows the slides. Then the one
Home Assistant sign-in below, with a USB keyboard.

**Us, over ssh on the working screen:**

    sudo /opt/wall-kiosk/kiosk/pi/new-card.sh /dev/mmcblk0 kitchen         # shows what would be erased, changes nothing
    sudo /opt/wall-kiosk/kiosk/pi/new-card.sh --yes /dev/mmcblk0 kitchen   # erases and writes the card

`pi/new-card.sh` refuses anything but a whole memory card or USB disk of 8 GB or more that this system doesn't run
from. It takes the current "Raspberry Pi OS (64-bit)" for the Pi 5 from Raspberry Pi's own list (the one Raspberry Pi
Imager uses), downloads it to `/var/cache/wall-kiosk`, writes it and reads the card back against the list's checksum.
Then it presets the card. cloud-init does the system part at the first start (`user-data` on the card: name
`wall-kitchen`, user mcheli with this screen's ssh keys, no password, sudo without one, ssh with keys only, US
settings). This screen's Wi-Fi profile goes straight onto the card's system partition, root only, never onto the FAT
partition. The card also gets the note that makes userconf-pi sign in by itself and drop the first-start wizard, a copy
of this screen's checkout in `/opt/wall-kiosk` (origin still GitHub), and `wall-first-start.service`. At the first
start, `pi/first-start.sh` waits for cloud-init and the network, runs `install.sh mcheli` and restarts into the wall
screen. After a failure or a power cut it tries again a minute later or at the next start. Its log is
`/var/log/wall-first-start.log`. `new-card.sh --image` shows which image it would take, `--user-data kitchen` what
cloud-init would get.

On a newer system than the first screen's bookworm, `install.sh` itself sees to the automatic sign-in, no wizard and no
screen blanking. Tried on an emulated Pi (qemu, see the pull request "Wall screen: prepare a memory card for a further
screen"); not yet on a real Pi: the Wi-Fi radio, the touch screen and the Pi's own start from the card.

Home Assistant needs one sign-in, once, with a user that isn't an admin; the browser's own profile keeps it. It goes
to `https://home.ops.markcheli.com`, the house server's encrypted way to Home Assistant, so nobody on the Wi-Fi can read the
sign-in. That works without the internet, but not while the house server is down: then both pages show the clock.

## What runs

| Unit | Runs as | Does |
|---|---|---|
| `wall-browser.service` | desktop user | Chromium in full screen with `extension/`, started again whenever it ends |
| `wall-watch.timer` | desktop user | every minute: logs memory, restarts the browser if it grows too big, opens too many files, stops answering or stops drawing |
| `wall-nightly.timer` | root | 4 AM: system updates, newest `main` of this repo if GitHub signed it (below), then a restart of the whole Pi. Not when the Pi started under 30 minutes ago or its clock isn't synchronised (`pi/due.sh`): without a clock battery, the clock correction after a power cut would otherwise fire it at once |
| `wall-check.timer` | root | 2 min after a start: keeps last night's code only if the screen works, otherwise goes back |
| watchdog | systemd | the Pi's hardware watchdog restarts it if the whole system hangs |

Logs: `python3 /opt/wall-kiosk/kiosk/pi/watch.py --report` (memory so far), `/var/lib/wall-kiosk/nightly.log`
(updates), `journalctl --user -u wall-browser`. The nightly job by hand, now: `sudo touch /run/wall-kiosk-nightly-now &&
sudo systemctl start wall-nightly` (without the file it still checks `due.sh`). Limits: `~/.config/wall-kiosk.env` (see `pi/watch.py`).

**Only signed code goes in.** Before it takes a new `main`, `pi/signed.sh` checks that GitHub signed every commit since the
installed one. Every merge on GitHub is signed by GitHub itself (`gh` and the API too), so merges just work; a direct push
or a rewritten `main` is refused and the Pi stays on what it has. The trusted key is `pi/github-web-flow.gpg`
(<https://github.com/web-flow.gpg>); a new one must arrive in a commit signed with the old one. It doesn't help against
someone who can merge in this GitHub account. To take an unsigned `main` after reading it: put its newest commit's full
id in `/var/lib/wall-kiosk/accepted`.

**What it tells you:** with an Uptime Kuma push address in `/var/lib/wall-kiosk/alert-url` (root only, never in the
repo), each night reports there: "down" when it refused an update or went back from one, "up" otherwise.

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

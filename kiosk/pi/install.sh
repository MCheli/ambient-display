#!/bin/bash
# Turn a Raspberry Pi 5 with Raspberry Pi OS (desktop, automatic sign-in) into a wall screen. Run as root:
#   git clone https://github.com/MCheli/ambient-display /opt/wall-kiosk && /opt/wall-kiosk/kiosk/pi/install.sh <desktop user>
# Safe to run again: nightly.sh does after every code update (the user is remembered). Undo: uninstall.sh.
set -euo pipefail
here=/opt/wall-kiosk/kiosk/pi
state=/var/lib/wall-kiosk
[[ $EUID == 0 && -x $here/browser.sh ]] || { echo "run as root, with the repo in /opt/wall-kiosk" >&2; exit 1; }
mkdir -p "$state"
user=${1:-$(cat "$state/user" 2>/dev/null || true)}
[[ -n $user ]] && home=$(getent passwd "$user" | cut -d: -f6) || { echo "usage: install.sh <desktop user>" >&2; exit 1; }
echo "$user" > "$state/user"

need=()
for c in chromium git python3 curl gpgv; do command -v "$c" >/dev/null || need+=("$c"); done
[[ -n $(fc-list ":charset=1f382" 2>/dev/null) ]] || need+=(fonts-noto-color-emoji)   # weather and birthday signs
(( ${#need[@]} == 0 )) || { apt-get update; apt-get install -y "${need[@]}"; }

# Both pages' addresses are only for this house and aren't in public DNS.
sed -i '/# wall-kiosk$/d' /etc/hosts
echo "192.168.1.179 wall.ops.markcheli.com home.ops.markcheli.com # wall-kiosk" >> /etc/hosts

# The desktop user's part: browser and minute check
units=$home/.config/systemd/user
runuser -u "$user" -- mkdir -p "$units"
install -o "$user" -g "$user" -m 644 "$here"/units/wall-{browser,watch}.service "$here"/units/wall-watch.timer "$units/"
as_user() { runuser -u "$user" -- env XDG_RUNTIME_DIR="/run/user/$(id -u "$user")" systemctl --user "$@"; }
as_user daemon-reload
as_user --quiet enable wall-browser.service wall-watch.timer

# The system's part: nightly updates and restart, the check after an update, the watchdog. The scripts run from a
# copy outside the repo, so a broken update of the repo can't take away the script that undoes it.
install -D -m 755 -t /usr/local/lib/wall-kiosk "$here"/{nightly,check,due,signed,tell}.sh
install -m 644 -t /usr/local/lib/wall-kiosk "$here/github-web-flow.gpg"
install -m 644 "$here"/units/wall-{nightly,check}.{service,timer} /etc/systemd/system/
install -D -m 644 "$here/units/watchdog.conf" /etc/systemd/system.conf.d/wall-kiosk.conf
systemctl daemon-reload
systemctl --quiet enable wall-nightly.timer wall-check.timer
systemctl start wall-nightly.timer
echo "installed for $user; it starts with the desktop (or now: systemctl --user start wall-browser wall-watch.timer)"

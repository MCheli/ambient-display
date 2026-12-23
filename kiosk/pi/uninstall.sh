#!/bin/bash
# Take the wall screen off again: the Pi goes back to its normal desktop. Run as root.
# Keeps the browser profile and the logs (~/.local/share/wall-kiosk, ~/.local/state/wall-kiosk, /var/lib/wall-kiosk).
set -u
user=$(cat /var/lib/wall-kiosk/user)
home=$(getent passwd "$user" | cut -d: -f6)
as_user() { runuser -u "$user" -- env XDG_RUNTIME_DIR="/run/user/$(id -u "$user")" systemctl --user "$@"; }
as_user disable --now wall-watch.timer wall-browser.service
rm -f "$home"/.config/systemd/user/wall-{browser,watch}.service "$home/.config/systemd/user/wall-watch.timer"
as_user daemon-reload
systemctl disable --now wall-nightly.timer wall-check.timer
rm -f /etc/systemd/system/wall-{nightly,check}.{service,timer} /etc/systemd/system.conf.d/wall-kiosk.conf
rm -rf /usr/local/lib/wall-kiosk
sed -i '/# wall-kiosk$/d' /etc/hosts
systemctl daemon-reload
echo "removed; the code is still in /opt/wall-kiosk"

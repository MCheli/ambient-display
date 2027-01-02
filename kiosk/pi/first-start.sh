#!/bin/bash
# The first start of a card new-card.sh made, as root (wall-first-start.service):
# install the wall screen and restart into it. Until that has worked once it runs again at every start and, after a
# failure, every minute, so no network yet or a power cut in the middle only means it carries on later.
# Log: /var/log/wall-first-start.log
set -u
user=mcheli
log=/var/log/wall-first-start.log
exec >> "$log" 2>&1
say() { echo "$(date '+%F %T') $*"; }
say "start: $(hostname), up $(cut -d. -f1 /proc/uptime) s"
cloud-init status --wait > /dev/null   # it makes the user and switches on ssh; done, or done with an error
export DEBIAN_FRONTEND=noninteractive
dpkg --configure -a || { say "dpkg --configure -a failed, next try in a minute"; exit 1; }
apt-get -o Acquire::Retries=3 -o DPkg::Lock::Timeout=600 update ||
  { say "no package lists (network not up yet?), next try in a minute"; exit 1; }
# install.sh sets up the desktop user's own units, so that user's systemd has to run, signed in or not.
systemctl start "user@$(id -u "$user").service"
/opt/wall-kiosk/kiosk/pi/install.sh "$user" || { say "install.sh failed, next try in a minute"; exit 1; }
systemctl disable wall-first-start.service
touch /var/lib/wall-kiosk/first-start-done
say "done, restarting into the wall screen"
sync
systemctl --no-block reboot

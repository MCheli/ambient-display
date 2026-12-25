#!/bin/bash
# Asked by wall-nightly.service before the nightly run (ExecCondition): is this a real 4 AM, or a clock correction?
# The Pi has no clock battery. After a power cut it starts with the last saved time, and when the network corrects the
# clock past 4 AM the timer fires at once, minutes after the power came back. Then this says no (exit 1): no updates,
# no restart, and the timer waits for the next 4 AM. A Pi that has been up a while with a synchronised clock: yes.
#   due.sh                      the real check (logs a skip to /var/lib/wall-kiosk/nightly.log)
#   due.sh <uptime s> <yes|no>  try made-up values: prints the answer, changes nothing
# Run tonight's job anyway: sudo touch /run/wall-kiosk-nightly-now && sudo systemctl start wall-nightly
set -u
min_up=1800   # 30 minutes
force=/run/wall-kiosk-nightly-now
log=/var/lib/wall-kiosk/nightly.log

if (( $# == 2 )); then
  up=$1 synced=$2 dry=1
else
  up=$(cut -d. -f1 /proc/uptime) synced=$(timedatectl show -p NTPSynchronized --value 2>/dev/null) dry=0
fi
say() { echo "$*"; (( dry )) || echo "$(date '+%F %T') $*" >> "$log"; }

if (( ! dry )) && [[ -e $force ]]; then
  rm -f "$force"
  say "start asked by hand, up $up s, clock synchronised: ${synced:-unknown}"
  exit 0
fi
if (( up < min_up )); then
  say "skipped: up only $up s (under $min_up), likely a clock correction after a power cut; next try at 4 AM"
  exit 1
fi
if [[ $synced != yes ]]; then
  say "skipped: the clock isn't synchronised (${synced:-unknown}); next try at 4 AM"
  exit 1
fi
(( dry )) && echo "due: up $up s, clock synchronised"
exit 0

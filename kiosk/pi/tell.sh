#!/bin/bash
# tell.sh up|down <text>: report to Uptime Kuma how an update went; "down" reaches Mark's phone. The address holds a key,
# so it is only on the Pi. Without one this does nothing.
state=/var/lib/wall-kiosk
[[ -s $state/alert-url ]] || exit 0
curl -fsS -m 20 --retry 3 -o /dev/null -G -K <(printf 'url = "%s"\n' "$(cat "$state/alert-url")") \
  --data-urlencode "status=$1" --data-urlencode "msg=$2" ||
  { echo "couldn't report to Uptime Kuma"; echo "$(date '+%F %T') couldn't report to Uptime Kuma" >> "$state/nightly.log"; }
exit 0

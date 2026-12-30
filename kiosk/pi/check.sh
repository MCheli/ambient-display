#!/bin/bash
# A few minutes after each start, as root: if the wall screen's code changed last night, keep it only if the browser
# works with it. Otherwise go back to the version before, and don't try that one again.
{   # read whole before it runs: an update replaces this very file
set -u
app=/opt/wall-kiosk
state=/var/lib/wall-kiosk
[[ -s $state/previous ]] || exit 0
user=$(cat "$state/user")
say() { echo "$*"; echo "$(date '+%F %T') $*" >> "$state/nightly.log"; }
now=$(git -C "$app" rev-parse HEAD)
old=$(cat "$state/previous")
for _ in {1..12}; do
  if runuser -u "$user" -- python3 "$app/kiosk/pi/watch.py" --health; then
    say "check: ${now:0:7} works, kept"
    rm -f "$state/previous" "$state/bad"
    exit 0
  fi
  sleep 10
done
say "check: the screen doesn't work with ${now:0:7}, back to ${old:0:7}"
echo "$now" > "$state/bad"
git -C "$app" reset --quiet --hard "$old" && "$app/kiosk/pi/install.sh"
rm -f "$state/previous"
/usr/local/lib/wall-kiosk/tell.sh down "Pi wall screen didn't work with ${now:0:7} and went back to ${old:0:7}."
runuser -u "$user" -- env XDG_RUNTIME_DIR="/run/user/$(id -u "$user")" systemctl --user restart wall-browser.service
exit 0
}

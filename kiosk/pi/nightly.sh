#!/bin/bash
# Every night, as root (wall-nightly.service, which restarts the Pi afterwards whatever happened here):
# finish anything a power cut left half done, install system updates, take the newest wall-screen code.
{   # read whole before it runs: an update replaces this very file
set -u
app=/opt/wall-kiosk
state=/var/lib/wall-kiosk
mkdir -p "$state"
export DEBIAN_FRONTEND=noninteractive
apt=(apt-get -y -o DPkg::Lock::Timeout=600 -o Acquire::Retries=3 -o Acquire::http::Timeout=30
     -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
say() { echo "$*"; echo "$(date '+%F %T') $*" >> "$state/nightly.log"; }
# Tell Uptime Kuma how the update went; "down" reaches Mark's phone. The address (it holds a key) is only on the Pi.
tell() {
  [[ -s $state/alert-url ]] || return 0
  curl -fsS -m 20 --retry 3 -o /dev/null -G -K <(printf 'url = "%s"\n' "$(cat "$state/alert-url")") \
    --data-urlencode "status=$1" --data-urlencode "msg=$2" || say "couldn't report to Uptime Kuma"
}

say "start: $(uname -r), up $(cut -d. -f1 /proc/uptime) s, $(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo) MB free"

# 1. System updates
if (( $(df --output=avail -m / | tail -1) < 3000 )); then
  say "system updates: skipped, under 3 GB free"
else
  dpkg --configure -a || say "dpkg --configure -a failed"
  "${apt[@]}" --fix-broken install || say "fix-broken failed"
  if "${apt[@]}" update; then
    n=$(apt-get -s full-upgrade | grep -c '^Inst ')
    if "${apt[@]}" full-upgrade; then say "system updates: $n installed"; else say "system updates: FAILED ($n were waiting)"; fi
    apt-get clean
  else
    say "system updates: FAILED, package lists didn't load"
  fi
fi

# 2. The wall screen's own code. The version it leaves is kept until check.sh has seen the new one work.
old=$(git -C "$app" rev-parse HEAD)
if git -C "$app" fetch --quiet origin main; then
  new=$(git -C "$app" rev-parse origin/main)
  if [[ $new == "$old" ]]; then
    say "wall screen: already newest (${old:0:7})"
    tell up "newest version, ${old:0:7}"
  elif ! why=$(/usr/local/lib/wall-kiosk/signed.sh "$app" "$old" "$new"); then
    say "wall screen: REFUSED ${new:0:7}: $why. Staying on ${old:0:7}"
    tell down "Pi wall screen refused the update to ${new:0:7}: $why. It stays on ${old:0:7}."
  elif ! git -C "$app" cat-file -e "$new:kiosk/pi/install.sh"; then
    say "wall screen: ${new:0:7} has no kiosk/pi/install.sh, staying on ${old:0:7}"
  elif [[ $new == "$(cat "$state/bad" 2>/dev/null)" ]]; then
    say "wall screen: ${new:0:7} failed here before, staying on ${old:0:7}"
    tell down "Pi wall screen didn't work with ${new:0:7} and stays on ${old:0:7}."
  else
    echo "$old" > "$state/previous"
    if git -C "$app" reset --quiet --hard "$new" && "$app/kiosk/pi/install.sh"; then
      say "wall screen: ${old:0:7} -> ${new:0:7}, to be checked after the restart"
      tell up "installed ${new:0:7}"
    else
      say "wall screen: installing ${new:0:7} FAILED, check.sh decides after the restart"
    fi
  fi
else
  say "wall screen: FAILED to reach GitHub"
fi
say "done, restarting the Pi"
sync
exit 0
}

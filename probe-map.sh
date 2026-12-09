#!/bin/zsh
# Cluster-map probe for the home display's two hexagon slides ("servermap" flat, "server3d"), started by
# probe-metrics.sh (LaunchAgent com.markcheli.ambient-metrics, every minute). Reads the 83rr control page's
# read-only JSON (the same /api/map its Map tab draws, plus /api/summary, /api/alerts and
# /api/alerts/incidents for the alerts the 3D slide lists) and
# leaves it in ~/Library/Caches/ambient-display/metrics/control-*.json (or $AMBIENT_METRICS_DIR) for server.py
# (source "servermap"). Fetches twice, 30 s apart, so the slides' data is at most ~30 s old.
#
# Why curl here and not in server.py: macOS Local Network privacy refuses LAN connections (server.ops.markcheli.com
# is 192.168.1.179) from the launchd-run Python; Apple-signed /usr/bin/curl started by launchd is exempt (see
# probe-metrics.sh). The control page's read endpoints need no login.
set -u
dir="${AMBIENT_METRICS_DIR:-$HOME/Library/Caches/ambient-display/metrics}"
mkdir -p "$dir"
bases=(https://server.ops.markcheli.com http://192.168.1.179:30220)   # edge name first, the NodePort if nginx is down
rounds=${AMBIENT_MAP_ROUNDS:-2}

get() {  # base path name: fetch base/path into control-name.json, atomically
  /usr/bin/curl -sf --max-time 12 "$1$2" -o "$dir/control-$3.json.tmp" && mv "$dir/control-$3.json.tmp" "$dir/control-$3.json"
}

for round in {1..$rounds}; do
  (( round > 1 )) && sleep 30
  via="" err="no answer from ${bases[*]}"
  for b in $bases; do
    if get "$b" /api/map map; then via=$b; break; fi
  done
  rm -f "$dir"/control-*.json.tmp(N)   # (N): no leftovers is fine (plain zsh prints "no matches found")
  if [[ -n $via ]]; then
    get "$via" /api/summary summary; get "$via" /api/alerts alerts
    # Alerts joined into incidents with their triage status and note (control page 83rr-control #19); the 3D slide
    # lists the ones naming the namespace it's on. server.py ignores this file once it's 10 min old.
    get "$via" "/api/alerts/incidents?days=1&limit=100" incidents
    rm -f "$dir"/control-*.json.tmp(N)
    print "{\"at\": $(date +%s), \"via\": \"$via\"}" > "$dir/_control.json"
  else
    # Keep the last good map: the slides show it with a "stale" note (server.py compares its age).
    print "{\"at\": $(date +%s), \"error\": \"$err\"}" > "$dir/_control.json"
  fi
done

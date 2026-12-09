#!/bin/zsh
# Server-stats probe for the home display's "Server" slide, run every minute by the LaunchAgent
# com.markcheli.ambient-metrics. Queries 83rr-poweredge's Prometheus and writes one JSON file per
# query to ~/Library/Caches/ambient-display/metrics/ (or $AMBIENT_METRICS_DIR, for testing) for
# server.py (source "server") to read.
#
# Why curl in its own job instead of the Python server: macOS Local Network privacy refuses LAN
# connections (prometheus.ops.markcheli.com is 192.168.1.179) from the launchd-run Homebrew Python,
# even with "Python" switched on in Settings > Privacy & Security > Local Network. Apple-signed
# tools started by launchd (/usr/bin/curl, /usr/bin/ssh) are exempt, so the LAN fetches happen here.
#
# Login: the login Keychain item "ambient-display-prometheus", a copy of 1Password
# Agents/"PowerEdge Basic Auth" (re-copy with ./install.sh --prometheus-login after a password change).
set -u
dir="${AMBIENT_METRICS_DIR:-$HOME/Library/Caches/ambient-display/metrics}"
mkdir -p "$dir"
# The hexagon slides' cluster map (control page JSON, no login) in parallel; waited for at the end.
/bin/zsh "${0:A:h}/probe-map.sh" &
mappid=$!
url="https://prometheus.ops.markcheli.com/api/v1"
item=ambient-display-prometheus
user=$(/usr/bin/security find-generic-password -s $item 2>/dev/null | /usr/bin/sed -n 's/.*"acct"<blob>="\(.*\)"/\1/p')
pass=$(/usr/bin/security find-generic-password -s $item -w 2>/dev/null)
if [[ -z $user || -z $pass ]]; then
  print "{\"error\": \"Keychain item $item missing\", \"at\": $(date +%s)}" > "$dir/_status.json"; exit 1
fi
cfg=$(mktemp); chmod 600 "$cfg"; trap 'rm -f "$cfg"' EXIT
cred="$user:$pass"; cred=${cred//\\/\\\\}; cred=${cred//\"/\\\"}   # curl config quoting
print -r -- "user = \"$cred\"" > "$cfg"   # keeps the password off the command line (ps)
unset pass cred

NET='device!~"lo|docker.*|br-.*|veth.*"'
end=$(date +%s); start=$((end - 3 * 3600))   # charts: last 3 h at a 60 s step, ~180 points
typeset -A instant range
instant=(
  cpu       '100 - (avg(irate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)'
  mem       '(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100'
  memTotal  'node_memory_MemTotal_bytes'
  cores     'count(count by (cpu) (node_cpu_seconds_total))'
  disks     'node_filesystem_size_bytes{mountpoint=~"/|/data|/storage|/mnt/nas"}'
  disksFree 'node_filesystem_avail_bytes{mountpoint=~"/|/data|/storage|/mnt/nas"}'
  netIn     "sum(rate(node_network_receive_bytes_total{$NET}[5m]))"
  netOut    "sum(rate(node_network_transmit_bytes_total{$NET}[5m]))"
  containers 'count(container_last_seen{name!=""})'
  uptime    'time() - node_boot_time_seconds'
  load      '{__name__=~"node_load1|node_load5|node_load15"}'
  targetsUp 'count(up == 1)'
  targetsDown 'count(up == 0) or vector(0)'
  topCpu    'topk(5, sum by (name) (rate(container_cpu_usage_seconds_total{name!=""}[5m])) * 100)'
  topMem    'topk(5, sum by (name) (container_memory_usage_bytes{name!=""}))'
)
range=(
  loadSeries   '{__name__=~"node_load1|node_load5|node_load15"}'
  netInSeries  "sum(rate(node_network_receive_bytes_total{$NET}[1m]))"
  netOutSeries "sum(rate(node_network_transmit_bytes_total{$NET}[1m]))"
)

fail=0
fetch() {  # name endpoint query [extra curl args...]
  local name=$1 ep=$2 q=$3; shift 3
  if /usr/bin/curl -sf --max-time 15 -K "$cfg" -G "$url/$ep" --data-urlencode "query=$q" "$@" -o "$dir/$name.json.tmp"; then
    mv "$dir/$name.json.tmp" "$dir/$name.json"
  else
    fail=$((fail + 1)); rm -f "$dir/$name.json.tmp"
  fi
}
for k in ${(k)instant}; do fetch $k query "${instant[$k]}"; done
for k in ${(k)range}; do fetch $k query_range "${range[$k]}" --data-urlencode "start=$start" --data-urlencode "end=$end" --data-urlencode "step=60"; done
print "{\"at\": $(date +%s), \"failed\": $fail}" > "$dir/_status.json"
wait $mappid

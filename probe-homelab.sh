#!/bin/zsh
# Homelab probe for the home display's status slide, run by the LaunchAgent com.markcheli.ambient-probe.
# Writes KEY=VALUE lines to ~/Library/Caches/ambient-display/homelab.txt for server.py to read.
#
# Why a separate job: macOS Local Network privacy blocks LAN connections from anything the
# launchd-run Python server spawns ("No route to host"), but ssh started by launchd itself is allowed.
set -u
out="$HOME/Library/Caches/ambient-display/homelab.txt"
mkdir -p "${out:h}"
tmp="$out.tmp"
if /usr/bin/ssh -o BatchMode=yes -o ConnectTimeout=8 -o ControlMaster=no -o ControlPath=none -o VisualHostKey=no \
    83rr-poweredge \
    'echo C=$(docker ps -q | wc -l)/$(docker ps -aq | wc -l); L=$(grep -E "Backup completed (successfully|WITH)" ~/83rr-poweredge/logs/backup.log | tail -1); echo "B=$L"; echo D=$(df --output=pcent /storage 2>/dev/null | tail -1 | tr -d " %")' \
    > "$tmp" 2>/dev/null; then
  print "AT=$(date +%s)" >> "$tmp"
  mv "$tmp" "$out"
else
  rc=$?
  print "ERR=ssh exit $rc" > "$tmp"; print "AT=$(date +%s)" >> "$tmp"
  mv "$tmp" "$out"
fi

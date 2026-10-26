#!/bin/zsh
# Install (or reinstall) the home display login items on this Mac.
#   com.markcheli.ambient-display  data server on http://127.0.0.1:8765/
#   com.markcheli.ambient-kiosk    opens the page full-screen after 2 idle minutes
#   com.markcheli.ambient-probe    every 15 min: ssh homelab probe for the status slide
# Re-runnable. Uninstall with:  ./install.sh --uninstall
set -e
cd "${0:A:h}"
UID_=$(id -u)
mkdir -p ~/Library/Logs/ambient-display ~/Library/LaunchAgents
for name in ambient-display ambient-kiosk ambient-probe; do
  label="com.markcheli.$name"
  launchctl bootout "gui/$UID_/$label" 2>/dev/null || true
  # bootout is asynchronous; bootstrapping before it finishes fails with "5: Input/output error"
  for i in {1..20}; do launchctl print "gui/$UID_/$label" >/dev/null 2>&1 || break; sleep 0.5; done
  if [[ "$1" == "--uninstall" ]]; then
    rm -f ~/Library/LaunchAgents/$label.plist
    print "removed $label"
    continue
  fi
  plutil -lint "launchd/$label.plist" >/dev/null
  cp "launchd/$label.plist" ~/Library/LaunchAgents/
  launchctl bootstrap "gui/$UID_" ~/Library/LaunchAgents/$label.plist
  print "loaded $label"
done
[[ "$1" == "--uninstall" ]] && exit 0
for i in {1..20}; do curl -fs http://127.0.0.1:8765/healthz >/dev/null && break; sleep 1; done
curl -fs http://127.0.0.1:8765/healthz >/dev/null && print "server: up on http://127.0.0.1:8765/" || print "server: not answering yet; see ~/Library/Logs/ambient-display/server.log"

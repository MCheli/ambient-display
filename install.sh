#!/bin/zsh
# Install (or reinstall) the home display login items on this Mac.
#   com.markcheli.ambient-display  data server on http://127.0.0.1:8765/
#   com.markcheli.ambient-kiosk    opens the page full-screen after 2 idle minutes
#   com.markcheli.ambient-probe    every 15 min: ssh homelab probe for the status slide
#   com.markcheli.ambient-metrics  every minute: Prometheus queries for the server slide
#   com.markcheli.ambient-menubar  menu bar icon: status, version, start now, privacy mode
# First syncs .venv (the Python every plist runs) from uv.lock with `uv sync --frozen`; an existing .venv
# whose packages already match is left as it is, so this is safe while the app is running.
# Re-runnable. Uninstall with:  ./install.sh --uninstall
# Copy the Prometheus login from 1Password (Agents/PowerEdge Basic Auth) into the login Keychain,
# where probe-metrics.sh reads it:  ./install.sh --prometheus-login
set -e
cd "${0:A:h}"
if [[ "$1" == "--prometheus-login" ]]; then
  ref="op://Agents/de5unfgq6nyixvp5go72qq2ukm"   # PowerEdge Basic Auth, by ID
  u=$(op read "$ref/username") && p=$(op read "$ref/password") || { print "op read failed"; exit 1; }
  /usr/bin/security add-generic-password -U -s ambient-display-prometheus -a "$u" -w "$p" -T /usr/bin/security \
    -l "ambient-display: Prometheus basic auth (copy of 1Password Agents/PowerEdge Basic Auth)"
  print "stored Keychain item ambient-display-prometheus"; exit 0
fi
if [[ "$1" != "--uninstall" ]]; then
  if ! command -v uv >/dev/null; then
    print -u2 "uv not found: install it with 'brew install uv', then run ./install.sh again"; exit 1
  fi
  uv sync --frozen
fi
UID_=$(id -u)
mkdir -p ~/Library/Logs/ambient-display ~/Library/LaunchAgents
for name in ambient-display ambient-kiosk ambient-probe ambient-metrics ambient-menubar; do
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

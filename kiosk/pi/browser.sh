#!/bin/sh
# Start the wall screen's Chromium: full screen, its own profile, its own extension (../extension).
# --password-store=basic  never asks for the desktop keyring (that was the "unlock keyring" prompt)
# remote debugging        local only (127.0.0.1); watch.py uses it to see that the browser still answers
# starts on an empty page so the extension runs before the two real pages load, and can catch one that fails
here=$(dirname "$(readlink -f "$0")")
profile="$HOME/.local/share/wall-kiosk/profile"
mkdir -p "$profile"
exec chromium \
  --kiosk --start-fullscreen --ozone-platform=wayland \
  --user-data-dir="$profile" --password-store=basic \
  --load-extension="$here/../extension" --disable-extensions-except="$here/../extension" \
  --remote-debugging-port=9222 \
  --no-first-run --noerrdialogs --disable-infobars --hide-crash-restore-bubble \
  --disable-features=Translate --disable-pinch --overscroll-history-navigation=0 \
  "data:text/html,<body style=background:%230b0d10>"

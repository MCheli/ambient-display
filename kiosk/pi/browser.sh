#!/bin/sh
# Start the wall screen's Chromium: full screen, its own profile, its own extension (../extension).
# --password-store=basic  never asks for the desktop keyring (that was the "unlock keyring" prompt)
# remote debugging        local only (127.0.0.1); watch.py uses it to see that the browser still answers
# starts on an empty page so the extension runs before the two real pages load, and can catch one that fails
here=$(dirname "$(readlink -f "$0")")
home="$HOME/.local/share/wall-kiosk"

# Chromium keeps its own copy of an extension's scripts until the version number changes, and of its worker (sw.js and
# the config.js it imports) even then, until the worker's file has another name. So run a copy whose version and worker
# name are made from what the files say. An update then takes effect at the next start.
rm -rf "$home/extension"
mkdir -p "$home/profile"
cp -r "$here/../extension" "$home/extension"
sum=$(cat "$here"/../extension/* | cksum | cut -d' ' -f1)
# A version is never used twice: Chromium 156 (trixie) remembers the first version it set up a worker for, and when the
# extension comes back to exactly that one (an update undone, say) it wakes the old worker, whose file is gone, and
# nothing runs. So any change of the files, back or forward, puts the first number up by one.
version=1.$((sum / 65536)).$((sum % 65536))
if read -r last_sum last < "$home/extension-version" 2>/dev/null; then
  if [ "$last_sum" = "$sum" ]; then version=$last; else version=$((${last%%.*} + 1)).$((sum / 65536)).$((sum % 65536)); fi
fi
echo "$sum $version" > "$home/extension-version"
sed -i "s/\"version\": \"[^\"]*\"/\"version\": \"$version\"/" "$home/extension/manifest.json"
mv "$home/extension/sw.js" "$home/extension/sw-$sum.js"
sed -i "s/\"sw\.js\"/\"sw-$sum.js\"/" "$home/extension/manifest.json"

exec chromium \
  --kiosk --start-fullscreen --ozone-platform=wayland \
  --user-data-dir="$home/profile" --password-store=basic \
  --load-extension="$home/extension" --disable-extensions-except="$home/extension" \
  --remote-debugging-port=9222 \
  --no-first-run --noerrdialogs --disable-infobars --hide-crash-restore-bubble \
  --disable-features=Translate --disable-pinch --overscroll-history-navigation=0 \
  "data:text/html,<body style=background:%230b0d10>"

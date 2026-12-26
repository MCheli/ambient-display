#!/bin/bash
# Asked by nightly.sh before it takes new code: is everything between the installed version and the new one signed by
# GitHub? Every merge on GitHub is (the site signs the commit it makes, gh and the API included); a direct push isn't.
#   signed.sh <repo> <installed commit> <new commit>    exit 0: yes. Otherwise it prints why not.
# The one key it trusts is github-web-flow.gpg beside it: https://github.com/web-flow.gpg, fingerprint
# 9684 79A1 AFF9 27E3 7D1A  566B B569 0EEE BB95 2194. A new key has to arrive in a commit signed with this one.
# An unsigned main that someone has read and trusts: put its newest commit's full id in /var/lib/wall-kiosk/accepted.
set -uo pipefail
here=$(dirname "$(readlink -f "$0")")

# git calls this same file back in place of gpg, to check one signature: only our key counts, no other keyring.
[[ ${1:-} == --* ]] && exec gpgv --keyring "$here/github-web-flow.gpg" --status-fd=1 "${@: -2}"

repo=$1 old=$2 new=$3
grep -qx "$new" "${WALL_ACCEPTED:-/var/lib/wall-kiosk/accepted}" 2>/dev/null && exit 0
git -C "$repo" merge-base --is-ancestor "$old" "$new" ||
  { echo "${new:0:7} doesn't build on what is installed (main was rewritten)"; exit 1; }
commits=$(git -C "$repo" rev-list --reverse --first-parent "$old..$new") || { echo "can't list the new commits"; exit 1; }
for c in $commits; do
  git -C "$repo" -c gpg.program="$here/signed.sh" -c gpg.openpgp.program="$here/signed.sh" verify-commit "$c" 2>/dev/null ||
    { echo "${c:0:7} isn't signed by GitHub"; exit 1; }
done

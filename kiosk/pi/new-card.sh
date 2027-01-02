#!/bin/bash
# Prepare a memory card for a further wall screen, on a wall screen that already works, with the card in its slot:
#   sudo /opt/wall-kiosk/kiosk/pi/new-card.sh <device> <name>         shows what would be erased, changes nothing
#   sudo /opt/wall-kiosk/kiosk/pi/new-card.sh --yes <device> <name>   erases the card and writes it
# It writes today's "Raspberry Pi OS (64-bit)" for the Pi 5 (Raspberry Pi's own list), checks the written bytes against
# the list's checksum and presets the card: name wall-<name>, user mcheli with this screen's ssh keys (no password,
# sudo without one), this screen's Wi-Fi, US settings, automatic sign-in, no first-start wizard. At its first start
# the new screen waits for the network, runs install.sh (first-start.sh) and restarts into the wall screen.
#   new-card.sh --image              only shows which image it would take
#   new-card.sh --user-data <name>   only shows the cloud-init settings the card would get (public keys only)
set -euo pipefail
here=$(dirname "$(readlink -f "$0")")
list=${WALL_OS_LIST:-https://downloads.raspberrypi.com/os_list_imagingutility_v4.json}
repo=${WALL_REPO:-/opt/wall-kiosk}                       # this screen's checkout, verified by signed.sh every night
keys=${WALL_KEYS:-/home/mcheli/.ssh/authorized_keys}
cache=/var/cache/wall-kiosk
die() { echo "new-card: $*" >&2; exit 1; }
step() { echo "== $* ($(date +%T), ${SECONDS}s so far)"; }

# The image: the entry Raspberry Pi Imager shows first for a Pi 5. The presets below are for cloud-init (cloudinit-rpi).
image() {
  curl -fsSL --retry 3 "$list" | python3 -c '
import json, sys
e = [e for e in json.load(sys.stdin)["os_list"]
     if e.get("name") == "Raspberry Pi OS (64-bit)" and "pi5-64bit" in e.get("devices", [])]
if not e or e[0].get("init_format") != "cloudinit-rpi":
    sys.exit("the list has no Raspberry Pi OS (64-bit) with cloudinit-rpi presets for the Pi 5; new-card.sh needs a change")
e = e[0]
print(e["url"], e["extract_sha256"], e["extract_size"], e["image_download_size"], e["release_date"])'
}
# cloud-init does the system's part at the first start, as Raspberry Pi Imager would (its user-data, less the password).
user_data() {
  grep -q '^[^#]' "$keys" || die "no ssh keys in $keys"
  python3 - "$1" "$keys" <<'EOF'
import json, sys
host, keys = sys.argv[1], [k.strip() for k in open(sys.argv[2]) if k.strip() and not k.startswith("#")]
q = json.dumps
print(f"""#cloud-config
# Written by kiosk/pi/new-card.sh of MCheli/ambient-display
manage_resolv_conf: false
hostname: {host}
manage_etc_hosts: localhost   # true would write /etc/hosts anew at every start, without install.sh's line
timezone: America/New_York
locale: en_US.UTF-8
keyboard:
  model: pc105
  layout: us
user:
  name: mcheli
  shell: /bin/bash
  lock_passwd: true
  ssh_authorized_keys:""")
for k in keys:
    print(f"    - {q(k)}")
print("""  sudo: ALL=(ALL) NOPASSWD:ALL
ssh_pwauth: false
runcmd:
  - [ systemctl, enable, --now, ssh ]
  - [ sh, -c, "echo 'mcheli ALL=(ALL) NOPASSWD:ALL' >/etc/sudoers.d/010_mcheli-nopasswd" ]
  - [ chmod, '0440', /etc/sudoers.d/010_mcheli-nopasswd ]
  - [ rfkill, unblock, wifi ]""")
EOF
}
[[ ${1:-} == --image ]] && { image; exit; }
[[ ${1:-} == --user-data ]] && { user_data "wall-${2:?name}"; exit; }

yes=0; [[ ${1:-} == --yes ]] && { yes=1; shift; }
(( $# == 2 )) || die "usage: new-card.sh [--yes] <device, e.g. /dev/mmcblk0> <name, e.g. kitchen>"
dev=$(readlink -f "$1") name=$2
[[ $name =~ ^[a-z0-9]([a-z0-9-]{0,20}[a-z0-9])?$ ]] || die "the name must be lower-case letters, digits and hyphens"
host=wall-$name

# Only a whole removable card or USB disk, never the one this system runs from.
read -r type size tran < <(lsblk -bdnro TYPE,SIZE,TRAN "$dev" 2>/dev/null) || die "$dev isn't a disk"
[[ $type == disk || ($type == loop && ${WALL_CARD_ALLOW_LOOP:-} == 1) ]] || die "$dev is a $type, not a whole disk"
[[ $dev =~ ^/dev/mmcblk[0-9]+$ || ${tran:-} == usb || $type == loop ]] || die "$dev is neither a memory card nor a USB disk"
(( size >= 8000000000 )) || die "$dev holds only $((size / 1000000)) MB, under 8 GB"
for m in / /boot /boot/firmware /usr /var /home; do
  src=$(findmnt -nvo SOURCE "$m" 2>/dev/null) || continue
  [[ $(lsblk -nro PKNAME "$src" 2>/dev/null | head -1) != "$(basename "$dev")" && $src != "$dev" ]] ||
    die "$dev holds this system ($m)"
done
automounted=()   # the desktop mounts a card's partitions under /media by itself; those are let go
while read -r part point; do
  [[ -z $point ]] && continue
  [[ $point == /media/* || $point == /run/media/* ]] || die "$part is in use at $point"
  automounted+=("$part")
done < <(lsblk -nrpo PATH,MOUNTPOINT "$dev" | tail -n +2)

echo "$dev: $((size / 1000000000)) GB, $(lsblk -dno MODEL "$dev" | xargs) ${tran:-}"
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT "$dev"
if (( ! yes )); then
  echo "All of it would be erased and replaced by a new wall screen, $host. To do it: new-card.sh --yes $1 $2"
  exit 0
fi
[[ $EUID == 0 ]] || die "run as root (sudo)"

# What the card gets from this screen. Only the public ssh keys go onto the card's FAT partition.
user_data "$host" > /dev/null
wifi=${WALL_WIFI:-$(nmcli -t -f TYPE,FILENAME connection show --active | sed -n 's/^802-11-wireless://p' | head -1)}
[[ -f $wifi ]] || die "no Wi-Fi profile found on this screen"

step "image"
read -r url sha bytes xzbytes date < <(image) && [[ -n ${date:-} ]] || die "couldn't read the image list"
xz=$cache/$(basename "$url")
echo "Raspberry Pi OS (64-bit) of $date: $url"
mkdir -p "$cache"
find "$cache" -name '*.img.xz' ! -path "$xz" -delete
[[ $(stat -c %s "$xz" 2>/dev/null) == "$xzbytes" ]] ||
  curl -fL --retry 5 --retry-all-errors -C - -o "$xz" "$url" || die "download failed; run again to carry on"

step "write"
# The desktop mustn't mount the card's partitions while this runs.
rule=/run/udev/rules.d/90-wall-new-card.rules
mkdir -p /run/udev/rules.d
echo "KERNEL==\"$(basename "$dev")*\", ENV{UDISKS_IGNORE}=\"1\"" > "$rule"
t=$(mktemp -d)
trap 'set +e; umount -q "$t"/boot "$t"/root 2>/dev/null; rm -rf "$t" "$rule"; udevadm control --reload 2>/dev/null' EXIT
udevadm control --reload 2>/dev/null || true
for p in "${automounted[@]}"; do umount -A "$p"; done
wipefs -aq "$dev"
xz -dc "$xz" | dd of="$dev" bs=4M iflag=fullblock oflag=direct conv=fsync status=progress

step "check"
got=$(dd if="$dev" bs=4M iflag=direct,count_bytes count="$bytes" status=none | sha256sum | cut -d' ' -f1)
if [[ $got != "$sha" ]]; then
  rm -f "$xz"
  die "the card doesn't read back what was written ($got, not $sha). The download is deleted; try again or another card"
fi
echo "the card reads back the image's checksum, $sha"

step "presets"
blockdev --rereadpt "$dev"
udevadm settle
mapfile -t parts < <(lsblk -nrpo PATH,TYPE "$dev" | awk '$2 == "part" {print $1}')
mkdir "$t/boot" "$t/root"
mount "${parts[0]}" "$t/boot"
mount "${parts[1]}" "$t/root"
r=$t/root
user_data "$host" > "$t/boot/user-data"
# Wi-Fi country, where raspi-config keeps it
grep -q 'cfg80211.ieee80211_regdom=' "$t/boot/cmdline.txt" || sed -i '1s/$/ cfg80211.ieee80211_regdom=US/' "$t/boot/cmdline.txt"

# Straight onto the system partition, root only: the Wi-Fi profile (never onto the FAT partition), the note that tells
# userconf-pi to sign in by itself (cancel-rename), the code and the first-start job.
install -m 600 -o root -g root /dev/null "$r/etc/NetworkManager/system-connections/$(basename "$wifi")"
grep -v '^mac-address=' "$wifi" > "$r/etc/NetworkManager/system-connections/$(basename "$wifi")"
mkdir -p "$r/var/lib/userconf-pi" && touch "$r/var/lib/userconf-pi/autologin"
git clone --quiet --no-hardlinks "$repo" "$r/opt/wall-kiosk"
git -C "$r/opt/wall-kiosk" remote set-url origin https://github.com/MCheli/ambient-display
install -m 644 "$here/units/wall-first-start.service" "$r/etc/systemd/system/"
ln -sf ../wall-first-start.service "$r/etc/systemd/system/multi-user.target.wants/wall-first-start.service"
echo "$host: $(git -C "$r/opt/wall-kiosk" log -1 --format='%h %s')"

step "done"
sync
umount "$t/boot" "$t/root"
echo "The card is ready. Take it out, put it in the new screen (switched off), switch that on."
echo "Within about 15 minutes it shows the slides. Its log: /var/log/wall-first-start.log"

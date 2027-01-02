"""kiosk/pi/new-card.sh: which disks it refuses, what a dry run shows, which image it takes and what the card's
cloud-init settings say. Made-up disks (a fake lsblk and findmnt), a made-up image list; nothing is written."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

PI = Path(__file__).resolve().parent.parent / "kiosk/pi"
GB = 1_000_000_000

# Answers the few questions new-card.sh asks lsblk and findmnt, from $FAKE_DISKS (JSON).
FAKE = r'''#!/usr/bin/env python3
import json, os, sys
d = json.loads(os.environ["FAKE_DISKS"])
me, args = os.path.basename(sys.argv[0]), sys.argv[1:]
if me == "findmnt":
    src = d.get("mounts", {}).get(args[-1])
    sys.exit(print(src) if src else 1)
dev = args[-1]
disk = d["disks"].get(dev) or next((x for x in d["disks"].values() if dev in x.get("parts", {})), None)
if disk is None:
    sys.exit(f"lsblk: {dev}: not a block device")
cols = next(args[i + 1] for i, a in enumerate(args) if a.startswith("-") and "o" in a)
if "PKNAME" in cols:
    print(d.get("parents", {}).get(dev, ""))
elif cols == "TYPE,SIZE,TRAN":
    print("part" if dev not in d["disks"] else "disk", disk["size"], disk.get("tran", ""))
elif cols == "PATH,MOUNTPOINT":
    print(dev, "")
    for p, m in disk.get("parts", {}).items():
        print(p, m)
elif cols == "MODEL":
    print(disk.get("model", ""))
else:
    print("NAME SIZE FSTYPE LABEL MOUNTPOINT")
    for p, m in disk.get("parts", {}).items():
        print(p, "-", "vfat", "bootfs", m)
'''

ENTRY = {"name": "Raspberry Pi OS (64-bit)", "devices": ["pi5-64bit", "pi4-64bit"], "init_format": "cloudinit-rpi",
         "url": "https://downloads.example/raspios-trixie-arm64.img.xz", "extract_sha256": "ab" * 32,
         "extract_size": 5821693952, "image_download_size": 1162956884, "release_date": "2026-12-31"}


class NewCard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        (self.t / "bin").mkdir()
        for name in ("lsblk", "findmnt"):
            (self.t / "bin" / name).write_text(FAKE)
            (self.t / "bin" / name).chmod(0o755)
        self.keys = self.t / "authorized_keys"
        self.keys.write_text("# a comment\nssh-ed25519 AAAAC3Nza1 mark@mac-mini\n\n"
                             'from="192.168.1.0/24",no-agent-forwarding ssh-ed25519 AAAAC3Nza2 "quoted" comment\n')
        self.disks = {"disks": {
            "/dev/mmcblk0": {"size": 32 * GB, "model": "SD card", "parts": {"/dev/mmcblk0p1": "/media/mcheli/bootfs",
                                                                          "/dev/mmcblk0p2": ""}},
            "/dev/sda": {"size": 64 * GB, "tran": "usb", "parts": {"/dev/sda1": ""}},
            "/dev/sdb": {"size": 4 * GB, "tran": "usb"},
            "/dev/nvme0n1": {"size": 256 * GB, "tran": "nvme", "parts": {"/dev/nvme0n1p2": "/"}},
        }, "mounts": {"/": "/dev/nvme0n1p2"}, "parents": {"/dev/nvme0n1p2": "nvme0n1"}}

    def tearDown(self):
        self.tmp.cleanup()

    def run_card(self, *args, **env):
        e = {**os.environ, "PATH": f"{self.t}/bin:{os.environ['PATH']}", "FAKE_DISKS": json.dumps(self.disks),
             "WALL_KEYS": str(self.keys), **env}
        e.pop("WALL_CARD_ALLOW_LOOP", None)
        return subprocess.run([PI / "new-card.sh", *args], capture_output=True, text=True, timeout=30, env=e)

    def refused(self, why, *args):
        r = self.run_card(*args)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(why, r.stderr)

    def test_a_dry_run_only_tells(self):
        r = self.run_card("/dev/mmcblk0", "kitchen")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("32 GB, SD card", r.stdout)
        self.assertIn("/media/mcheli/bootfs", r.stdout)   # the partitions and what's on them
        self.assertIn("would be erased", r.stdout)
        self.assertIn("wall-kitchen", r.stdout)
        self.assertIn("--yes /dev/mmcblk0 kitchen", r.stdout)

    def test_refusals(self):
        self.refused("neither a memory card nor a USB disk", "/dev/nvme0n1", "kitchen")
        self.refused("is a part, not a whole disk", "/dev/mmcblk0p1", "kitchen")
        self.refused("under 8 GB", "/dev/sdb", "kitchen")
        self.refused("isn't a disk", "/dev/mmcblk9", "kitchen")
        self.refused("lower-case letters", "/dev/mmcblk0", "Kitchen")
        self.refused("lower-case letters", "/dev/mmcblk0", "kitchen.local")
        self.refused("usage", "/dev/mmcblk0")

    def test_not_the_disk_this_system_runs_from(self):
        self.disks["disks"]["/dev/sda"]["parts"] = {"/dev/sda1": "", "/dev/sda2": ""}
        self.disks["mounts"] = {"/": "/dev/sda2", "/boot/firmware": "/dev/sda1"}
        self.disks["parents"] = {"/dev/sda2": "sda", "/dev/sda1": "sda"}
        self.refused("holds this system (/)", "/dev/sda", "kitchen")

    def test_not_a_card_in_use_elsewhere(self):
        self.disks["disks"]["/dev/mmcblk0"]["parts"]["/dev/mmcblk0p2"] = "/srv/backup"
        self.refused("/dev/mmcblk0p2 is in use at /srv/backup", "/dev/mmcblk0", "kitchen")
        self.disks["disks"]["/dev/mmcblk0"]["parts"]["/dev/mmcblk0p2"] = "[SWAP]"
        self.refused("in use at [SWAP]", "/dev/mmcblk0", "kitchen")

    @unittest.skipIf(os.geteuid() == 0, "as root it would go on")
    def test_writing_needs_root(self):
        self.refused("run as root", "--yes", "/dev/mmcblk0", "kitchen")

    def image(self, entries):
        (self.t / "list.json").write_text(json.dumps({"os_list": entries}))
        return self.run_card("--image", WALL_OS_LIST=f"file://{self.t}/list.json")

    def test_the_image_is_the_pi5_desktop_entry(self):
        lite = {**ENTRY, "name": "Raspberry Pi OS Lite (64-bit)", "url": "lite"}
        folder = {"name": "Raspberry Pi OS (other)", "subitems": [lite]}
        r = self.image([{**ENTRY, "devices": ["pi4-64bit"], "url": "not-for-a-pi5"}, folder, ENTRY])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), [ENTRY["url"], ENTRY["extract_sha256"], "5821693952", "1162956884",
                                            "2026-12-31"])

    def test_other_presets_are_refused(self):
        r = self.image([{**ENTRY, "init_format": "rpi-preseed"}])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cloudinit-rpi", r.stderr)

    def test_user_data(self):
        r = self.run_card("--user-data", "kitchen")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], "#cloud-config")
        for want in ("hostname: wall-kitchen", "  name: mcheli", "  lock_passwd: true", "ssh_pwauth: false",
                     "timezone: America/New_York", "locale: en_US.UTF-8", "  layout: us",
                     "  sudo: ALL=(ALL) NOPASSWD:ALL", "  - [ systemctl, enable, --now, ssh ]"):
            self.assertIn(want, lines)
        # install.sh's /etc/hosts line has to survive the next start: not "manage_etc_hosts: true"
        self.assertTrue(any(line.startswith("manage_etc_hosts: localhost") for line in lines))
        keys = [json.loads(line.removeprefix("    - ")) for line in lines if line.startswith("    - ")]
        self.assertEqual(keys, ["ssh-ed25519 AAAAC3Nza1 mark@mac-mini",
                                'from="192.168.1.0/24",no-agent-forwarding ssh-ed25519 AAAAC3Nza2 "quoted" comment'])
        self.assertNotIn("passwd:", r.stdout.replace("lock_passwd", ""))

    def test_no_keys_no_card(self):
        self.keys.write_text("# nobody\n")
        self.refused("no ssh keys", "--user-data", "kitchen")


class FirstStart(unittest.TestCase):
    def test_the_unit_holds_up_the_start_of_nothing(self):
        """A oneshot after cloud-final.service is an ordering cycle (cloud-final comes after multi-user.target), and
        systemd then drops the job: seen on the first emulated start."""
        unit = (PI / "units/wall-first-start.service").read_text()
        self.assertNotIn("Type=oneshot", unit)
        self.assertNotIn("cloud-final", unit)
        self.assertIn("Restart=on-failure", unit)
        self.assertIn("ConditionPathExists=!/var/lib/wall-kiosk/first-start-done", unit)


if __name__ == "__main__":
    unittest.main()

"""The files that are installed, the tables and the live USB's reading of disks."""
import ast
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import ROOT, PC
from t3ossimilator import live
from t3ossimilator.resources import data, lock, read
from t3ossimilator.target import Problem

SRC = ROOT / "src/t3ossimilator"
PAYLOAD = SRC / "payload"


def texts():
    for path in PAYLOAD.rglob("*"):
        if path.is_file():
            try:
                yield path, path.read_text()
            except UnicodeDecodeError:
                continue


class Payload(unittest.TestCase):
    def test_hashes_match_the_lock(self):
        import hashlib
        for name, entry in lock()["files"].items():
            self.assertTrue((PAYLOAD / "t3os" / name).is_file(), name)
            found = hashlib.sha256((PAYLOAD / "t3os" / name).read_bytes()).hexdigest()
            self.assertEqual(found, entry.get("payload_sha256", entry["sha256"]), name)

    def test_scripts_parse(self):
        for path, text in texts():
            first = text.partition("\n")[0]
            if "python" in first or path.suffix == ".py":
                ast.parse(text, str(path), feature_version=(3, 10))
            elif first.startswith("#!") and "sh" in first or path.suffix == ".sh":
                shell = "bash" if "bash" in first or path.suffix == ".sh" else "sh"
                done = subprocess.run([shell, "-n", str(path)], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, f"{path}: {done.stderr}")

    @unittest.skipUnless(shutil.which("shellcheck"), "shellcheck is not installed")
    def test_shellcheck(self):
        own = [str(p) for p, t in texts() if "payload/own" in str(p) and t.startswith("#!") and "sh" in t.partition("\n")[0]]
        scripts = [str(p) for p in [*ROOT.glob("live/*.sh"), *ROOT.glob("tests/**/*.sh"), *ROOT.glob("tools/*.sh"), *ROOT.glob("site/*.sh")]]
        done = subprocess.run(["shellcheck", "-S", "warning", *own, *scripts], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_no_word_about_a_private_machine(self):
        # Names that only make sense on the PCs of one person. Keep this generic.
        pattern = re.compile(r"\b(fleet\d|gnome\d)\b|\.ts\.net|192\.168\.\d+\.[1-9]|BEGIN (RSA|OPENSSH|EC) PRIVATE|ghp_|sk-ant-|tskey-", re.I)
        for path in [*ROOT.glob("*.md"), *ROOT.glob("docs/*"), *SRC.rglob("*.py"), *SRC.rglob("*.toml"), *ROOT.glob("live/*"), *ROOT.glob("packaging/*"), *ROOT.glob("tools/*"), *ROOT.glob("site/*")]:
            if path.is_file():
                self.assertIsNone(pattern.search(path.read_text(errors="replace")), path)

    def test_nothing_is_sent_to_t3os(self):
        for path, text in texts():
            self.assertNotIn("ingest.t3.codes", text, path)

    def test_python_310_syntax(self):
        for path in [*SRC.glob("*.py"), *ROOT.glob("tools/*.py"), *ROOT.glob("tests/**/*.py")]:
            ast.parse(path.read_text(), str(path), feature_version=(3, 10))


class Tables(unittest.TestCase):
    def test_parity(self):
        done = subprocess.run([sys.executable, str(ROOT / "tools/parity.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_slim(self):
        for kind in ("candidate", "service"):
            ids = [c["id"] for c in data("slim.toml")[kind]]
            self.assertEqual(len(ids), len(set(ids)))
        for c in data("slim.toml")["candidate"]:
            self.assertTrue(c.get("orphans") or c.get("apt") or c.get("pacman"), c["id"])
            self.assertTrue(c["title"] and c["why"])

    def test_keys_are_there(self):
        for name in ("github-cli.gpg", "google-linux.asc", "tailscale.gpg"):
            self.assertGreater(len(read(f"payload/keys/{name}")), 1000)


class Live(PC):
    def test_fstab(self):
        rows = live.fstab("# x\nUUID=a / ext4 defaults 0 1\nUUID=b /boot\\040x vfat umask=0077\n\nbad\n")
        self.assertEqual([(r["source"], r["place"], r["options"]) for r in rows], [("UUID=a", "/", ["defaults"]), ("UUID=b", "/boot x", ["umask=0077"])])

    def test_names_that_can_change_are_not_used(self):
        self.assertEqual(live.find_source("/dev/sda2"), "")
        self.assertEqual(live.find_source("/dev/disk/by-uuid/x"), "/dev/disk/by-uuid/x")

    def test_roots(self):
        self.assertEqual(live.roots(self.root, "ext4"), [""])
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(live.roots(Path(empty), "ext4"), [])

    def test_btrfs_copies_are_not_systems(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            paths = ("@", "@home", "@/.snapshots/1/snapshot", "@/before-update")
            for path in paths:
                (Path(folder) / path / "etc").mkdir(parents=True)
                if path != "@home":
                    for name, text in (("os-release", "ID=arch"), ("passwd", ""), ("fstab", "UUID=a / btrfs rw,subvol=/@ 0 0\n")):
                        (Path(folder) / path / "etc" / name).write_text(text)
            listed = SimpleNamespace(stdout="".join(f"ID 1 gen 2 top level 5 path {p}\n" for p in paths))
            old, live.sh = live.sh, lambda *_, **__: listed
            try:
                self.assertEqual(live.roots(Path(folder), "btrfs"), ["@"])
            finally:
                live.sh = old

    def test_hibernated(self):
        self.assertEqual(live.hibernated([{"fstype": "ext4"}], self.root), "")
        self.assertIn("hibernated", live.hibernated([{"fstype": "swsuspend"}], self.root))
        (self.root / "swapfile").write_bytes(b"\0" * 4086 + b"SWAPSPACE2")
        self.assertEqual(live.hibernated([], self.root), "")
        (self.root / "swapfile").write_bytes(b"\0" * 4086 + b"S1SUSPEND\0")
        self.assertIn("/swapfile", live.hibernated([], self.root))

    def test_disks_below_a_partition(self):
        import json
        from types import SimpleNamespace
        from unittest import mock
        luks = {"path": "/dev/mapper/x", "children": []}
        tree = {"blockdevices": [{"path": "/dev/sda", "children": [{"path": "/dev/sda1"}, {"path": "/dev/sda2", "children": [luks]}]}, {"path": "/dev/sdb", "children": [luks]}]}
        with mock.patch.object(live, "sh", lambda *a, **k: self.assertIn("NAME", a[a.index("-o") + 1]) or SimpleNamespace(stdout=json.dumps(tree))):
            found = {d["path"]: [x["path"] for x in d["disks"]] for d in live.block_devices()}
        self.assertEqual(found["/dev/sda1"], ["/dev/sda"])
        self.assertEqual(found["/dev/mapper/x"], ["/dev/sda", "/dev/sdb"])

    def test_describe(self):
        d = {"path": "/dev/vda1", "fstype": "ext4", "uuid": "u", "size": "1", "disks": []}
        system = live.describe(d, "", self.root)
        self.assertTrue(system.supported)
        self.assertEqual((system.hostname, system.users, system.id), ("testpc", ["dev"], "u"))
        self.put("/etc/os-release", "ID=fedora\nPRETTY_NAME=Fedora\n")
        self.assertFalse(live.describe(d, "", self.root).supported)

    def test_no_code_can_destroy_a_disk(self):
        text = (SRC / "live.py").read_text()
        for word in ("mkfs", "parted", "fdisk", "wipefs", "luksFormat", "pvcreate", "lvremove", "mkswap", "e2fsck", "btrfs check", "resize", "blkdiscard", '"dd"'):
            self.assertNotIn(f'"{word}', text)

    def test_wizard_only_on_the_stick(self):
        from types import SimpleNamespace
        with self.assertRaisesRegex(Problem, "live USB"):
            live.wizard(SimpleNamespace(not_live=False))


if __name__ == "__main__":
    unittest.main()

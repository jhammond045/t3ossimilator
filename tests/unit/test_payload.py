"""The files that are installed, and the tables."""
import ast
import re
import shutil
import subprocess
import sys
import unittest

from support import ROOT
from t3ossimilator.resources import data, lock, read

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
        scripts = [str(p) for p in [*ROOT.glob("tests/**/*.sh"), *ROOT.glob("tools/*.sh"), *ROOT.glob("site/*.sh")]]
        done = subprocess.run(["shellcheck", "-S", "warning", *own, *scripts], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_no_word_about_a_private_machine(self):
        # Names that only make sense on the PCs of one person. Keep this generic.
        pattern = re.compile(r"\b(fleet\d|gnome\d)\b|\.ts\.net|192\.168\.\d+\.[1-9]|BEGIN (RSA|OPENSSH|EC) PRIVATE|ghp_|sk-ant-|tskey-", re.I)
        for path in [*ROOT.glob("*.md"), *ROOT.glob("docs/*"), *SRC.rglob("*.py"), *SRC.rglob("*.toml"), *ROOT.glob("packaging/*"), *ROOT.glob("tools/*"), *ROOT.glob("site/*")]:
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


if __name__ == "__main__":
    unittest.main()

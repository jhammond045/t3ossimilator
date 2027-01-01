"""The one-line installer, against a web server on this PC. Needs no root and changes nothing."""
import functools
import hashlib
import http.server
import os
import pty
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "site/install.sh"
PROGRAM = b"#!/usr/bin/env python3\nimport os, sys\nprint('STARTED', sys.argv[1:], 'terminal' if sys.stdin.isatty() else 'no terminal', os.path.dirname(sys.argv[0]))\nsys.exit(2)\n"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_) -> None:
        pass


@unittest.skipUnless(sys.platform == "linux" and os.uname().machine == "x86_64" and (shutil.which("curl") or shutil.which("wget")), "needs curl or wget")
class Install(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.web, self.bin, self.tmp = (Path(folder.name) / n for n in ("web", "bin", "tmp"))
        for place in (self.web, self.bin, self.tmp):
            place.mkdir()
        self.publish(PROGRAM, hashlib.sha256(PROGRAM).hexdigest())
        # Not the real sudo: the test only looks at when it is asked for.
        (self.bin / "sudo").write_text('#!/bin/sh\necho SUDO\nexec "$@"\n')
        (self.bin / "sudo").chmod(0o755)
        (self.bin / "id").write_text("#!/bin/sh\necho 1000\n")
        (self.bin / "id").chmod(0o755)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(self.web)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "TMPDIR": str(self.tmp), "T3OSSIMILATOR_FROM": f"http://127.0.0.1:{server.server_port}/"}

    def publish(self, program: bytes, digest: str) -> None:
        (self.web / "t3ossimilator").write_bytes(program)
        (self.web / "SHA256SUMS").write_text(f"{'0' * 64}  t3ossimilator_0.1.0_all.deb\n{digest}  t3ossimilator\n")

    def pipe(self, *args: str, text: "str | None" = None, **env) -> subprocess.CompletedProcess:
        """As `curl ... | sh -s -- args` without a terminal."""
        done = subprocess.run(["sh", "-s", "--", *args], input=SCRIPT.read_text() if text is None else text, capture_output=True, text=True,
                              env={**self.env, **env}, start_new_session=True, timeout=60)
        self.assertEqual(list(self.tmp.iterdir()), [], "the download must be deleted")
        return done

    def test_plan_needs_no_root_and_keeps_the_exit_code(self):
        done = self.pipe("plan", "--preset", "standard")
        self.assertIn("STARTED ['plan', '--preset', 'standard'] no terminal", done.stdout)
        self.assertNotIn("SUDO", done.stdout)
        self.assertEqual(done.returncode, 2)

    def test_changes_ask_for_root(self):
        self.assertIn("SUDO\nSTARTED ['apply', '--yes']", self.pipe("apply", "--yes").stdout)

    def test_nothing_starts_without_a_terminal_or_a_command(self):
        done = self.pipe()
        self.assertEqual(done.returncode, 1)
        self.assertIn("no terminal", done.stderr)
        self.assertNotIn("STARTED", done.stdout)

    def test_a_changed_download_does_not_start(self):
        self.publish(PROGRAM + b"#", hashlib.sha256(PROGRAM).hexdigest())
        done = self.pipe("plan")
        self.assertEqual((done.returncode, "STARTED" in done.stdout), (1, False))
        self.assertIn("damaged", done.stderr)
        self.publish(PROGRAM, "")
        self.assertEqual(self.pipe("plan").returncode, 1)
        (self.web / "SHA256SUMS").unlink()
        self.assertEqual(self.pipe("plan").returncode, 1)

    def test_a_hash_from_elsewhere(self):
        self.assertEqual(self.pipe("plan", T3OSSIMILATOR_SHA256="0" * 64).returncode, 1)
        self.assertEqual(self.pipe("plan", T3OSSIMILATOR_SHA256=hashlib.sha256(PROGRAM).hexdigest()).returncode, 2)

    def test_half_a_script_does_nothing(self):
        text = SCRIPT.read_text()
        for cut in range(0, len(text) - len('main "$@"\n'), 97):
            self.assertNotIn("STARTED", self.pipe("plan", text=text[:cut]).stdout)

    def test_questions_use_the_terminal(self):
        pid, terminal = pty.fork()
        if not pid:
            os.environ.update(self.env)
            os.execvp("sh", ["sh", "-c", f"cat '{SCRIPT}' | sh"])
        out = b""
        while True:
            try:
                data = os.read(terminal, 4096)
            except OSError:
                break
            if not data:
                break
            out += data
        os.waitpid(pid, 0)
        os.close(terminal)
        self.assertIn(b"SUDO\r\nSTARTED [] terminal", out)


if __name__ == "__main__":
    unittest.main()

"""One disposable virtual machine: an overlay on a cloud image, reached over SSH. Runs in the bench container."""
import fcntl
import os
import pty
import re
import select
import struct
import subprocess
import termios
import time
from pathlib import Path

CONFIG = """#cloud-config
hostname: {name}
disable_root: false
ssh_pwauth: true
users:
  - name: root
    ssh_authorized_keys: ["{key}"]
  - name: dev
    gecos: Dev
    shell: /bin/bash
    lock_passwd: false
    plain_text_passwd: dev-password
    groups: [{groups}]
    sudo: "ALL=(ALL:ALL) ALL"
    ssh_authorized_keys: ["{key}"]
"""


class VM:
    def __init__(self, name: str, image: Path, work: Path, port: int, memory: int = 2048, cpus: int = 3, disk: str = "24G", groups: str = "") -> None:
        self.name, self.work, self.port, self.memory, self.cpus = name, work, port, memory, cpus
        work.mkdir(parents=True, exist_ok=True)
        self.key = work / "key"
        if not self.key.exists():
            subprocess.run(["ssh-keygen", "-qt", "ed25519", "-N", "", "-f", str(self.key)], check=True)
        self.disk = work / "disk.qcow2"
        subprocess.run(["qemu-img", "create", "-qf", "qcow2", "-b", str(image), "-F", "qcow2", str(self.disk), disk], check=True)
        (work / "user-data").write_text(CONFIG.format(name=name, key=(work / "key.pub").read_text().strip(), groups=groups))
        (work / "meta-data").write_text(f"instance-id: {name}-1\nlocal-hostname: {name}\n")
        subprocess.run(["cloud-localds", str(work / "seed.iso"), str(work / "user-data"), str(work / "meta-data")], check=True)
        self.process = None
        self.before: dict = {}

    def start(self, *extra: str) -> None:
        # unsafe: a test disk may be lost in a power cut, and this is several times faster.
        command = ["qemu-system-x86_64", "-machine", "q35,accel=kvm", "-cpu", "host", "-smp", str(self.cpus), "-m", str(self.memory),
                   "-drive", f"file={self.disk},if=virtio,cache=unsafe,discard=unmap", "-drive", f"file={self.work}/seed.iso,if=virtio,media=cdrom,readonly=on",
                   "-nic", f"user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:{self.port}-:22", "-device", "virtio-rng-pci",
                   "-display", "none", "-serial", f"file:{self.work}/serial.log", "-monitor", f"unix:{self.work}/monitor,server,nowait", *extra]
        self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL)
        self.wait()

    def wait(self, seconds: int = 180) -> None:
        end = time.time() + seconds
        while time.time() < end:
            if self.process and self.process.poll() is not None:
                raise RuntimeError("the virtual machine ended")
            if self.ssh("true", timeout=8).returncode == 0:
                return
            time.sleep(1)
        raise RuntimeError(f"no SSH after {seconds} s. See {self.work}/serial.log")

    def ssh(self, script: str, user: str = "root", timeout: int = 1500, port: int = 0, input: "str | None" = None, options: tuple = ()) -> subprocess.CompletedProcess:
        command = ["ssh", "-i", str(self.key), "-p", str(port or self.port), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
                   "-o", "ConnectTimeout=5", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=15", *options, f"{user}@127.0.0.1", script]
        try:
            return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout,
                                  **({"input": input} if input is not None else {"stdin": subprocess.DEVNULL}))
        except subprocess.TimeoutExpired as late:
            return subprocess.CompletedProcess(command, 124, (late.stdout or b"").decode(errors="replace"), "timeout")

    def terminal(self, command: str, user: str = "dev") -> "Terminal":
        return Terminal(["ssh", "-tt", "-i", str(self.key), "-p", str(self.port), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                         "-o", "LogLevel=ERROR", "-o", "ServerAliveInterval=15", f"{user}@127.0.0.1", command])

    def copy(self, source: Path, place: str) -> None:
        with open(source, "rb") as f:
            subprocess.run(["ssh", "-i", str(self.key), "-p", str(self.port), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
                            "root@127.0.0.1", f"cat >{place} && chmod 755 {place}"], stdin=f, check=True)

    def reboot(self) -> None:
        before = self.ssh("cat /proc/sys/kernel/random/boot_id").stdout
        self.ssh("systemctl reboot", timeout=20)
        end = time.time() + 240
        while time.time() < end:
            now = self.ssh("cat /proc/sys/kernel/random/boot_id", timeout=8)
            if now.returncode == 0 and now.stdout and now.stdout != before:
                self.ssh("timeout 90 systemctl is-system-running --wait", timeout=100)
                return
            time.sleep(1)
        raise RuntimeError("the virtual machine did not come back after a restart")

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.ssh("sync; systemctl poweroff", timeout=15)
            try:
                self.process.wait(60)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


class Terminal:
    """A person at a terminal: reads a question, and types the answer."""

    def __init__(self, command: list) -> None:
        self.fd, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 110, 0, 0))
        self.process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        self.all = self.new = ""

    def read(self, seconds: float) -> bool:
        """Whether something came. False also at the end."""
        if not select.select([self.fd], [], [], seconds)[0]:
            return False
        try:
            text = os.read(self.fd, 65536).decode(errors="replace")
        except OSError:  # the other side is gone
            return False
        text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\r", "", text)
        self.all += text
        self.new += text
        return bool(text)

    def talk(self, answers: "list[tuple]", timeout: int = 1500) -> int:
        """Answers each question until the program ends. An answer is a text, or a function of what was printed since the last one."""
        end = time.time() + timeout
        while time.time() < end:
            if self.read(0.4):
                continue  # a question is the last thing before silence
            if self.process.poll() is not None:
                while self.read(0.2):
                    pass
                os.close(self.fd)
                return self.process.returncode
            for question, answer in answers:
                if re.search(question + r"[^\n]*: $", self.new):
                    seen, self.new = self.new, ""
                    os.write(self.fd, (answer(seen) if callable(answer) else answer).encode())
                    break
        self.process.kill()
        self.all += f"\n--- no end after {timeout} s"
        return 124


def images() -> Path:
    return Path(os.environ.get("IMAGES", "/images"))

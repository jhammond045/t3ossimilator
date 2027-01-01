"""Checks the result: that each file, package and service is as planned, and that it works."""
import base64
import json
import os
import time
from dataclasses import dataclass
from typing import Callable

from t3ossimilator.modules import SCREEN_UNITS, selected
from t3ossimilator.planner import KEEP, OK, WAIT, Engine
from t3ossimilator.target import User

GOOD, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"


@dataclass
class Check:
    name: str
    status: str
    detail: str = ""


def verify(engine: Engine) -> list[Check]:
    plan, out = engine.plan(), []
    for name in dict.fromkeys(s.module for s in plan.steps):
        steps = [s for s in plan.steps if s.module == name]
        kept = [f"{s.action.describe()} {s.state.detail}" for s in steps if s.state.status == KEEP]
        waiting = [s for s in steps if s.state.status not in (OK, KEEP, WAIT) and s.risks]
        wrong = [f"{s.action.describe()[:80]}: {s.state.detail or 'not done'}" for s in steps if s.state.status not in (OK, KEEP, WAIT) and not s.risks]
        later = [s.action.id for s in steps if s.state.status == WAIT]
        if wrong:
            out.append(Check(f"module {name}", FAIL, "; ".join(wrong)))
        elif waiting:
            out.append(Check(f"module {name}", SKIP, "needs your approval: " + ", ".join(sorted({r for s in waiting for r in s.risks}))))
        elif later:
            out.append(Check(f"module {name}", SKIP, "finishes at the next start: " + ", ".join(later)))
        else:
            out.append(Check(f"module {name}", WARN if kept else GOOD, "; ".join(kept)))
    health = engine.ctx.packages.health()
    out.append(Check("package database", FAIL if health else GOOD, health[:300]))
    if engine.target.offline:
        return out
    return out + live(engine, {s.module for s in plan.steps if s.state.status == OK} & set(selected(engine.config)))


def live(engine: Engine, on: set) -> list[Check]:
    t, out = engine.target, []
    def check(name: str, good: bool, detail: str = "", bad: str = FAIL) -> None:
        out.append(Check(name, GOOD if good else bad, "" if good else detail))
    check("network", bool(t.run("ip", "route", "show", "default").out or t.run("ip", "-6", "route", "show", "default").out), "there is no default route", WARN)
    if any(t.run("systemctl", "is-enabled", n).out.strip() == "enabled" for n in ("ssh", "sshd", "ssh.socket", "sshd.socket")):
        ports = engine.facts["ssh_ports"]
        listening = t.run("ss", "-Htln").out
        check("SSH still answers", any(f":{p} " in listening for p in ports), f"nothing listens on port {ports}")
    if "limits" in on:
        value = int(t.text("/proc/sys/fs/inotify/max_user_watches") or 0)
        check("file watch limit", value >= 524288, f"it is {value}")
    if "awake" in on:
        check("cannot sleep", t.run("systemctl", "is-enabled", "suspend.target").out.strip() == "masked", "suspend.target is not masked")
    if "sudo-nopasswd" in on and os.geteuid() == 0:
        check("sudo without a password", t.run_as(engine.user, "sudo -n true").ok, "sudo still asks. Another rule comes later")
    if "ssh-keys-only" in on and os.geteuid() == 0:
        check("SSH refuses passwords", "passwordauthentication no" in t.run("sshd", "-T").out.lower(), "sshd still allows passwords")
    if "firewall" in on and os.geteuid() == 0 and not engine.facts["firewall"]:
        check("firewall rules", "reject" in t.run("nft", "list", "table", "inet", "t3os").out, "the table inet t3os is not loaded")
    if "userns" in on:
        check("user namespaces", t.run_as(engine.user, "unshare -Ur true").ok, "unprivileged user namespaces do not work")
    if "t3code" in on and os.geteuid() in (0, engine.user.uid):
        def answers() -> bool:
            return t.run("curl", "-s", "-o", "/dev/null", "--max-time", "5", "http://127.0.0.1:3773/").ok
        check("T3 Code answers", patient(answers), "nothing answers on http://127.0.0.1:3773. See: journalctl --user -u t3code")
    if "screens" in on:
        out.append(screen(engine, engine.user))
    last = engine.history.runs()[-1:] if os.geteuid() == 0 else []
    if last and any(l.get("restart") for l in last[0].plan.get("steps", []) if l["status"] == "change") and not restarted(last[0].folder):
        out.append(Check("restart", WARN, "some changes count only after a restart of the PC"))
    return out


def patient(works: Callable[[], bool], seconds: int = 90) -> bool:
    """Tries again for a while: after a start of the PC, the services of the user need up to a minute."""
    end = time.monotonic() + seconds
    while not (good := works()) and time.monotonic() < end:
        time.sleep(2)
    return good


def restarted(folder) -> bool:
    with open("/proc/uptime") as f:
        return time.time() - float(f.read().split()[0]) > (folder / "journal.jsonl").stat().st_mtime


def screen(engine: Engine, user: User) -> Check:
    """Asks the MCP server for a screenshot of a new private screen, as an agent does."""
    if os.geteuid() not in (0, user.uid):
        return Check("agent screen", SKIP, "needs root")
    units: list[str] = []
    def started() -> bool:
        units[:] = engine.target.run_as(user, "systemctl --user is-active " + " ".join(SCREEN_UNITS), timeout=20).out.split()
        return not {"activating", "inactive"} & set(units)
    patient(started)
    if units != ["active"] * len(SCREEN_UNITS):
        return Check("agent screen", FAIL, f"services: {dict(zip(SCREEN_UNITS, units or ['no user manager'] * 4))}")
    messages = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "verify", "version": "1"}}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "screenshot", "arguments": {}}}]
    lines = "\n".join(json.dumps(m) for m in messages)
    script = f"{{ cat <<'JSON'\n{lines}\nJSON\nsleep 12; }} | timeout 40 python3 /usr/local/lib/t3os/desktop_mcp.py"
    result = engine.target.run_as(user, script, timeout=60)
    for line in result.out.splitlines():
        try:
            reply = json.loads(line)
        except ValueError:
            continue
        if reply.get("id") == 2:
            for item in reply.get("result", {}).get("content", []):
                if item.get("type") == "image":
                    picture = base64.b64decode(item["data"])
                    size = (int.from_bytes(picture[16:20], "big"), int.from_bytes(picture[20:24], "big"))
                    return Check("agent screen", GOOD if picture[:4] == b"\x89PNG" else FAIL, f"screenshot of {size[0]}x{size[1]}")
            return Check("agent screen", FAIL, json.dumps(reply)[:300])
    return Check("agent screen", FAIL, (result.err or "no answer")[-300:])

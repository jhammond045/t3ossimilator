"""Files, journal, drift, rollback, packages, approvals."""
import json
import os
import subprocess
import unittest

from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

from support import PC, FakeTarget, Result
from t3ossimilator import actions, cli, slim
from t3ossimilator.config import Config, parse, render
from t3ossimilator.distros import detect
from t3ossimilator.journal import History
from t3ossimilator.modules import MODULES, RISKS, selected
from t3ossimilator.target import Problem


class Files(PC):
    def context(self, reset=False):
        return actions.Context(self.target, self.packages, History(self.target).managed(), set(), reset)

    def do(self, action):
        ctx = self.context()
        run = History(self.target).start({}, {})
        run.append({"event": "begin", "n": 0, "module": "m", "id": action.id, "kind": action.kind, **action.begin(ctx, run)})
        run.append({"event": "end", "n": 0, "after": action.apply(ctx, run)})
        return run

    def undo(self, run, force=False):
        return actions.undo(self.context(), run, run.records()[0], set(), force)

    def test_new_file_and_undo(self):
        action = actions.File(id="a", path="/etc/new/a.conf", content=b"x\n", mode=0o600)
        self.assertEqual(action.check(self.context()).status, "change")
        run = self.do(action)
        self.assertEqual(self.get("/etc/new/a.conf"), "x\n")
        self.assertEqual(os.stat(self.root / "etc/new/a.conf").st_mode & 0o777, 0o600)
        self.assertEqual(action.check(self.context()).status, "ok")
        self.assertEqual(self.undo(run), "")
        self.assertFalse((self.root / "etc/new/a.conf").exists())

    def test_old_content_comes_back(self):
        self.put("/etc/a", "old\n").chmod(0o640)
        run = self.do(actions.File(id="a", path="/etc/a", content=b"new\n"))
        self.assertEqual(self.undo(run), "")
        self.assertEqual(self.get("/etc/a"), "old\n")
        self.assertEqual(os.stat(self.root / "etc/a").st_mode & 0o777, 0o640)

    def test_later_change_stays(self):
        action = actions.File(id="a", path="/etc/a", content=b"ours\n")
        run = self.do(action)
        self.put("/etc/a", "theirs\n")
        self.assertEqual(action.check(self.context()).status, "keep")
        self.assertEqual(action.check(self.context(reset=True)).status, "change")
        self.assertIn("was changed after the run", self.undo(run))
        self.assertEqual(self.get("/etc/a"), "theirs\n")
        self.undo(run, force=True)
        self.assertFalse((self.root / "etc/a").exists())

    def test_removed_file_stays_removed(self):
        action = actions.File(id="a", path="/etc/a", content=b"ours\n")
        self.do(action)
        (self.root / "etc/a").unlink()
        self.assertEqual(action.check(self.context()).status, "keep")

    def test_link_of_the_owner_stays(self):
        (self.root / "etc/a").symlink_to("elsewhere")
        self.assertEqual(actions.File(id="a", path="/etc/a", content=b"x").check(self.context()).status, "keep")

    def test_block_keeps_the_rest(self):
        self.put("/home/dev/.bashrc", "alias a=b\n")
        action = actions.Block(id="p", path="/home/dev/.bashrc", content=b"export X=1", first=True)
        run = self.do(action)
        self.assertTrue(self.get("/home/dev/.bashrc").endswith("alias a=b\n"))
        self.assertIn("export X=1", self.get("/home/dev/.bashrc"))
        self.put("/home/dev/.bashrc", self.get("/home/dev/.bashrc") + "alias c=d\n")
        self.assertEqual(action.check(self.context()).status, "ok")
        self.assertEqual(self.undo(run), "")
        self.assertEqual(self.get("/home/dev/.bashrc"), "alias a=b\nalias c=d\n")

    def test_block_in_markdown(self):
        self.put("/etc/notes.md", "# Mine\n")
        run = self.do(actions.Block(id="n", path="/etc/notes.md", content=b"@/etc/x.md", comment="<!--"))
        self.assertEqual(self.get("/etc/notes.md"), "# Mine\n<!-- >>> t3ossimilator n -->\n@/etc/x.md\n<!-- <<< t3ossimilator n -->\n")
        self.undo(run)
        self.assertEqual(self.get("/etc/notes.md"), "# Mine\n")

    def test_json_keeps_settings(self):
        self.put("/etc/s.json", '{"model": "x", "env": {"A": "1"}, "deny": ["a"]}')
        self.do(actions.Json(id="j", path="/etc/s.json", settings={"model": "y", "env": {"A": "2", "B": "3"}, "deny": ["b"]}))
        self.assertEqual(json.loads(self.get("/etc/s.json")), {"model": "x", "env": {"A": "1", "B": "3"}, "deny": ["a", "b"]})

    def test_broken_json_is_not_touched(self):
        self.put("/etc/s.json", "{oops")
        self.assertEqual(actions.Json(id="j", path="/etc/s.json", settings={"a": 1}).check(self.context()).status, "keep")

    def test_lines_of_an_installer_go_and_the_owners_stay(self):
        from t3ossimilator.target import User
        user = User("dev", os.getuid(), os.getgid(), "/home/dev", "/bin/bash")
        self.put("/home/dev/.bashrc", "a\nb\n")
        ctx = self.context()
        before = actions.shell_files(ctx, user)
        self.put("/home/dev/.bashrc", "a\n. tool-first\nb\n\n# tool\nexport T=1\n")
        self.put("/home/dev/.zshrc", "export T=1\n")
        edits = actions.shell_edits(before, actions.shell_files(ctx, user))
        self.put("/home/dev/.bashrc", self.get("/home/dev/.bashrc") + "alias mine=1\n")
        self.assertEqual(actions.undo_edits(ctx, edits), [])
        self.assertEqual(self.get("/home/dev/.bashrc"), "a\nb\nalias mine=1\n")
        self.assertFalse((self.root / "home/dev/.zshrc").exists())

    def test_new_folders_go_and_used_ones_stay(self):
        one = self.do(actions.File(id="a", path="/etc/new/deep/a", content=b"x"))
        self.undo(one)
        self.assertFalse((self.root / "etc/new").exists())
        (self.root / "etc/empty").mkdir()
        two = self.do(actions.File(id="a", path="/etc/empty/a", content=b"x"))
        self.undo(two)
        self.assertTrue((self.root / "etc/empty").exists())
        three = self.do(actions.File(id="a", path="/etc/new/a", content=b"x"))
        self.put("/etc/new/theirs", "x")
        self.undo(three)
        self.assertTrue((self.root / "etc/new/theirs").exists())

    def test_recover_script_works_alone(self):
        self.put("/etc/a b", "old\n")
        self.do(actions.File(id="a", path="/etc/a b", content=b"new\n"))
        runs = History(self.target).runs()
        script = runs[-1].folder / "recover.sh"
        text = script.read_text().replace('chown "$4"', ': "$4"')  # the test is not root
        script.write_text(text)
        subprocess.run(["sh", str(script), str(self.root)], check=True, capture_output=True)
        self.assertEqual(self.get("/etc/a b"), "old\n")

    def test_half_a_journal_line(self):
        run = self.do(actions.File(id="a", path="/etc/a", content=b"x"))
        with open(run.folder / "journal.jsonl", "a") as f:
            f.write('{"event": "beg')
        self.assertEqual(len(History(self.target).active()), 1)

    def test_paths_stay_in_the_folder_of_the_test(self):
        (self.root / "etc/out").symlink_to("/")
        (self.root / "etc/up").symlink_to("../../../../..")
        for path in ("/etc/out/etc/a", "/etc/up/etc/a", "/etc/../../../etc/a"):
            self.assertEqual(self.target.path(path), self.root.resolve() / "etc/a")


class Runs(PC):
    def test_apply_twice_then_rollback(self):
        before = self.files()
        config = {"preset": "minimal", "disable": ["base-tools", "time-sync"]}
        engine, run, failed = self.apply(**config)
        self.assertEqual(failed, [])
        self.assertIn("etc/sysctl.d/90-t3os.conf", self.files())
        again = self.engine(**config).plan()
        self.assertEqual([s.action.describe() for s in again.todo if s.module != "t3ossimilator"], [])
        left, failed = self.engine().rollback([run], set(), lambda t: None)
        self.assertEqual((left, failed), ([], []))
        self.assertEqual(self.files(), before)

    def test_packages_come_and_go(self):
        had = dict(self.packages.have)
        engine = self.engine(preset="none", enable=["base-tools"])
        engine.distro.packages["base"] = ["git", "jq", "not-there"]
        run, failed = engine.apply(engine.plan(), lambda t: None)
        self.assertEqual(failed, [])
        self.assertLessEqual({"git", "git-lib", "jq"}, set(self.packages.have))
        self.engine().rollback([run], set(), lambda t: None)
        self.assertEqual(self.packages.have, had)

    def test_rollback_keeps_what_others_need(self):
        engine = self.engine(enable=["base-tools"])
        engine.distro.packages["base"] = ["git", "jq"]
        run, _ = engine.apply(engine.plan(), lambda t: None)
        self.packages.have["tool-of-the-owner"] = "1"
        self.packages.needs["tool-of-the-owner"] = ["git"]
        left, _ = self.engine().rollback([run], set(), lambda t: None)
        self.assertTrue(any("still needed" in text for text in left), left)
        self.assertIn("git", self.packages.have)
        self.assertNotIn("jq", self.packages.have)

    def test_rollback_of_many_packages_asks_seldom(self):
        many = [f"lib{i}-dev" for i in range(400)]
        self.packages.source.update({n: "1" for n in many})
        engine = self.engine(enable=["base-tools"])
        engine.distro.packages["base"] = ["libc6-dev", *many]
        self.packages.source["libc6-dev"] = "1"
        run, _ = engine.apply(engine.plan(), lambda t: None)
        self.packages.needs["editor"] = ["lib7-dev"]  # a package from before the run needs it now
        asked = []
        real = self.packages.preview_remove
        self.packages.preview_remove = lambda names: asked.append(1) or real(names)
        left, _ = self.engine().rollback([run], set(), lambda t: None)
        self.assertLess(len(asked), 30)
        self.assertEqual([n for n in many if n in self.packages.have], ["lib7-dev"])
        self.assertNotIn("libc6-dev", self.packages.have)
        self.assertIn("editor", self.packages.have)

    def test_risks_wait_for_an_approval(self):
        for name, risk in (("sudo-nopasswd", "security-sudo"), ("awake", "always-on"), ("crash-restart", "restarts")):
            plan = self.engine(enable=[name]).plan()
            self.assertTrue(plan.waiting, name)
            self.assertFalse([s for s in plan.todo if s.module == name], name)
            self.assertEqual({r for s in plan.waiting for r in s.risks}, {risk})
            self.assertTrue([s for s in self.engine(enable=[name], approve=[risk]).plan().todo if s.module == name])

    def test_desktop_tools_wait_for_claude_in_the_same_run(self):
        def test(**config):
            return next(s.action.test for s in self.engine(enable=["screens", "agents"], **config).plan().steps if s.action.id == "claude-mcp")
        self.assertIn("! command -v claude", test())
        self.assertNotIn("! command -v claude", test(approve=["remote-installers"]))

    def test_default_changes_no_security_setting(self):
        for preset in ("minimal", "standard"):
            risky = {r for m in selected(Config(preset=preset)) for r in MODULES[m].risks}
            self.assertFalse({r for r in risky if r.startswith("security-") or r == "network-exposure"}, preset)
        self.assertEqual(Config().approve, [])

    def test_the_digest_follows_the_plan(self):
        one, two = self.engine(preset="minimal"), self.engine(preset="minimal")
        self.assertEqual(one.digest(one.plan()), two.digest(two.plan()))
        other = self.engine(preset="minimal", disable=["limits"])
        self.assertNotEqual(one.digest(one.plan()), other.digest(other.plan()))

    def test_t3os_itself_is_refused(self):
        self.put("/var/lib/t3os/history.jsonl", "")
        with self.assertRaisesRegex(Problem, "already runs t3os"):
            self.engine()

    def test_it_asks_which_user(self):
        self.put("/etc/passwd", self.get("/etc/passwd") + "two:x:1001:1001::/home/two:/bin/bash\n")
        with self.assertRaisesRegex(Problem, "several users"):
            self.engine(user="")


class Guided(PC):
    """The questions, with the answers that a person types."""

    def guided(self, *answers: str) -> "tuple[int, str]":
        self.put("/run/keep", "")
        self.target.answers |= {"systemd-run": Result(0, "", ""), "nft": Result(0, "", ""), "systemctl daemon-reload": Result(0, "", "")}
        text, typed = StringIO(), iter(answers)

        def answer(question: str) -> str:
            text.write(question + "\n")
            return next(typed)
        with redirect_stdout(text), mock.patch("builtins.input", answer), mock.patch("sys.stdin.isatty", lambda: True), mock.patch.dict(os.environ, {"SUDO_USER": "dev"}):
            code = cli.cmd_guided(self.target, cli.parser().parse_args([]))
        self.assertEqual(list(typed), [], text.getvalue())
        return code, text.getvalue()

    def test_a_firewall_change_says_how_to_confirm(self):
        number = str(list(MODULES).index("firewall") + 1)
        code, text = self.guided("1", number, "", "y", "n", "n", "y")
        self.assertEqual(code, 0, text)
        self.assertIn("Without it, the old settings come back after 5 minutes.", text)
        self.assertTrue([c for c in self.target.ran if c.startswith("systemd-run") and "--on-active=300" in c])
        self.assertIn("security-firewall", self.get("/etc/t3ossimilator/config.toml"))

    def test_no_changes_nothing(self):
        before = self.files()
        code, text = self.guided("1", "", "n", "n", "n")
        self.assertIn("Nothing was changed.", text)
        self.assertEqual({k: v for k, v in self.files().items() if not k.startswith("run/")}, before)

    def test_a_second_guarded_run_waits_for_the_first(self):
        self.target.answers["systemctl is-active t3ossimilator-guard.timer"] = Result(0, "active\n", "")
        engine = self.engine(enable=["firewall"], approve=["security-firewall"])
        with self.assertRaisesRegex(Problem, "still wait"):
            engine.apply(engine.plan(), lambda text: None)


class Slimming(PC):
    def run_slim(self, *names, approved=()):
        return self.apply(slim=list(names), approve_removals=list(approved))

    def test_needs_every_name(self):
        engine, run, _ = self.run_slim("cups", approved=["cups"])
        self.assertIsNone(run, "there is nothing else to do, so there is no run")
        self.assertEqual(engine.plan().missing_removals, ["printer-app"])
        self.assertIn("cups", self.packages.have)

    def test_removes_and_restores(self):
        had = dict(self.packages.have)
        _, run, failed = self.run_slim("cups", approved=["cups", "printer-app"])
        self.assertEqual(failed, [])
        self.assertEqual(set(had) - set(self.packages.have), {"cups", "printer-app"})
        self.engine().rollback([run], set(), lambda t: None)
        self.assertEqual(self.packages.have, had)

    def test_protected_never_goes(self):
        for name in ("openssh-server", "base-files"):
            with self.assertRaisesRegex(Problem, "protected"):
                self.run_slim(name, approved=list(self.packages.have))
            self.assertIn(name, self.packages.have)

    def test_the_shell_of_a_package_account_is_no_login(self):
        self.put("/usr/bin/git-shell", "")
        self.put("/bin/bash", "")
        self.packages.owner = lambda path: {"/usr/bin/git-shell": "git", "/bin/bash": "bash"}.get(path, "")
        passwd = self.root / "etc/passwd"
        passwd.write_text(passwd.read_text() + "git:x:971:971:git daemon user:/:/usr/bin/git-shell\n")
        used = slim.in_use(actions.Context(self.target, self.packages))
        self.assertIn("bash", used)
        self.assertNotIn("git", used)

    def test_what_a_protected_package_needs_stays(self):
        self.packages.needs["openssh-server"] = ["editor"]
        with self.assertRaisesRegex(Problem, "protected"):
            self.run_slim("editor", approved=["editor", "openssh-server"])

    def test_late_dependency_stops_the_removal(self):
        remove = actions.Remove(id="r", names=["cups"])
        with self.assertRaisesRegex(Problem, "would now also remove printer-app"):
            remove.apply(actions.Context(self.target, self.packages), None)

    def test_protected_services(self):
        for unit in ("ssh.service", "NetworkManager.service", "tailscaled", "systemd-logind.service"):
            with self.assertRaisesRegex(Problem, "protected"):
                self.engine(slim_services=[unit]).plan()

    def test_the_login_screen_is_a_desktop_and_stays(self):
        from t3ossimilator.facts import login_screen
        self.assertEqual(login_screen(self.target), "")
        for place in ("display-manager.service", "graphical.target.wants/greetd.service"):
            link = self.root / "etc/systemd/system" / place
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to("/usr/lib/systemd/system/greetd.service")
            self.assertEqual(login_screen(self.target), "/usr/lib/systemd/system/greetd.service")
            link.unlink()

    def test_patterns_protect_the_access(self):
        for distro, names in {"debian": ["openssh-server", "systemd", "linux-image-amd64", "grub-efi-amd64", "network-manager", "sudo", "tailscale", "docker-ce"],
                              "arch": ["openssh", "systemd", "linux", "limine", "networkmanager", "sudo", "tailscale", "docker"]}.items():
            from support import RELEASES
            self.put("/etc/os-release", RELEASES[distro])
            self.packages.have = {n: "1" for n in names}
            self.packages.changed()
            found = slim.protected(actions.Context(self.target, self.packages), detect(self.target))
            self.assertEqual(set(found), set(names), distro)


class Distros(PC):
    def test_each_is_known(self):
        from support import RELEASES
        for name, family in (("debian", "apt"), ("ubuntu", "apt"), ("arch", "pacman"), ("omarchy", "pacman")):
            self.put("/etc/os-release", RELEASES[name])
            distro = detect(self.target)
            self.assertEqual((distro.id, distro.family), (name, family))
            for group in ("base", "screens", "chrome", "tailscale", "firewall", "mdns"):
                self.assertTrue(distro.group(group), f"{name} {group}")
            self.assertFalse([n for n in distro.notes if "not one of the tested" in n])

    def test_derivative_says_that_nobody_tested_it(self):
        from support import RELEASES
        self.put("/etc/os-release", RELEASES["mint"])
        distro = detect(self.target)
        self.assertEqual(distro.id, "ubuntu")
        self.assertTrue(any("Nobody tested" in n for n in distro.notes))

    def test_unknown_is_refused(self):
        from support import RELEASES
        self.put("/etc/os-release", RELEASES["fedora"])
        with self.assertRaisesRegex(Problem, "not supported"):
            detect(self.target)

    def test_a_file_adds_one(self):
        self.put("/etc/os-release", "ID=mydistro\nVERSION_ID=1\n")
        self.put("/etc/t3ossimilator/distros.d/mydistro.toml", 'inherits = "debian"\nname = "Mine"\ntested = ["1"]\n[packages]\nchrome = ["chromium"]\n')
        distro = detect(self.target)
        self.assertEqual((distro.name, distro.group("chrome")), ("Mine", ["chromium"]))
        self.assertIn("openssh-*", distro.protected)


class Configs(unittest.TestCase):
    def test_round_trip(self):
        config = Config("dev", "full", ["swap"], ["awake"], ["security-ssh"], {"swap": {"size_gib": 4}}, ["cups"], ["modem"], ["cups", "x"])
        self.assertEqual(parse(render(config)), config)

    def test_mistakes(self):
        for text, words in (("presett = 'x'", "unknown setting"), ("enable = 'x'", "must be a list"), ("version = 2", "version = 1"), ("[slim]\ngo = []", "slim.go"), ("a = ", "config.toml")):
            with self.assertRaisesRegex(Problem, words):
                parse(text)
        for config, words in ((Config(preset="huge"), "unknown preset"), (Config(enable=["x"]), "unknown module"), (Config(approve=["all"]), "unknown approval"),
                              (Config(options={"swap": {"size_gib": "4"}}), "must be a int"), (Config(enable=["swap"], disable=["swap"]), "in enable and in disable")):
            with self.assertRaisesRegex(Problem, words):
                config.check(MODULES, RISKS)

    def test_modules_name_known_risks(self):
        for m in MODULES.values():
            self.assertLessEqual(set(m.risks), set(RISKS), m.id)


class Backends(unittest.TestCase):
    def backend(self, cls, answers):
        target = FakeTarget("/nonexistent")
        target.answers = {k: Result(0, v, "") for k, v in answers.items()}
        return cls(target)

    def test_apt(self):
        from t3ossimilator.packages import Apt
        apt = self.backend(Apt, {
            "apt-get -s install": "Inst jq (1.7 Debian:13 [amd64])\nInst git [1:2.40] (1:2.47 Debian:13 [amd64]) []\nRemv old [1]\nConf jq (1.7)\n",
            "apt-get -s remove": "Remv cups:amd64 [2.4]\nRemv printer-app [1]\n",
            "apt-cache policy": "jq:\n  Installed: (none)\n  Candidate: 1.7\nnope:\n  Installed: (none)\n  Candidate: (none)\n"})
        preview = apt.preview_install(["jq"])
        self.assertEqual((preview.install, preview.remove), ({"jq": "1.7", "git": "1:2.47"}, ["old"]))
        self.assertEqual(apt.preview_remove(["cups"]).remove, ["cups", "printer-app"])
        self.assertEqual(apt.available(["jq", "nope"]), {"jq"})
        self.assertEqual(len(apt.target.ran), 3)
        apt.preview_install(["jq"])
        self.assertEqual(len(apt.target.ran), 3, "a second question must not run apt again")
        apt.changed()
        apt.preview_install(["jq"])
        self.assertEqual(len(apt.target.ran), 4)

    def test_pacman_never_syncs(self):
        from t3ossimilator.packages import Pacman
        pacman = self.backend(Pacman, {"pacman -S ": "jq 1.7\noniguruma 6.9\n", "pacman -Q": "base 3\n", "pacman -Si": "Name : jq\nConflicts With : None\n"})
        self.assertEqual(pacman.preview_install(["jq"]).install, {"jq": "1.7", "oniguruma": "6.9"})
        pacman.install(["jq"])
        pacman.refresh()
        self.assertFalse([c for c in pacman.target.ran if "-Sy" in c])


if __name__ == "__main__":
    unittest.main()

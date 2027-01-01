#!/usr/bin/env python3
"""Makes docs/PARITY.md from src/t3ossimilator/data/parity.toml, and checks the table.

  tools/parity.py            write docs/PARITY.md
  tools/parity.py --check    fail if the table has a hole or the document is old (CI)

After a new t3os release: tools/sync_upstream.py, then this. It names each new file that no feature covers.
"""
import fnmatch
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from t3ossimilator.modules import MODULES, RISKS  # noqa: E402
from t3ossimilator.resources import data, distro_files, lock  # noqa: E402

DOC = ROOT / "docs/PARITY.md"
SITE = ROOT / "site/index.html"
WORDS = {"same": "same", "adapted": "adapted", "optin": "opt-in", "native": "built in", "none": "–", "gap": "**gap**"}
WORKS = ("same", "adapted", "optin")
NO_TEST = {"terminals", "screens-tailnet", "battery"}  # said openly in the document


def status(feature: dict, distro: str) -> str:
    return feature["status"].get(distro) or feature["status"].get("all", "?")


def problems(table: dict, scenarios: set) -> list[str]:
    bad = []
    names = {p.removesuffix(".toml") for p in distro_files()}
    if set(table["distros"]) != names:
        bad.append(f"distros: the table has {sorted(table['distros'])}, data/distros has {sorted(names)}")
    release = [f["path"] if isinstance(f, dict) else f for f in lock()["files"]]
    overlay = {p for p in release if p.startswith(("etc/", "usr/")) and p not in ("usr/local/bin/t3os-doctor", "usr/local/share/t3os/install-linux-user.sh")} | set(lock()["not_used"])
    covered: dict[str, str] = {}
    for f in table["feature"]:
        for pattern in f["upstream"]:
            hits = fnmatch.filter(overlay, pattern)
            if not hits:
                bad.append(f"{f['id']}: {pattern} is not in t3os {lock()['version']}")
            for hit in hits:
                if hit in covered:
                    bad.append(f"{hit} is in {covered[hit]} and in {f['id']}")
                covered[hit] = f["id"]
        for m in f["modules"]:
            if m not in MODULES and m not in ("slim", "live"):
                bad.append(f"{f['id']}: there is no module {m}")
        for d in table["distros"]:
            if status(f, d) not in WORDS:
                bad.append(f"{f['id']}: {d} has the status {status(f, d)}")
        states = {status(f, d) for d in table["distros"]}
        if states & set(WORKS) and not f["tests"] and f["id"] not in NO_TEST:
            bad.append(f"{f['id']}: no test")
        if states - {"same", "native"} and not f["difference"]:
            bad.append(f"{f['id']}: say what is different")
        bad += [f"{f['id']}: there is no test {t}" for t in f["tests"] if t not in scenarios]
    bad += [f"no feature covers {p}" for p in sorted(overlay - set(covered))]
    bad += [f"no feature has the module {m}" for m in MODULES if not any(m in f["modules"] for f in table["feature"])]
    return bad


def document(table: dict) -> str:
    release = lock()
    distros = table["distros"]
    out = ["<!-- Made by tools/parity.py from src/t3ossimilator/data/parity.toml. Do not edit. -->", "# What you get of t3os, for each distribution", "",
           f"Compared with [t3os {release['version']}](https://github.com/pingdotgg/t3os/releases/tag/{release['tag']}) "
           f"(commit `{release['commit'][:12]}`). Each file of its overlay belongs to one row below; a check in CI keeps it that way.", "",
           "- **same**: the files of t3os, or the same behavior", "- **adapted**: the same benefit in another way",
           "- **opt-in**: there, and off until you enable it or accept its risk", "- **built in**: the distribution has it by itself",
           "- **–**: does not apply, or is left out on purpose", "- **gap**: t3os has it, and this does not", "",
           "| Part of t3os | " + " | ".join(distros.values()) + " | Module |", "|---|" + "---|" * (len(distros) + 1)]
    for f in table["feature"]:
        out.append(f"| [{f['title']}](#{f['id']}) | " + " | ".join(WORDS[status(f, d)] for d in distros) + " | " + (", ".join(f"`{m}`" for m in f["modules"]) or "–") + " |")
    counts = {d: {w: sum(status(f, d) == w for f in table["feature"]) for w in WORDS} for d in distros}
    out += ["", "| | " + " | ".join(WORDS[w].strip("*") if w != "none" else "does not apply" for w in WORDS) + " |", "|---|" + "---|" * len(WORDS)]
    out += [f"| {name} | " + " | ".join(str(counts[d][w]) for w in WORDS) + " |" for d, name in distros.items()]
    gaps = [f for f in table["feature"] if any(status(f, d) == "gap" for d in distros)]
    out += ["", "## Gaps", ""]
    for f in gaps:
        where = [name for d, name in distros.items() if status(f, d) == "gap"]
        out.append(f"- **{f['title']}** ({'everywhere' if len(where) == len(distros) else ', '.join(where)}): {f['difference']}")
    out += ["", "## Differences, files and tests", ""]
    for f in table["feature"]:
        out += [f'<a id="{f["id"]}"></a>', f"### {f['title']}", ""]
        if f["difference"]:
            out += [f["difference"], ""]
        if f["tests"]:
            out.append("- Tests: " + ", ".join(f"`{t}`" for t in f["tests"]) + " (tests/vm)")
        elif f["id"] in NO_TEST:
            out.append("- Tests: none. It needs hardware or accounts that the test machines do not have.")
        if f["upstream"]:
            out.append("- Files of t3os: " + ", ".join(f"`{p}`" for p in f["upstream"]))
        risks = sorted({r for m in f["modules"] if m in MODULES for r in MODULES[m].risks})
        if risks:
            out.append("- Needs `--approve`: " + ", ".join(f"`{r}`" for r in risks))
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def home_page(table: dict, page: str) -> str:
    """The home page with the same numbers."""
    rows = []
    for d, name in table["distros"].items():
        states = [status(f, d) for f in table["feature"]]
        gaps, none = states.count("gap"), states.count("none")
        rows.append(f"        <tr><td>{name}</td><td>{len(states) - gaps - none}</td><td>{gaps}</td><td>{none}</td></tr>\n")
    start, rest = page.split("<!-- parity -->\n")
    return start + "<!-- parity -->\n" + "".join(rows) + "<!-- /parity -->" + rest.split("<!-- /parity -->")[1]


def main() -> int:
    table = data("parity.toml")
    scenarios = {"standard", "full", "slim", "wifi", "live"}
    bad = problems(table, scenarios)
    text = document(table)
    if "--check" in sys.argv:
        if not DOC.exists() or DOC.read_text() != text:
            bad.append("docs/PARITY.md is old: run tools/parity.py")
        if SITE.read_text() != home_page(table, SITE.read_text()):
            bad.append("site/index.html is old: run tools/parity.py")
    elif not bad:
        DOC.write_text(text)
        SITE.write_text(home_page(table, SITE.read_text()))
    for line in bad:
        print(f"parity: {line}", file=sys.stderr)
    print(f"{len(table['feature'])} features, {len(MODULES)} modules, {len(RISKS)} risks, t3os {lock()['version']}: {'ok' if not bad else f'{len(bad)} problems'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

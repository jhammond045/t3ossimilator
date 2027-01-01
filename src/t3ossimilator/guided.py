"""The guided mode: questions, a preview, and a separate yes for each risk."""
from t3ossimilator import slim, ui
from t3ossimilator.config import Config
from t3ossimilator.modules import MODULES, RISKS, selected
from t3ossimilator.planner import Engine
from t3ossimilator.target import Problem, Target, who_runs_this


def choose_user(target: Target, config: Config) -> None:
    users = [u.name for u in target.users()]
    if not users:
        raise Problem("this system has no normal user account. Create one first")
    default = config.user or (who_runs_this() if who_runs_this() in users else users[0])
    while config.user not in users or len(users) > 1:
        config.user = ui.ask(f"Which account do agents use? ({', '.join(users)})", default)
        if config.user in users:
            return
        print("There is no such account.")


def choose_modules(config: Config) -> None:
    ui.title("How much of t3os do you want?")
    print("  1  minimal    tools, limits and notes for agents. Nothing that runs all the time")
    print("  2  standard   and agent screens, Claude Code, Codex, T3 Code, a browser. The PC stays awake")
    print("  3  full       and the security and power choices of t3os. It asks about each one")
    presets = {"1": "minimal", "2": "standard", "3": "full"}
    names = {v: k for k, v in presets.items()}
    while (answer := ui.ask("Number", names.get(config.preset, "2"))) not in presets:
        pass
    if presets[answer] != config.preset:
        config.preset, config.enable, config.disable = presets[answer], [], []
    while True:
        on = selected(config)
        ui.title("Modules")
        for number, m in enumerate(MODULES.values(), 1):
            sign = ui.paint("[x]", "green") if m.id in on else "[ ]"
            risk = ui.paint(f"  ({', '.join(sorted(m.risks))})", "yellow") if m.risks else ""
            print(f"  {number:>2} {sign} {m.title}{risk}")
        answer = ui.ask("A number turns it on or off. `?<number>` explains it. Enter goes on")
        if not answer:
            return
        explain, answer = answer.startswith("?"), answer.lstrip("?").strip()
        if not answer.isdigit() or not 1 <= int(answer) <= len(MODULES):
            continue
        m = list(MODULES.values())[int(answer) - 1]
        if explain:
            print(ui.wrap(f"{m.gives} {m.costs}", "     "))
            for risk in sorted(m.risks):
                print(ui.wrap(f"{risk}: {RISKS[risk]}", "     "))
        else:
            toggle(config, m.id, m.id in on)


def toggle(config: Config, name: str, on: bool) -> None:
    for names in (config.enable, config.disable):
        if name in names:
            names.remove(name)
    if (name in selected(config)) == on:
        (config.disable if on else config.enable).append(name)


def approve_risks(config: Config, risks: list) -> None:
    """One question for each risk. The default is always no."""
    for risk in risks:
        if risk in config.approve or risk not in RISKS:
            continue
        users = [MODULES[m].title for m in selected(config) if risk in MODULES[m].risks]
        ui.title(f"{risk}" + (f", for: {', '.join(users)}" if users else ""))
        print(ui.wrap(RISKS[risk], "  "))
        if ui.yes("  Accept this?"):
            config.approve.append(risk)


def choose_slimming(engine: Engine) -> None:
    config = engine.config
    if not ui.yes("\nLook for packages and services that this PC may not need? Nothing goes without your yes"):
        return
    wanted = {n for s in engine.plan().steps if s.action.kind == "install" for n in s.action.names}
    found = slim.candidates(engine.ctx, engine.distro, engine.facts, wanted)
    for c in found:
        ui.title(f"{c.title}  ({ui.size(c.size)})")
        print(ui.wrap(f"{c.why}.", "  "))
        if c.signs:
            print(ui.paint(ui.wrap("Maybe in use: " + "; ".join(c.signs) + ".", "  "), "yellow"))
        if c.blocked:
            print(ui.wrap(f"It stays. {c.blocked}", "  "))
            continue
        extra = [n for n in c.goes if n not in c.packages]
        print(ui.wrap(f"Packages: {' '.join(c.packages)}", "  "))
        if extra:
            print(ui.paint(ui.wrap(f"These depend on them and go too: {' '.join(extra)}", "  "), "yellow"))
        if ui.yes(f"  Remove these {len(c.goes)} packages?"):
            config.slim = sorted({*config.slim, c.id})
            config.approve_removals = sorted({*config.approve_removals, *c.goes})
    for s in slim.services(engine.ctx, engine.facts):
        note = f" ({'; '.join(s.signs)})" if s.signs else ""
        if ui.yes(f"\n{s.why}: {' '.join(s.units)}{note}\n  Turn this service off? It stays installed"):
            config.slim_services = sorted({*config.slim_services, s.id})
    if not found:
        print("Nothing found that this program knows.")


def questions(target: Target, config: Config) -> Engine:
    choose_user(target, config)
    engine = Engine(target, config, save_config=True)
    ui.title(f"{engine.distro.name} {engine.distro.version} on {engine.facts['hostname']}, for {config.user}")
    for note in engine.distro.notes:
        print(ui.wrap(note, "  "))
    choose_modules(config)
    approve_risks(config, sorted({r for s in engine.plan().waiting for r in s.risks}))
    choose_slimming(engine)
    return Engine(target, config, save_config=True)

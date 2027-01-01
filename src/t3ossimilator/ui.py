"""Text for a person, on any terminal, also on a serial console."""
import os
import shutil
import sys
import textwrap

COLORS = {"red": 31, "green": 32, "yellow": 33, "blue": 34, "pink": 95, "gray": 90, "bold": 1}
MARKS = {"ok": ("green", "ok"), "change": ("blue", "change"), "keep": ("yellow", "keep"), "later": ("gray", "later"), "warn": ("yellow", "WARN"),
         "fail": ("red", "FAIL"), "skip": ("gray", "skip"), "ask": ("yellow", "APPROVE")}


def paint(text: str, color: str) -> str:
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return text
    return f"\033[{COLORS[color]}m{text}\033[0m"


def mark(status: str) -> str:
    color, text = MARKS[status]
    return paint(f"{text:<8}", color)


def title(text: str) -> None:
    print(f"\n{paint(text, 'bold')}")


def wrap(text: str, indent: str = "") -> str:
    width = min(shutil.get_terminal_size((100, 30)).columns, 110)
    return textwrap.fill(text, width, initial_indent=indent, subsequent_indent=indent, break_long_words=False, break_on_hyphens=False)


def ask(question: str, default: str = "") -> str:
    try:
        return input(f"{question}{f' [{default}]' if default else ''}: ").strip() or default
    except EOFError:
        return default


def yes(question: str, default: bool = False) -> bool:
    while True:
        answer = ask(f"{question} ({'Y/n' if default else 'y/N'})").lower()
        if answer in ("", "y", "yes", "n", "no"):
            return default if not answer else answer[0] == "y"


def size(number: int) -> str:
    return f"{number / (1 << 30):.1f} GiB" if number >= 1 << 30 else f"{number / (1 << 20):.0f} MiB"

"""No page shows a `heartline` command or option that does not exist.

The user guide's commands are run (tests/test_guide.py) and some reference pages check their output
(tests/test_docs.py). This test is the net under all the rest: every line of a code block, in every
page and the README, that starts with `heartline` (or `$ heartline`, or `uv run heartline`) is
walked down the real command tree, and every `--option` on it must be one that command, or the
root, has.

The three history pages (the backlog, the worklog and decisions.md) are left out: they record what
was true when each item was written, including commands that were later renamed or removed.
"""

import re
from pathlib import Path

import pytest
import typer.main

from heartline.cli import app

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
HISTORY = {"backlog.md", "worklog.md", "decisions.md"}

COMMAND = re.compile(r"^(?:\$ )?(?:uv run )?(heartline(?:\s.*)?)$")


def code_lines(path: Path) -> list[str]:
    """The lines inside fenced blocks, so prose that mentions a command is not read as one."""
    inside, found = False, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            inside = not inside
        elif inside:
            found.append(line)
    return found


def commands_in(path: Path) -> list[str]:
    lines = (match[1] for line in code_lines(path) if (match := COMMAND.match(line.strip())))
    return [re.sub(r"\s+#\s.*$", "", line).strip() for line in lines]


def pages() -> list[Path]:
    pages = [*DOCS.glob("*.md"), *(DOCS / "guide").glob("*.md"), ROOT / "README.md"]
    return sorted(p for p in pages if p.name not in HISTORY)


CASES = [(path, command) for path in pages() for command in commands_in(path)]
ROOT_COMMAND = typer.main.get_command(app)


def options_of(command) -> set[str]:
    names = set()
    for param in command.params:
        names |= {*param.opts, *param.secondary_opts}
    return names


def walk(line: str):
    """The command a line reaches and every `--option` it uses, from the real command tree."""
    command, used = ROOT_COMMAND, []
    for token in line.split()[1:]:
        token = token.strip("[]").rstrip(".")
        if token.startswith("--"):
            used.append(token.split("=")[0])
        elif hasattr(command, "commands") and token in command.commands:
            command = command.commands[token]
    return command, used


def test_the_pages_have_commands_to_check():
    assert len(CASES) > 60
    assert {path.name for path, _ in CASES} >= {"cli.md", "durations.md", "README.md", "install.md"}


@pytest.mark.parametrize(("path", "line"), CASES, ids=[f"{p.name}: {c}"[:100] for p, c in CASES])
def test_the_command_and_its_options_exist(path, line):
    command, used = walk(line)
    known = options_of(command) | options_of(ROOT_COMMAND) | {"--help"}
    assert [option for option in used if option not in known] == [], f"{path.name}: {line}"
    # A line that stops at a group (`heartline privacy`) shows no command, unless it asks for help
    # or the group runs on its own (`heartline durations` has `compare` beside it).
    if hasattr(command, "commands") and not command.invoke_without_command:
        assert {"--version", "--help"} & set(used), f"{path.name}: {line} stops at a group"


def test_a_made_up_option_is_caught():
    command, used = walk("heartline sessions --nonexistent 3")
    assert used == ["--nonexistent"]
    assert "--nonexistent" not in options_of(command) | options_of(ROOT_COMMAND)


def test_a_made_up_command_is_not_followed():
    command, _ = walk("heartline nothing --json")
    assert command is ROOT_COMMAND

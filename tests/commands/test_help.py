"""The help is Markdown, so a paragraph wrapped in the source is wrapped again to the terminal.

Typer's default help keeps the line breaks of a docstring, which leaves a ragged paragraph at any
width but the one the source was wrapped to. `make_app` turns on Markdown, and these tests read
the help at a very wide terminal, where each paragraph has to be a single line.
"""

import inspect
import re
from itertools import pairwise

import pytest
from typer.main import get_command
from typer.testing import CliRunner

from commands.tree import COMMANDS
from heartline.cli import app

WIDE = CliRunner(env={"COLUMNS": "1000"})


def helps() -> dict[str, str]:
    """The help text of every command and group by its words, the root as the empty string."""
    found = {}

    def walk(command, words):
        found[" ".join(words)] = command.help or ""
        for name, sub in getattr(command, "commands", {}).items():
            walk(sub, (*words, name))

    walk(get_command(app), ())
    return found


def seams(text: str) -> list[str]:
    """The two words either side of each line break inside a paragraph of `text`."""
    found = []
    for paragraph in inspect.cleandoc(text).split("\n\n"):
        lines = [line.replace("`", "") for line in paragraph.split("\n")]
        found += [f"{a.split()[-1]} {b.split()[0]}" for a, b in pairwise(lines)]
    return found


def test_the_walk_sees_the_commands_and_some_wrapped_help():
    assert set(COMMANDS) <= set(helps())
    assert sum(len(seams(text)) for text in helps().values()) >= 10


@pytest.mark.parametrize("words", helps())
def test_a_paragraph_wrapped_in_the_source_is_one_line_in_the_help(words):
    output = WIDE.invoke(app, [*words.split(), "--help"]).output
    for seam in seams(helps()[words]):
        assert seam in output, f"{seam!r} is split across lines in `heartline {words} --help`"


def panels() -> dict[str, list[str]]:
    """The commands of each box of `heartline --help`, the boxes in the order they print: Typer
    lists a box where its first command comes, and the commands in registration order."""
    found: dict[str, list[str]] = {}
    for name, command in get_command(app).commands.items():
        found.setdefault(command.rich_help_panel or "Commands", []).append(name)
    return found


def test_every_command_is_in_a_box_and_the_first_box_is_the_way_in():
    found = panels()
    assert "Commands" not in found, f"a command without a box: {found['Commands']}"
    assert next(iter(found.values())) == ["synth", "import"]
    assert sum(len(names) for names in found.values()) == len(get_command(app).commands)


def test_help_prints_the_boxes_in_that_order_with_the_way_in_before_the_reading_commands():
    output = CliRunner(env={"COLUMNS": "80"}).invoke(app, ["--help"]).output
    places = [output.index(f" {title} ") for title in panels()]
    assert places == sorted(places)
    names = re.findall(r"^│ (\w+) ", output, re.MULTILINE)  # a wrapped line starts with spaces
    assert [name for name in names if name in get_command(app).commands][:3] == [
        "synth",
        "import",
        "days",
    ]


def test_no_option_has_a_negative_twin():
    """`--flag/--no-flag` prints two names in the options box and the first one is cut at 80
    columns (`--exclude-browse…`). A flag that is off by default is just `--flag`."""
    found = []

    def walk(command, words):
        found.extend((*words, option.name) for option in command.params if option.secondary_opts)
        for name, sub in getattr(command, "commands", {}).items():
            walk(sub, (*words, name))

    walk(get_command(app), ())
    assert not found


@pytest.mark.parametrize("words", helps())
def test_no_option_or_default_is_cut_in_the_help_at_80_columns(words):
    output = CliRunner(env={"COLUMNS": "80"}).invoke(app, [*words.split(), "--help"]).output
    assert "…" not in output

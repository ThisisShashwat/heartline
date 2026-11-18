"""docs/cli.md lists which command takes which of the shared options, as the command tree has it."""

from pathlib import Path

from commands.tree import COMMANDS

DOC = Path(__file__).parents[2] / "docs" / "cli.md"
START, END = "<!-- cli:start -->", "<!-- cli:end -->"
OPTIONS = {"db": "--db", "subject": "--subject", "tz": "--tz", "as_json": "--json"}


def command_table() -> str:
    heads = " | ".join(f"`{flag}`" for flag in OPTIONS.values())
    rows = [f"| command | {heads} |", "|---|---|---|---|---|"]
    for words, params in sorted(COMMANDS.items()):
        marks = " | ".join("yes" if name in params else "" for name in OPTIONS)
        rows.append(f"| `{words}` | {marks} |")
    return "\n".join(rows)


def doc_table() -> str:
    text = DOC.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text.count(START) == 1, "the table start marker is missing"
    assert text.count(END) == 1, "the table end marker is missing"
    return text.split(START)[1].split(END)[0].strip()


def test_the_table_in_the_doc_is_the_command_tree():
    assert doc_table() == command_table(), (
        "docs/cli.md is out of date: regenerate its table from the command tree"
    )

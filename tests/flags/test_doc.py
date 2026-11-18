"""docs/flags.md lists every registered flag with its registered text."""

from pathlib import Path

from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags

DOC = Path(__file__).parents[2] / "docs" / "flags.md"
START, END = "<!-- flags:start -->", "<!-- flags:end -->"


def registry_table() -> str:
    rows = ["| flag | what the evidence shows | could also be | parameters |", "|---|---|---|---|"]
    for flag in all_flags():
        params = "<br>".join(f"`{p.name}` = {p.default:g}: {p.help}" for p in flag.params)
        rows.append(f"| `{flag.id}` | {flag.description} | {flag.caveat} | {params} |")
    return "\n".join(rows)


def doc_table() -> str:
    text = DOC.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text.count(START) == 1, "the table start marker is missing"
    assert text.count(END) == 1, "the table end marker is missing"
    return text.split(START)[1].split(END)[0].strip()


def test_the_table_in_the_doc_is_the_registry_table():
    assert doc_table() == registry_table(), (
        "docs/flags.md is out of date: regenerate its table from the registry"
    )


def test_the_doc_carries_the_fixed_sentence():
    assert NOT_A_VERDICT in DOC.read_text(encoding="utf-8")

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


def looking_table() -> str:
    """The second table: each flag's role, the unit its evidence is in and where to look next."""
    rows = ["| flag | role | unit | what to look at next |", "|---|---|---|---|"]
    for flag in all_flags():
        rows.append(f"| `{flag.id}` | {flag.role} | {flag.unit} | {flag.look_next} |")
    return "\n".join(rows)


def doc_table(start: str = START, end: str = END) -> str:
    text = DOC.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text.count(start) == 1, f"the marker {start} is missing"
    assert text.count(end) == 1, f"the marker {end} is missing"
    return text.split(start)[1].split(end)[0].strip()


def test_the_table_in_the_doc_is_the_registry_table():
    assert doc_table() == registry_table(), (
        "docs/flags.md is out of date: regenerate its table from the registry"
    )


def test_the_table_of_roles_units_and_where_to_look_is_the_registry_table():
    assert doc_table("<!-- look:start -->", "<!-- look:end -->") == looking_table(), (
        "docs/flags.md is out of date: regenerate its second table from the registry"
    )


def test_the_doc_carries_the_fixed_sentence():
    assert NOT_A_VERDICT in DOC.read_text(encoding="utf-8")

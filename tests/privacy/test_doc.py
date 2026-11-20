"""docs/privacy.md is checked against the code it describes (backlog T058).

The tables, the lists and the examples on the page are read back and compared with `fields.CLASSES`,
`export.TREATMENTS`, `pseudonymize.TAGS`, `scan.PATTERNS` and the pseudonymiser itself, and the
numbers the prose states are compared with the constants they come from. The page fails these tests
when the code moves on without it.
"""

import re
from contextlib import closing
from pathlib import Path

import pytest
import typer

from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.features.groups import all_features
from heartline.model.time import EPOCH_MAX, EPOCH_MIN
from heartline.privacy.export import TREATMENTS
from heartline.privacy.fields import CLASSES
from heartline.privacy.pseudonymize import DEFAULT_BRANCHES, PLAIN_EXTENSION, TAGS, Pseudonymizer
from heartline.privacy.salt import SALT_BYTES, salt_id
from heartline.privacy.scan import COMMON_SEGMENTS, MIN_NEEDLE, PATTERNS
from heartline.report.build import build_report
from heartline.report.markdown import render_markdown
from heartline.report.prose import redacted_banner
from report.named import stored

ROOT = Path(__file__).parents[2]
DOC = ROOT / "docs" / "privacy.md"
TEXT = DOC.read_text(encoding="utf-8")
DEMO_SALT = bytes(range(32))


def block(name: str) -> str:
    found = re.search(rf"<!-- {name}:start -->\n(.*?)<!-- {name}:end -->", TEXT, re.DOTALL)
    assert found, f"no {name} block in docs/privacy.md"
    return found[1]


def table(name: str) -> list[list[str]]:
    """The body rows of the table in the block, each cell with its backticks taken off."""
    lines = block(name).strip().splitlines()
    return [
        [cell.strip().strip("`") for cell in line.strip("|").split(" | ")] for line in lines[2:]
    ]


def test_the_column_table_is_the_classes_and_treatments_of_the_code():
    expected = [
        [column, str(CLASSES["heartbeats"][column]), TREATMENTS[column]] for column in TREATMENTS
    ]
    assert table("columns") == expected


def test_the_tag_table_is_the_pseudonymiser_s():
    assert table("tags") == [[field, f"{tag}-"] for field, tag in TAGS.items()]


def test_every_example_is_what_the_pseudonymiser_gives():
    assert DEMO_SALT.hex() in TEXT
    p = Pseudonymizer(DEMO_SALT)
    how = {
        "a file": lambda v: p.entity(v, "file"),
        "a file on Windows": lambda v: p.entity(v, "file"),
        "a URL": lambda v: p.entity(v, "url"),
        "a project": lambda v: p.whole("project", v),
        "a branch": lambda v: p.whole("branch", v),
        "a branch on the allow-list": lambda v: p.whole("branch", v),
        "a machine": lambda v: p.whole("machine", v),
        "the subject": lambda v: p.whole("subject", v),
        "a run id": lambda v: p.whole("run_id", v),
        "a user agent": p.user_agent,
    }
    rows = table("examples")
    assert [what for what, _, _ in rows] == list(how)
    for what, before, after in rows:
        assert how[what](before) == after, what


def test_the_pattern_list_is_the_scans():
    listed = [line.removeprefix("- ") for line in block("patterns").strip().splitlines()]
    assert listed == list(PATTERNS)


@pytest.mark.parametrize(
    "stated",
    [
        f"{SALT_BYTES} random bytes",
        f"{len(salt_id(DEMO_SALT))} hex characters of the salt's SHA-256",
        f"{len(COMMON_SEGMENTS)} folder names",
        f"{MIN_NEEDLE} characters",
        f"{len(all_features())} feature values",
        f"from {EPOCH_MIN:,} up to but not including {EPOCH_MAX:,}",
        "at most 10 letters or digits",
        "32 or more hex digits",
        "40 or more characters",
        "first 16 hex characters",
    ],
)
def test_a_number_the_prose_states_is_the_one_in_the_code(stated):
    assert stated in TEXT


def test_the_constants_behind_the_prose_numbers_are_these():
    assert PLAIN_EXTENSION.pattern == r"\.[A-Za-z0-9]{0,10}"
    assert len(Pseudonymizer(DEMO_SALT).token("project", "x")) == 16
    assert any("{32,}" in pattern for pattern in PATTERNS.values())
    assert any("{40,}" in pattern for pattern in PATTERNS.values())


def test_the_allow_listed_branches_are_the_code_s():
    for branch in DEFAULT_BRANCHES:
        assert f"`{branch}`" in TEXT


def options_of(command) -> set[str]:
    return {opt for param in command.params for opt in param.opts}


def option_names() -> set[str]:
    """Every option of the commands the page is about."""
    root = typer.main.get_command(app)
    commands = [root.commands["privacy"].commands[name] for name in ("init", "export", "scan")] + [
        root.commands["features"].commands["export"],
        root.commands["report"],
    ]
    return set().union(*map(options_of, commands))


def test_the_report_options_listed_are_the_commands_and_each_is_an_option_of_report():
    lines = block("report-options").splitlines()
    listed = [line.removeprefix("- ").split(": ")[0].strip("`") for line in lines]
    expected = ["--redact", "--salt-file", "--subject-label", "--keep-branch"]
    assert listed == [*expected, "--shift-weeks", "--whole-seconds"]
    assert set(listed) <= options_of(typer.main.get_command(app).commands["report"])


def test_the_notice_shown_is_the_one_the_code_writes():
    banner = redacted_banner(salt_id(DEMO_SALT), DEFAULT_BRANCHES, False, True, False)
    with closing(stored()) as con:
        report = build_report(con, None, EngineParams())
    written = render_markdown(report, banner).split("\n\n")[1]
    assert block("notice").strip() == written


def test_every_option_the_page_names_exists():
    named = set(re.findall(r"--[a-z][a-z-]*", TEXT))
    assert named - option_names() == set()
    assert {"--raw", "--shift-weeks", "--whole-seconds", "--subject-label"} <= named


def test_every_file_the_page_names_exists():
    found = re.findall(r"`([\w/.-]+\.(?:py|md))`", TEXT)
    named = [name for name in found if not name.startswith("/")]  # an example's path is no file
    assert named
    folders = [ROOT, ROOT / "src" / "heartline", ROOT / "docs"]
    missing = [name for name in named if not any((folder / name).exists() for folder in folders)]
    assert missing == []


def test_every_link_goes_to_a_page_that_exists():
    links = re.findall(r"\]\(([\w.-]+\.md)\)", TEXT)
    assert links
    assert [link for link in links if not (ROOT / "docs" / link).exists()] == []

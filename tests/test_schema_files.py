"""The JSON Schema files, `heartline schema` and the compatibility rule (T091).

The files in src/heartline/schemas are generated from the models by scripts/dump_schemas.py and
committed, so a model that changes without its file changing fails here. A second test holds a
change to the rule: a key that is gone or retyped, or one that was always there and may now be
missing, needs a new major version in the schema string, and a new major needs a line in the
changelog (and in decisions.md, where the repository has that page). The documents the docs show
are validated against their schemas.
"""

import json
import re
import runpy
import subprocess
from pathlib import Path

import jsonschema
import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.schemas.registry import ENTRIES
from schema_compat import ACCEPTED, breaking_changes, unaccepted

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
SCHEMAS = ROOT / "src" / "heartline" / "schemas"
SCRIPT = ROOT / "scripts" / "dump_schemas.py"
BASELINE = ROOT / "tests" / "schema_baseline"
FIX = "run `uv run python scripts/dump_schemas.py`"
HISTORY = {"backlog.md", "worklog.md", "decisions.md"}
START, END = "<!-- schemas:start -->", "<!-- schemas:end -->"

runner = CliRunner(env={"COLUMNS": "200"})


def committed(name: str) -> dict:
    return json.loads((SCHEMAS / f"{name}.json").read_text(encoding="utf-8"))


def schema_string(document: dict) -> str:
    return document["properties"]["schema"]["const"]


def test_the_committed_files_are_the_registry_and_nothing_else():
    assert {p.stem for p in SCHEMAS.glob("*.json")} == {e.name for e in ENTRIES}


def test_every_committed_schema_is_what_its_model_gives(tmp_path):
    runpy.run_path(str(SCRIPT), run_name="dump")["main"](tmp_path)
    for entry in ENTRIES:
        made = (tmp_path / f"{entry.name}.json").read_text(encoding="utf-8")
        assert (SCHEMAS / f"{entry.name}.json").read_text(encoding="utf-8") == made, (
            f"{entry.name}.json is out of date: {FIX}"
        )


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda entry: entry.name)
def test_a_schema_file_names_its_schema_and_requires_the_key(entry):
    document = committed(entry.name)
    assert schema_string(document) == entry.schema
    assert document["title"] == entry.schema
    assert "schema" in document["required"]
    assert "default" not in document["properties"]["schema"]
    jsonschema.Draft202012Validator.check_schema(document)


# --- the compatibility rule --------------------------------------------------------------------

BASE = {
    "type": "object",
    "properties": {
        "schema": {"const": "heartline.x/1"},
        "total": {"type": "number"},
        "rows": {"type": "array", "items": {"$ref": "#/$defs/Row"}},
        "note": {"anyOf": [{"type": "string"}, {"type": "null"}]},
    },
    "required": ["schema", "total", "rows", "note"],
    "$defs": {
        "Row": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "n": {"type": "integer"}},
            "required": ["name", "n"],
        }
    },
}


def changed(edit) -> dict:
    document = json.loads(json.dumps(BASE))
    edit(document)
    return document


def test_a_new_key_or_a_wider_choice_breaks_nobody():
    assert not breaking_changes(BASE, BASE)
    assert not breaking_changes(
        BASE, changed(lambda d: d["properties"].update(extra={"type": "string"}))
    )
    nested = changed(lambda d: d["$defs"]["Row"]["properties"].update(more={"type": "number"}))
    assert not breaking_changes(BASE, nested)
    wider = changed(lambda d: d["properties"]["note"]["anyOf"].append({"type": "integer"}))
    assert not breaking_changes(BASE, wider)
    was_optional = changed(lambda d: d["required"].remove("note"))
    assert not breaking_changes(was_optional, BASE)  # a key that became always present


def test_a_key_that_is_gone_is_a_break():
    gone = changed(lambda d: d["properties"].pop("total"))
    assert sorted(breaking_changes(BASE, gone)) == ["$.total is gone", "$.total? is gone"]
    inner = changed(lambda d: d["$defs"]["Row"]["properties"].pop("n"))
    assert any("$.rows[].n is gone" in line for line in breaking_changes(BASE, inner))


def test_a_key_that_changed_type_is_a_break():
    retyped = changed(lambda d: d["properties"]["total"].update(type="string"))
    assert breaking_changes(BASE, retyped) == ["$.total was number and is string"]
    inner = changed(lambda d: d["$defs"]["Row"]["properties"]["n"].update(type="string"))
    assert breaking_changes(BASE, inner) == ["$.rows[].n was integer and is string"]
    narrower = changed(lambda d: d["properties"]["note"]["anyOf"].pop())
    assert any("$.note" in line for line in breaking_changes(BASE, narrower))


def test_a_key_that_may_now_be_missing_is_a_break():
    optional = changed(lambda d: d["required"].remove("total"))
    assert breaking_changes(BASE, optional) == ["$.total was always there and may now be missing"]


def test_a_renamed_key_is_a_removal_and_a_new_key():
    renamed = changed(lambda d: d["properties"].update(sum=d["properties"].pop("total")))
    assert any("$.total is gone" in line for line in breaking_changes(BASE, renamed))


def head_version(name: str) -> dict | None:
    """The file as the last commit has it, or None when git, the commit or the file is not there."""
    path = f"src/heartline/schemas/{name}.json"
    try:
        found = subprocess.run(
            ["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    return json.loads(found.stdout) if found.returncode == 0 else None


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda entry: entry.name)
def test_a_schema_that_lost_or_retyped_a_key_has_a_new_major_version(entry):
    """The committed file is the baseline: against the last commit's, a break needs the major in
    the schema string to have changed. Run before a commit, which is when it can still be undone."""
    before = head_version(entry.name)
    if before is None:
        pytest.skip("no earlier version of this file to compare with")
    after = committed(entry.name)
    broken = unaccepted(entry.name, breaking_changes(before, after))
    assert not broken or schema_string(before) != schema_string(after), (
        f"{entry.name}: {'; '.join(broken)}; bump the major version in the registry "
        "(docs/schemas.md) and write the line the changelog needs"
    )


@pytest.mark.skipif(
    not BASELINE.is_dir(),
    reason="no release has been frozen yet: docs/releasing.md says how, at the release",
)
def test_a_schema_that_lost_or_retyped_a_key_since_the_release_has_a_new_major_version():
    """The stronger baseline (T094): the schema files as they were at the last release, copied into
    tests/schema_baseline by `scripts/dump_schemas.py tests/schema_baseline`. Unlike the last
    commit's file, it does not move with every commit, so a break made in two small steps is still
    a break."""
    broken = broken_since(BASELINE)
    assert not broken, "bump the major version of each (docs/schemas.md):\n" + "\n".join(broken)


def broken_since(folder: Path) -> list[str]:
    """One line for each committed schema that lost or retyped a key since the copy in `folder`
    without its major version changing."""
    broken = []
    for entry in ENTRIES:
        frozen = folder / f"{entry.name}.json"
        if not frozen.is_file():
            continue  # a document added since the release has nothing to break
        before, after = json.loads(frozen.read_text(encoding="utf-8")), committed(entry.name)
        lost = unaccepted(entry.name, breaking_changes(before, after))
        if lost and schema_string(before) == schema_string(after):
            broken.append(f"{entry.name}: {'; '.join(lost)}")
    return broken


@pytest.mark.skipif(not BASELINE.is_dir(), reason="no release has been frozen yet")
@pytest.mark.parametrize(("name", "line"), ACCEPTED, ids=lambda part: part.split(" was")[0])
def test_an_accepted_break_is_still_a_break_of_the_release(name, line):
    """An entry of `ACCEPTED` that the frozen copy no longer disagrees with is stale: remove it."""
    frozen = json.loads((BASELINE / f"{name}.json").read_text(encoding="utf-8"))
    assert line in breaking_changes(frozen, committed(name))


def test_an_accepted_break_is_not_hidden_by_another_one_in_the_same_schema():
    assert (
        unaccepted("cohort-table", ["$.window|array[] was number and is anyOf(null, number)"]) == []
    )
    assert unaccepted("cohort-table", ["$.rows is gone"]) == ["$.rows is gone"]
    assert unaccepted("days", ["$.window|array[] was number and is anyOf(null, number)"]) != []


def test_the_release_baseline_catches_a_break_and_lets_a_new_major_through(tmp_path):
    runpy.run_path(str(SCRIPT), run_name="not_main")["main"](tmp_path)
    assert broken_since(tmp_path) == []
    # The frozen copy had a key that the committed schema has not: that key has been removed.
    path = tmp_path / "report.json"
    frozen = json.loads(path.read_text(encoding="utf-8"))
    frozen["properties"]["a_key_the_release_had"] = {"type": "string"}
    frozen["required"].append("a_key_the_release_had")
    path.write_text(json.dumps(frozen), encoding="utf-8")
    (found,) = broken_since(tmp_path)
    assert found.startswith("report: ")
    assert "$.a_key_the_release_had is gone" in found
    # The same change under a new major is allowed.
    frozen["properties"]["schema"]["const"] = "heartline.report/0"
    path.write_text(json.dumps(frozen), encoding="utf-8")
    assert broken_since(tmp_path) == []


def test_freezing_writes_every_schema_into_a_folder_that_need_not_exist(tmp_path):
    folder = tmp_path / "new" / "baseline"
    runpy.run_path(str(SCRIPT), run_name="not_main")["main"](folder)
    assert sorted(p.name for p in folder.glob("*.json")) == sorted(
        p.name for p in SCHEMAS.glob("*.json")
    )
    assert (folder / "report.json").read_bytes() == (SCHEMAS / "report.json").read_bytes()


def majors_above_one() -> list[str]:
    """`heartline.<name>/<major>` for every major of every name above 1."""
    return [
        f"heartline.{entry.name}/{major}"
        for entry in ENTRIES
        for major in range(2, entry.major + 1)
    ]


def test_a_major_above_one_has_its_line_in_the_changelog():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    for text in majors_above_one():
        assert text in changelog, f"CHANGELOG.md has no line for {text}"


@pytest.mark.skipif(
    not (DOCS / "decisions.md").is_file(),
    reason="decisions.md is a working note of the repository's own history, not in a public copy",
)
def test_a_major_above_one_has_its_line_in_decisions():
    decisions = (DOCS / "decisions.md").read_text(encoding="utf-8")
    for text in majors_above_one():
        assert text in decisions, f"decisions.md has no line for {text}"


# --- the docs ----------------------------------------------------------------------------------

BLOCK = re.compile(r"```text\n(.*?)```", re.DOTALL)


def documents_in_the_docs():
    """(page, document) for each fenced text block that is a JSON object with a `schema` key, after
    the line that names the command (`$ heartline ...`) or the request (`GET ...`)."""
    pages = [*DOCS.glob("*.md"), *(DOCS / "guide").glob("*.md")]
    for page in sorted(p for p in pages if p.name not in HISTORY):
        for block in BLOCK.findall(page.read_text(encoding="utf-8")):
            body = "\n".join(
                line for line in block.splitlines() if not line.startswith(("$ ", "GET "))
            )
            try:
                document = json.loads(body)
            except ValueError:
                continue
            if isinstance(document, dict) and "schema" in document:
                yield page.name, document


def test_every_document_the_docs_show_validates_against_its_schema():
    by_string = {entry.schema: entry.name for entry in ENTRIES}
    seen = 0
    for page, document in documents_in_the_docs():
        assert document["schema"] in by_string, f"{page}: {document['schema']} is not registered"
        schema = committed(by_string[document["schema"]])
        jsonschema.Draft202012Validator(schema).validate(document)
        seen += 1
    assert seen >= 5, "the docs show fewer documents than they did"


# --- the page and the command ------------------------------------------------------------------


def registry_table() -> str:
    rows = ["| schema | model | produced by |", "|---|---|---|"]
    for entry in sorted(ENTRIES, key=lambda e: e.name):
        sources = ", ".join(f"`{s}`" for s in entry.sources)
        rows.append(f"| `{entry.schema}` | `{entry.model.rpartition(':')[2]}` | {sources} |")
    return "\n".join(rows)


def test_the_table_in_docs_schemas_is_the_registry():
    text = (DOCS / "schemas.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text.count(START) == 1
    assert text.count(END) == 1
    held = text.split(START)[1].split(END)[0].strip()
    assert held == registry_table(), (
        f"docs/schemas.md is out of date; its table is:\n{registry_table()}"
    )


def test_the_compatibility_rule_is_stated_in_docs_schemas():
    text = (DOCS / "schemas.md").read_text(encoding="utf-8")
    rule = "a new optional key keeps the major version; a removed, renamed or retyped key bumps it"
    assert rule in text.lower()
    assert "CHANGELOG" in text


def test_schema_lists_every_name_with_its_major_and_source():
    result = runner.invoke(app, ["schema", "--list"])
    assert result.exit_code == 0, result.output
    for entry in ENTRIES:
        assert entry.schema in result.output
    assert "heartline days --json" in result.output
    assert "GET /api/health" in result.output
    assert runner.invoke(app, ["schema"]).output == result.output


@pytest.mark.parametrize("asked", ["days", "heartline.days/1"])
def test_schema_prints_the_committed_file_by_name_or_by_string(asked):
    result = runner.invoke(app, ["schema", asked])
    assert result.exit_code == 0, result.output
    assert result.output == (SCHEMAS / "days.json").read_text(encoding="utf-8")


def test_an_unknown_schema_is_an_error_line():
    result = runner.invoke(app, ["schema", "nope"])
    assert isinstance(result.exception, SystemExit)
    assert result.exit_code == 1
    assert result.output.startswith("error: no schema 'nope'")
    assert "--list" in result.output

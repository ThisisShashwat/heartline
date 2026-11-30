"""Every JSON heartline prints names its schema, and the registry knows it (T090).

The walk is over the command tree and the API's routes, so a new `--json` or a new endpoint that
nobody registered fails here. The registry's own rules (unique names, a model that holds the name
it is listed under) and a run of the commands whose JSON no other test names the schema of come
with it.
"""

import json
import re
from pathlib import Path

import jsonschema
import pytest
from typer.testing import CliRunner

from commands.tree import COMMANDS
from heartline.cli import app
from heartline.schemas.registry import ENTRIES, by_source, model_class
from heartline.web.app import create_app

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
EXAMPLES = DOCS / "examples"
runner = CliRunner(env={"COLUMNS": "200"})

EXEMPT_ROUTES = {
    "GET /api/subjects": (
        "a top-level list that the dashboard reads as a list; wrapping it in an object that "
        "names its schema changes the client too (backlog T090a)"
    ),
}


def routes() -> set[str]:
    """`GET /api/...` for every API operation, from the OpenAPI document the app serves."""
    paths = create_app(Path("unused.duckdb")).openapi()["paths"]
    return {
        f"{method.upper()} {path}"
        for path, operations in paths.items()
        if path.startswith("/api")
        for method in operations
    }


def test_every_command_that_prints_json_has_a_registered_schema():
    json_commands = {words for words, params in COMMANDS.items() if "as_json" in params}
    registered = set(by_source())
    assert json_commands <= registered, sorted(json_commands - registered)


def test_every_api_route_has_a_registered_schema_or_a_reason_not_to():
    registered = set(by_source())
    unregistered = routes() - registered - set(EXEMPT_ROUTES)
    assert not unregistered, sorted(unregistered)
    assert set(EXEMPT_ROUTES) <= routes(), "an exemption for a route that is gone"
    assert not set(EXEMPT_ROUTES) & registered, "an exemption for a route that is registered"


def test_every_registered_source_is_a_command_a_route_or_a_file():
    commands = {words for words, params in COMMANDS.items() if "as_json" in params}
    for source in by_source():
        assert source in commands | routes() | {"file"}, source


def test_a_name_and_a_source_belong_to_one_entry():
    names = [entry.name for entry in ENTRIES]
    assert len(set(names)) == len(names)
    sources = [source for entry in ENTRIES for source in entry.sources]
    assert len(set(sources)) == len(sources)
    assert all(entry.sources for entry in ENTRIES)


def test_a_schema_string_is_heartline_name_slash_major():
    for entry in ENTRIES:
        assert re.fullmatch(r"heartline\.[a-z]+(?:[.-][a-z]+)*/[1-9][0-9]*", entry.schema)


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda entry: entry.name)
def test_the_model_of_an_entry_holds_the_name_it_is_listed_under(entry):
    model = model_class(entry)
    field = model.model_fields["schema_"]
    assert field.alias == "schema"
    assert field.default == entry.schema


# --- the commands, run -------------------------------------------------------------------------


@pytest.fixture(scope="module")
def day_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("schemas") / "day.duckdb"
    made = runner.invoke(
        app, ["import", str(EXAMPLES / "synthetic-day.json"), "--subject", "me", "--db", str(path)]
    )
    assert made.exit_code == 0, made.output
    return path


def printed(*args):
    result = runner.invoke(app, [str(a) for a in args])
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def test_each_command_prints_the_schema_it_is_registered_under(day_db, cohort, tmp_path):
    listing = EXAMPLES / "synthetic-listing.json"
    runs = [
        ("durations", ["durations", "--db", day_db]),
        ("durations compare", ["durations", "compare", "hackatime", "wakatime", "--db", day_db]),
        ("days", ["days", "--db", day_db]),
        ("sessions", ["sessions", "--db", day_db]),
        ("breakdown", ["breakdown", "--by", "project", "--db", day_db]),
        ("gaps", ["gaps", "--db", day_db]),
        ("flags", ["flags", "--db", day_db]),
        ("db info", ["db", "info", "--db", day_db]),
        ("inspect stats", ["inspect", "stats", "--db", day_db]),
        ("inspect head", ["inspect", "head", "--db", day_db]),
        ("inspect rejects", ["inspect", "rejects", "--db", day_db]),
        (
            "import",
            [
                "import",
                EXAMPLES / "synthetic-day.json",
                "--subject",
                "x",
                "--db",
                tmp_path / "x.duckdb",
            ],
        ),
        ("verify", ["verify", listing]),
        ("runs", ["runs", "--db", day_db]),
        ("cohort table", ["cohort", "table", "--db", cohort.path]),
        ("cohort outliers", ["cohort", "outliers", "--db", cohort.path]),
        ("cohort flags", ["cohort", "flags", "--db", cohort.path]),
    ]
    sources = by_source()
    for words, args in runs:
        document = printed(*args, "--json")
        entry = sources[words]
        assert document["schema"] == entry.schema, words
        assert next(iter(document)) == "schema", f"{words}: the schema string is the first key"
        model_class(entry).model_validate(document)
        committed = ROOT / "src" / "heartline" / "schemas" / f"{entry.name}.json"
        file_schema = json.loads(committed.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(file_schema).validate(document)

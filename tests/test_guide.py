"""The user guide and the README, run.

Every `$ heartline ...` block in docs/guide/ and every `uv run heartline ...` line in the README is
executed, in the order a reader meets it, in one working directory per document, so the guide's own
`synth` and `import` make the data its later pages use. Where a block shows output, it is checked
against what the command prints. A `$ curl` block is a request to the API of the same database, made
in process. The `toml` and `python` blocks are loaded and run.

What cannot run in a test (building, installing, fetching a listing from a server) is a `bash`
block, and every line of those is in MANUAL below with the reason and how it was checked instead. A
new `bash` line fails the test until it is listed.
"""

import contextlib
import io
import json
import re
import shlex
import shutil
import tomllib
from pathlib import Path
from typing import NamedTuple

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from heartline.cli import app
from heartline.flags.thresholds import load_thresholds
from heartline.web.app import create_app

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
GUIDE = DOCS / "guide"
FIXTURES = ROOT / "tests" / "fixtures"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

# The reading order, which is the order the state builds up in.
PAGES = [
    "index",
    "install",
    "import",
    "durations",
    "sessions",
    "flags",
    "features",
    "privacy",
    "report",
    "dashboard",
    "cohort",  # last: it adds two subjects to the database that the pages before it use
]

# The files the pages name, as they appear in a reader's folder: the repository's small synthetic
# fixtures stand in for the exports a reader would have.
FILES = {
    "export.json": FIXTURES / "hackatime-export" / "export.json",
    # A listing whose `total_seconds` is the one the Hackatime engine credits, so it verifies.
    "listing.json": DOCS / "examples" / "synthetic-listing.json",
    "dump.json": FIXTURES / "wakatime-dump" / "dump.json",
    "user-agents.json": FIXTURES / "wakatime-dump" / "user-agents.json",
    "heartbeats.json": FIXTURES / "wakatime-cli-json" / "heartbeats.json",
    "transcripts": FIXTURES / "claude-transcripts" / "projects",
}

# What a `bash` block may contain, and why it is not run here.
MANUAL = {
    "git clone https://github.com/thisisshashwat/heartline": (
        "fetches the repository (an address the author has still to make real); the tests run in "
        "a checkout"
    ),
    "cd heartline": "enters that checkout",
    "uv sync": "creates this checkout's environment, which the tests already run in",
    "npm --prefix web ci": "installs the dashboard's packages; CI and the browser tests do it",
    "npm --prefix web run build": "run by the `built_frontend` fixture before any wheel test",
    "uv build": "run by the `dist` fixture (tests/test_packaging.py)",
    f"uv run --isolated --no-project --with dist/heartline-{VERSION}-py3-none-any.whl heartline"
    " --version": "tests/test_packaging.py runs this against the wheel it builds",
    'curl -sS -H "Authorization: Bearer $HACKATIME_API_KEY" '
    '"https://<your Hackatime host>/api/v1/my/heartbeats?start_time=2023-11-14T00:00:00Z'
    '&end_time=2023-11-15T00:00:00Z" -o listing.json': "needs a Hackatime account and its key",
    "uv run sphinx-build -W --keep-going -b html docs site": "tests/test_docs_site.py builds it",
    "uv run pytest": "the suite itself",
    "uv run ruff check .": "a gate of the standing rules, run before every commit",
    "uv run ruff format --check .": "a gate of the standing rules, run before every commit",
    "npm --prefix web test": "the frontend suite, a gate of the standing rules",
    # The steps of docs/reviewing.md that need a real export of the runs' window (T034b).
    "heartline import run-window.json --subject observed --db real.duckdb": "needs a real export",
    "heartline transcripts predict ~/.claude/projects --subject predicted --db real.duckdb": (
        "reads the transcripts under the author's own ~/.claude"
    ),
    "heartline runs load runs.jsonl --db real.duckdb": "needs the real export loaded first",
    "heartline runs validate --observed observed --predicted predicted --db real.duckdb": (
        "needs the real export and the predicted transcripts; tests/commands/test_runs.py runs it "
        "on the fixture runs"
    ),
}

# An example that shows an error ends with a non-zero status, which its page says.
STATUS = {
    # The guide's small export has five rows that do not import, so its total is not the file's.
    "heartline verify export.json": 1,
}

# The width the output on the pages was captured at: 130 columns on a legacy Windows console, where
# Rich takes one off, so 129 for the text. `plain_terminal` (conftest.py) makes every platform draw
# at the width it is given, hence 129 here.
runner = CliRunner(env={"COLUMNS": "129"})


class Item(NamedTuple):
    document: str
    kind: str
    command: str
    shown: str

    @property
    def id(self) -> str:
        return f"{self.document}: {self.kind} {self.command}"[:110]


def blocks(text: str):
    return re.findall(r"```(\w+)\n(.*?)```", text, re.DOTALL)


def joined(lines: str) -> list[str]:
    """The commands of a shell block, with a backslash continuation made one line."""
    return [c.strip() for c in re.sub(r"\\\n\s*", "", lines).splitlines() if c.strip()]


def items_of(document: str, text: str) -> list[Item]:
    found = []
    for language, body in blocks(text):
        if language == "text" and body.startswith("$ "):
            lines = body.splitlines()
            # A block of commands and nothing else shows no output; otherwise it is one command
            # and the output it prints.
            if all(line.startswith("$ ") for line in lines):
                pairs = [(line, "") for line in lines]
            else:
                pairs = [(lines[0], "\n".join(lines[1:]))]
            for line, shown in pairs:
                command = line.removeprefix("$ ")
                kind = "curl" if command.startswith("curl ") else "heartline"
                found.append(Item(document, kind, command, shown))
        elif language == "bash":
            for command in joined(body):
                if command.startswith("uv run heartline "):
                    found.append(Item(document, "heartline", command.removeprefix("uv run "), ""))
                else:
                    found.append(Item(document, "manual", command, ""))
        elif language in ("toml", "python"):
            found.append(Item(document, language, body, ""))
    return found


def collect() -> list[Item]:
    items = []
    for page in PAGES:
        items += items_of(f"guide/{page}.md", (GUIDE / f"{page}.md").read_text(encoding="utf-8"))
    # The reviewer's page is outside the guide and works in the guide's folder, on its data.
    items += items_of("reviewing.md", (DOCS / "reviewing.md").read_text(encoding="utf-8"))
    return items + items_of("README.md", (ROOT / "README.md").read_text(encoding="utf-8"))


ITEMS = collect()


@pytest.fixture(scope="module")
def workdirs(tmp_path_factory):
    """`workdirs(document)` is the folder a reader of that document works in, with the files the
    pages name in it. The guide's pages share one, since each builds on the data of the one before;
    the README and the tour on the guide's index page each start from nothing, in a folder of
    their own."""
    made = {}

    def folder(document: str) -> Path:
        name = {"README.md": "readme", "guide/index.md": "tour"}.get(document, "guide")
        if name not in made:
            made[name] = tmp_path_factory.mktemp(name)
            for filename, source in FILES.items():
                copy = shutil.copytree if source.is_dir() else shutil.copy
                copy(source, made[name] / filename)
        return made[name]

    return folder


def api_get(command: str):
    url = shlex.split(command)[1]
    path = re.sub(r"^http://127\.0\.0\.1:8000", "", url)
    with TestClient(create_app(Path("heartline.duckdb"))) as client:
        return client.get(path)


def test_the_pages_are_the_ones_in_the_folder():
    assert sorted(p.stem for p in GUIDE.glob("*.md")) == sorted(PAGES)


def test_the_guide_has_the_blocks_it_is_meant_to_run():
    kinds = {kind for _, kind, _, _ in ITEMS}
    assert kinds == {"heartline", "curl", "manual", "toml", "python"}
    assert sum(1 for item in ITEMS if item.kind == "heartline") > 25


@pytest.mark.parametrize("item", [i for i in ITEMS if i.kind == "manual"], ids=lambda i: i.id)
def test_a_command_that_is_not_run_says_why(item):
    assert item.command in MANUAL


def test_every_manual_command_is_still_in_the_docs():
    shown = {i.command for i in ITEMS if i.kind == "manual"}
    assert set(MANUAL) == shown


@pytest.mark.parametrize("item", [i for i in ITEMS if i.kind == "heartline"], ids=lambda i: i.id)
def test_the_command_runs_and_prints_what_the_page_shows(item, workdirs, monkeypatch):
    monkeypatch.chdir(workdirs(item.document))
    # `serve` would run until interrupted: no command here may start a real server.
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: None)
    result = runner.invoke(app, shlex.split(item.command.removeprefix("heartline ")))
    assert result.exit_code == STATUS.get(item.command, 0), result.output
    if item.shown.strip():
        assert result.output.rstrip() == item.shown.rstrip()


# The commands that read and print, which run once more at 80 columns, the window of a macOS or a
# Linux terminal and of a pipe, where a table has to give way to what it holds. The others write a
# file or change the database and run once, above.
PRINTS = {"sessions", "gaps", "breakdown", "days", "durations", "flags", "inspect", "cohort"}
narrow = CliRunner(env={"COLUMNS": "80"})


def prints(item: Item) -> bool:
    words = item.command.split()
    return item.kind == "heartline" and words[1] in PRINTS and "--out" not in words


@pytest.mark.parametrize("item", [i for i in ITEMS if prints(i)], ids=lambda i: i.id)
def test_no_command_cuts_a_value_at_80_columns(item, workdirs, monkeypatch):
    """The ellipsis that Rich ends a cut cell with is nowhere in the output (T128, T131). The
    guide's data has no `…` of its own, so one in the output is a cell that was cut."""
    monkeypatch.chdir(workdirs(item.document))
    result = narrow.invoke(app, shlex.split(item.command.removeprefix("heartline ")))
    assert result.exit_code == STATUS.get(item.command, 0), result.output
    assert "…" not in result.output


@pytest.mark.parametrize("columns", [40, 80, 129])
@pytest.mark.parametrize("item", [i for i in ITEMS if prints(i)], ids=lambda i: i.id)
def test_no_command_leaves_a_space_at_the_end_of_a_line(item, columns, workdirs, monkeypatch):
    """A heading Rich wrapped kept its space, and a table's title was padded (T136): somebody who
    copies the output carries the spaces along."""
    monkeypatch.chdir(workdirs(item.document))
    runner = CliRunner(env={"COLUMNS": str(columns)})
    result = runner.invoke(app, shlex.split(item.command.removeprefix("heartline ")))
    assert result.exit_code == STATUS.get(item.command, 0), result.output
    assert [line for line in result.output.splitlines() if line != line.rstrip()] == []


@pytest.mark.parametrize("item", [i for i in ITEMS if i.kind == "curl"], ids=lambda i: i.id)
def test_the_request_is_answered_by_the_api(item, workdirs, monkeypatch):
    monkeypatch.chdir(workdirs(item.document))
    response = api_get(item.command)
    assert response.status_code == 200, response.text
    if item.shown.strip():
        assert response.json() == json.loads(item.shown)


@pytest.mark.parametrize("item", [i for i in ITEMS if i.kind == "toml"], ids=lambda i: i.id)
def test_a_toml_block_is_a_config_file_heartline_reads(item, workdirs, monkeypatch, tmp_path):
    monkeypatch.chdir(workdirs(item.document))
    config = tmp_path / "heartline.toml"
    config.write_text(item.command, encoding="utf-8")
    thresholds = load_thresholds(config)
    assert thresholds.flags or thresholds.session_threshold_s is not None
    # Whether a flag and its parameter exist is found out only when the flags run.
    result = runner.invoke(app, ["flags", "--config", str(config), "--subject", "demo"])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize("item", [i for i in ITEMS if i.kind == "python"], ids=lambda i: i.id)
def test_a_python_block_runs(item, workdirs, monkeypatch):
    monkeypatch.chdir(workdirs(item.document))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(compile(item.command, item.id, "exec"), {})
    assert out.getvalue().strip()


def test_the_wheel_the_install_page_names_is_this_version():
    text = (GUIDE / "install.md").read_text(encoding="utf-8")
    assert f"heartline-{VERSION}-py3-none-any.whl" in text


def test_the_first_screen_the_report_page_shows_is_the_one_a_report_opens_with(tmp_path):
    """The page quotes the top of the report of the guide's `demo` data, up to the first section.
    Made here the way the guide makes it, so that the quotation cannot drift from the report."""
    shown = re.search(r"```markdown\n(.*?)```", (GUIDE / "report.md").read_text("utf-8"), re.S)[1]
    made, db, out = tmp_path / "demo.json", tmp_path / "demo.duckdb", tmp_path / "report.md"
    steps = [
        ["synth", "--out", str(made), "--days", "14"],
        ["import", str(made), "--subject", "demo", "--db", str(db)],
        ["report", "--subject", "demo", "--db", str(db), "--out", str(out), "--format", "md"],
    ]
    for step in steps:
        result = runner.invoke(app, step)
        assert result.exit_code == 0, result.output
    assert shown.rstrip() == out.read_text(encoding="utf-8").split("\n## ")[0].rstrip()


@pytest.mark.parametrize(
    "document", ["README.md", "reviewing.md", *(f"guide/{p}.md" for p in PAGES)]
)
def test_every_relative_link_names_a_file_that_exists(document):
    path = (ROOT if document == "README.md" else DOCS) / document
    text = path.read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)\s]+)\)", text)
    local = [link.split("#")[0] for link in links if not re.match(r"[a-z]+:", link)]
    missing = [link for link in local if link and not (path.parent / link).exists()]
    assert missing == []

import os
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

import duckdb
import pytest
from hypothesis import settings

from dashboard import build_if_stale
from durations.spec import BARE
from factories import literal
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from heartline.synth.generator import PROFILES
from heartline.web.frontend import BUNDLED, has_frontend

ROOT = Path(__file__).parents[1]

# Every temp file of a test run (pytest's tmp_path directories, `tempfile.TemporaryDirectory`, the
# e2e server's database, and the children that inherit the environment) goes to the gitignored
# `.tmp/` beside the checkout and never to C:, whether or not TMP was set before pytest started.
TMP_ROOT = ROOT / ".tmp"
TMP_ROOT.mkdir(exist_ok=True)
for variable in ("TMP", "TEMP", "TMPDIR"):
    os.environ[variable] = str(TMP_ROOT)
tempfile.tempdir = None  # drop a cached value so that gettempdir reads the variables again

# No wall-clock deadline in either profile. Hypothesis's default is 200 ms an example. Run 013
# measured the slowest example of the tests that had no deadline of their own at 20 to 40 ms on a
# quiet machine, and six pytest processes on four cores made the same tests take 280 to 340 ms and
# fail as "Unreliable test timings" (the replay took 50 to 100 ms), so a deadline measures the
# machine's load and not the property. Speed regressions are the `slow` benchmarks' job.
#
# The `default` profile is the everyday one and runs 20 examples, a fifth of what it ran until run
# 028 (the suite took 28 to 54 minutes, and the properties were a large part of it). `ci` is what CI
# and the release checklist run (docs/releasing.md): 200 examples, derandomised, twice the old
# default. A property that names its own count (tests/budget.py) keeps it under `ci`.
#
# `derandomize=False` is stated and not inherited: Hypothesis derandomises (and drops its example
# database) for the built-in profile whenever it sees a CI environment (`CI` or `GITHUB_ACTIONS` is
# set), and a profile registered without a parent takes that setting from the one running. So on
# GitHub's runners "default" came out derandomised, and so did a developer's with `CI=1` set. The
# everyday profile looks for new examples each run, and CI says `HYPOTHESIS_PROFILE: ci` instead.
settings.register_profile("default", max_examples=20, deadline=None, derandomize=False)
settings.register_profile("ci", max_examples=200, derandomize=True, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))

# Running in parallel. pyproject.toml runs `-n logical --maxprocesses 4 --dist loadscope`
# (pytest-xdist): the tests of a group go to one worker, one after another, and the groups go to
# whichever worker is free. A module is a group, named by its path, so what it builds once for its
# tests (a module fixture), and what a test leaves for the next (tests/test_guide.py builds a
# folder up page by page), stay on one worker. GROUPS joins modules that share a session fixture
# too costly to build on every worker. (`--dist loadgroup` with `@pytest.mark.xdist_group` would do
# the same, but with pytest 9.2 and pytest-xdist 3.8 the mark had no effect: tests of one group ran
# on both workers, seen on a two-file project of six tests. So the groups are made by the
# scheduler below.)
GROUPS = {
    # The twelve subject `cohort` fixture takes about 35 s to build and its table about as long.
    "cohort": ("tests/cohort/", "tests/features/test_subject_labels.py"),
}
# The modules that take longest, longest first. The groups are handed out in this order, so the
# long ones start at once and the run does not end on one of them: measured with `--durations=0`
# (docs/releasing.md says how to measure it again after the suite changes).
LONGEST = (
    "tests/robustness/test_import.py",
    "cohort",
    "tests/web/test_browser.py",
    "tests/test_packaging.py",
    "tests/test_docs_site.py",
    "tests/privacy/test_invariance.py",
    "tests/commands/test_cohort.py",
    "tests/durations/test_verify.py",
    "tests/web/test_runs_validation.py",
    "tests/robustness/test_verify.py",
)


def module_of(nodeid: str) -> str:
    return nodeid.split("::")[0]


def group_of(nodeid: str) -> str:
    """The group of a test: the name in GROUPS that has its module, else the module's path."""
    module = module_of(nodeid)
    for name, places in GROUPS.items():
        if module.startswith(places):
            return name
    return module


def pytest_xdist_make_scheduler(config, log):
    """`loadscope` with the scope of a test being its group (xdist's own documented hook)."""
    from xdist.scheduler import LoadScopeScheduling

    class ByGroup(LoadScopeScheduling):
        def _split_scope(self, nodeid):
            return group_of(nodeid)

    return ByGroup(config, log)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    """The longest groups first (a stable sort: every group keeps its tests in their order)."""
    rank = {name: place for place, name in enumerate(LONGEST)}

    def place(item) -> int:
        found = (rank.get(group_of(item.nodeid)), rank.get(module_of(item.nodeid)))
        return min((n for n in found if n is not None), default=len(rank))

    items.sort(key=place)


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart(session):
    """Build the dashboard before any worker starts (tests/dashboard.py says why)."""
    config = session.config
    if hasattr(config, "workerinput") or config.option.collectonly:
        return
    if failure := build_if_stale():
        pytest.exit(f"`npm run build` failed:\n{failure}", returncode=3)


@pytest.fixture(scope="session", autouse=True)
def plain_terminal():
    """Every CLI output a test reads is plain text at 80 columns, wherever the suite runs.

    Typer turns colour on when `GITHUB_ACTIONS`, `FORCE_COLOR` or `PY_COLORS` is set (it reads them
    once, when it is imported, into `typer.rich_utils.FORCE_TERMINAL`), and Rich takes its width
    from `COLUMNS` or, failing that, from the terminal the tests were started in. The first made
    ANSI codes of help text on GitHub's runners, the second made a table wrap differently on a wide
    terminal. A test that needs another width says so in `CliRunner(env={"COLUMNS": ...})`, which
    wins over this default. Session scoped, so the fixtures that import files see it too.

    Rich treats the console of a Windows process whose output is not a terminal as a legacy one:
    it draws one column narrower and swaps some boxes for others. That is the only reason the
    suite drew differently on Windows than on Linux and macOS, so the detection is off for every
    platform and a test sees the width it asked for.
    """
    import rich.console
    from typer import rich_utils

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(rich.console, "detect_legacy_windows", lambda: False)
        for name in (
            "FORCE_COLOR",
            "GITHUB_ACTIONS",
            "PY_COLORS",
            "TTY_COMPATIBLE",
            "TERMINAL_WIDTH",
        ):
            patch.delenv(name, raising=False)
        patch.setenv("NO_COLOR", "1")
        patch.setenv("TERM", "dumb")
        patch.setenv("COLUMNS", "80")
        patch.setattr(rich_utils, "FORCE_TERMINAL", None)
        patch.setattr(rich_utils, "MAX_WIDTH", None)
        yield


LOOPBACK = ("127.0.0.1", "::1", "localhost")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Refuse a connection to anywhere but this machine. asyncio on Windows builds its wake-up
    socket pair by connecting to 127.0.0.1, so the web tests' event loop needs loopback."""
    connect = socket.socket.connect

    def refuse(self, address):
        if isinstance(address, tuple) and address[0] in LOOPBACK:
            return connect(self, address)
        raise RuntimeError(f"tests must not use the network (connect to {address!r})")

    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def con():
    """A migrated in-memory database for one test."""
    connection = duckdb.connect()
    migrate(connection)
    yield connection
    connection.close()


@pytest.fixture
def store(con):
    """`store(rows)` puts heartbeats under the subject `me`."""
    import_id = create_import(con, "me", "hackatime-export")

    def put(rows):
        insert_batch(con, import_id, "me", rows)

    return put


@pytest.fixture(scope="module")
def shared():
    """One migrated in-memory database for a module, because Hypothesis tests cannot take a
    function-scoped fixture. `load` empties the table before each use."""
    con = duckdb.connect()
    migrate(con)
    yield con
    con.close()


@pytest.fixture(scope="module")
def load_bare(shared):
    """`load_bare(rows)` fills `BARE` from the rows' time, project and category, and returns `seq`s.

    An engine needs only `seq`, `time` and the columns it groups or scopes by from a relation, and
    filling this table takes about 3 ms where `heartbeats` takes 13 ms and `insert_batch` 65 ms,
    so the Hypothesis tests use it. A time outside the model's band is built with `model_copy`.
    `seq` is the list position plus one, which is what `insert_batch` assigns to a fresh table. The
    rows are stored in reverse of `seq`, so an engine that forgets the `seq` tie-break puts equal
    times in storage order and fails instead of matching by accident.
    """
    shared.execute(
        f"CREATE TABLE {BARE} (seq BIGINT, time DOUBLE, project VARCHAR, category VARCHAR)"
    )

    def load_rows(rows):
        shared.execute(f"DELETE FROM {BARE}")
        if rows:
            numbered = reversed(list(enumerate(rows, 1)))
            values = ", ".join(
                f"({seq}, {row.time!r}, {literal(row.project)}, {literal(row.category)})"
                for seq, row in numbered
            )
            shared.execute(f"INSERT INTO {BARE} VALUES {values}")
        return list(range(1, len(rows) + 1))

    return load_rows


@pytest.fixture(scope="module")
def load(shared):
    """`load(rows)` replaces the stored heartbeats and returns their `seq` values in list order."""
    import_id = create_import(shared, "me", "hackatime-export")

    def load_rows(rows):
        shared.execute("DELETE FROM heartbeats")
        insert_batch(shared, import_id, "me", rows)
        return [
            seq for (seq,) in shared.execute("SELECT seq FROM heartbeats ORDER BY seq").fetchall()
        ]

    return load_rows


COHORT_DAYS = 3
COHORT_SEEDS = (1, 2, 3, 4)


class Cohort(NamedTuple):
    path: Path  # a DuckDB file holding every subject
    labels: dict[str, str]  # each subject's label, which is its profile's


@pytest.fixture(scope="session")
def cohort(tmp_path_factory):
    """A small labelled cohort for the tests of the cohort commands (T077): three profiles of four
    seeds each, three days long, made by `heartline synth` and stored by the real `heartline
    import`, one subject each (`human-1`, `autonomous-3`, `prompted-4`). The label of a subject is
    its profile's, which the generator wrote in the header of its file. Read it with
    `connect(cohort.path, read_only=True)`; a test that writes copies the file first."""
    from typer.testing import CliRunner

    from heartline.cli import app

    folder = tmp_path_factory.mktemp("cohort")
    path = folder / "cohort.duckdb"
    runner = CliRunner()
    labels = {}
    for profile, entry in PROFILES.items():
        for seed in COHORT_SEEDS:
            subject, file = f"{profile}-{seed}", folder / f"{profile}-{seed}.json"
            made = ["synth", "--profile", profile, "--days", str(COHORT_DAYS)]
            made += ["--seed", str(seed), "--out", str(file)]
            stored = ["import", str(file), "--subject", subject, "--db", str(path)]
            for command in (made, stored):
                result = runner.invoke(app, command)
                assert result.exit_code == 0, result.output
            labels[subject] = entry.label
    return Cohort(path, labels)


@pytest.fixture(scope="session")
def built_frontend():
    """The Vite build in the package, made now if it is not there (it needs `npm`)."""
    if not has_frontend(BUNDLED):
        npm = shutil.which("npm")
        if npm is None:
            pytest.skip("no built dashboard and no npm: run `npm --prefix web run build`")
        subprocess.run([npm, "--prefix", str(ROOT / "web"), "run", "build"], check=True)
    return BUNDLED


@pytest.fixture(scope="session")
def dist(built_frontend, tmp_path_factory):
    """`uv build`: the sdist, and the wheel built from it, in a temporary directory."""
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("no uv on the path to build a package")
    out = tmp_path_factory.mktemp("dist")
    subprocess.run([uv, "build", "--out-dir", str(out), str(ROOT)], check=True)
    return out


@pytest.fixture(scope="session")
def wheel(dist):
    [built] = dist.glob("heartline-*.whl")
    return built

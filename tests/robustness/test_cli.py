"""A file somebody else wrote is `error: ...` and exit status 1 at every command that reads one,
never a traceback (docs/robustness.md).

CliRunner keeps the exception a command did not handle, so a traceback is a `result.exception`
that is not a `SystemExit`.
"""

from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from heartline.cli import app
from robustness.archives import corrupt_gzip, encrypted, gzipped, with_method, zipped
from robustness.sources import FIXTURES

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
EXPORT = (FIXTURES / "hackatime-export" / "export.json").read_bytes()
HALF = EXPORT[: len(EXPORT) // 2]

runner = CliRunner()

# Files no heartbeat reader can make anything of, by what is wrong with them.
UNREADABLE = {
    "empty": b"",
    "text": b"this is not a heartbeat file\n",
    "binary": b"\x89PNG\r\n\x1a\n" + bytes(range(256)),
    "cut json": HALF,
    "cut gzip": gzipped(EXPORT)[:-10],
    "corrupt gzip": corrupt_gzip(),
    "cut zip": zipped({"export.json": EXPORT})[:-10],
    "encrypted zip": encrypted(zipped({"export.json": EXPORT})),
    "unknown method": with_method(zipped({"export.json": EXPORT}), 99),
    "two members": zipped({"a.json": EXPORT, "b.json": EXPORT}),
    "no json member": zipped({"notes.txt": b"x"}),
}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("cli") / "robust.duckdb"
    assert runner.invoke(app, ["import", str(DAY), "--subject", "demo", "--db", str(path)])
    return path


def fails_with_one_error_line(result):
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert result.exit_code == 1, result.output
    lines = result.output.strip().splitlines()
    assert all(line.strip() for line in lines), result.output  # the message has no blank line
    assert [line for line in lines if line.startswith("error: ")] == lines[:1], result.output
    assert "Traceback" not in result.output


def write(folder: Path, data: bytes, name: str = "bad.json") -> Path:
    path = folder / name
    path.write_bytes(data)
    return path


@pytest.mark.parametrize("kind", UNREADABLE)
@pytest.mark.parametrize("format_option", [[], ["--format", "hackatime-export"]])
def test_import_of_an_unreadable_file(tmp_path, db, kind, format_option):
    bad = write(tmp_path, UNREADABLE[kind])
    fails_with_one_error_line(
        runner.invoke(app, ["import", str(bad), *format_option, "--db", str(db)])
    )


@pytest.mark.parametrize("kind", UNREADABLE)
def test_verify_of_an_unreadable_file(tmp_path, kind):
    fails_with_one_error_line(
        runner.invoke(app, ["verify", str(write(tmp_path, UNREADABLE[kind]))])
    )


@pytest.mark.parametrize("kind", UNREADABLE)
def test_a_user_agents_file_that_is_unreadable(tmp_path, db, kind):
    bad = write(tmp_path, UNREADABLE[kind], "agents.json")
    fails_with_one_error_line(
        runner.invoke(app, ["import", str(DAY), "--user-agents", str(bad), "--db", str(db)])
    )


CONFIGS = {
    "not toml": b"this = is = not toml\n",
    "not utf-8": b"\xff\xfe[sessions]\n",
    "a null byte": b"[sessions]\nthreshold_s = 1\x00\n",
    "nested very deep": b"a = " + b"[" * 3000 + b"]" * 3000,
    "an unknown section": b"[nothing]\nx = 1\n",
    "not a number": b'[sessions]\nthreshold_s = "soon"\n',
}


@pytest.mark.parametrize("kind", CONFIGS)
def test_a_thresholds_file_that_is_unreadable(tmp_path, db, kind):
    bad = write(tmp_path, CONFIGS[kind], "heartline.toml")
    fails_with_one_error_line(runner.invoke(app, ["flags", "--config", str(bad), "--db", str(db)]))


# Numbers the file's shape allows and the flags themselves judge (flags/thresholds.py).
ODD_NUMBERS = [
    "[sessions]\nthreshold_s = nan\n",
    "[sessions]\nthreshold_s = inf\n",
    "[sessions]\nthreshold_s = -5\n",
    "[sessions]\nthreshold_s = 0\n",
    "[flags.future_time]\ntolerance_s = nan\n",
    "[flags.future_time]\ntolerance_s = -inf\n",
    "[flags.metronomic_cadence]\nmin_heartbeats = 1e300\n",
]


@pytest.mark.parametrize("text", ODD_NUMBERS, ids=lambda text: text.replace("\n", " ").strip())
def test_a_threshold_that_is_not_a_usable_number_runs_or_is_one_error_line(tmp_path, db, text):
    bad = write(tmp_path, text.encode(), "heartline.toml")
    result = runner.invoke(app, ["flags", "--config", str(bad), "--db", str(db)])
    if result.exit_code != 0:
        fails_with_one_error_line(result)
    assert result.exception is None or isinstance(result.exception, SystemExit)


@pytest.mark.parametrize("kind", ["text", "binary", "cut json"])
def test_a_scan_of_an_unreadable_file(tmp_path, db, kind):
    bad = write(tmp_path, UNREADABLE[kind], "scan.json")
    fails_with_one_error_line(runner.invoke(app, ["privacy", "scan", str(bad), "--db", str(db)]))


def test_a_scan_of_an_empty_file_finds_nothing_because_there_is_nothing(tmp_path, db):
    result = runner.invoke(
        app, ["privacy", "scan", str(write(tmp_path, b"", "e.json")), "--db", str(db)]
    )
    assert result.exit_code == 0, result.output


def test_one_unreadable_file_does_not_stop_the_others(tmp_path):
    bad = write(tmp_path, UNREADABLE["encrypted zip"], "bad.zip")
    path = tmp_path / "robust.duckdb"
    result = runner.invoke(app, ["import", str(bad), str(DAY), "--subject", "s", "--db", str(path)])
    assert isinstance(result.exception, SystemExit)
    assert result.exit_code == 1
    assert len([line for line in result.output.splitlines() if line.startswith("error: ")]) == 1
    with duckdb.connect(str(path), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM heartbeats").fetchone()[0] > 0

"""`heartline verify` through the CLI."""

import json

from typer.testing import CliRunner

from factories import EPOCH
from heartline.cli import app

runner = CliRunner(env={"COLUMNS": "200"})

# Gaps 30, 30, 310 and 10: Hackatime credits 30 + 30 + 120 + 10 = 190 s.
TIMES = [EPOCH, EPOCH + 30, EPOCH + 60, EPOCH + 370, EPOCH + 380]


def write_listing(tmp_path, total, times=TIMES, name="listing.json"):
    path = tmp_path / name
    rows = [
        {"id": n, "time": t, "entity": f"/f{n}.py", "type": "file", "category": "coding"}
        for n, t in enumerate(times)
    ]
    header = {"start_time": EPOCH - 10, "end_time": EPOCH + 1000, "total_seconds": total}
    path.write_text(json.dumps({**header, "heartbeats": rows}))
    return path


def verify(*args):
    return runner.invoke(app, ["verify", *map(str, args)])


def table_rows(output):
    return [
        [cell.strip() for cell in line.strip("│ ").split("│")]
        for line in output.splitlines()
        if line.startswith("│")
    ]


def test_a_matching_listing_exits_zero(tmp_path):
    result = verify(write_listing(tmp_path, 190))
    assert result.exit_code == 0, result.output
    assert "MATCH: heartline reaches the server's total." in result.output
    assert ["190", "190.000", "190", "+0"] in table_rows(result.output)
    assert "5 heartbeats counted" in result.output
    assert "engine hackatime (reference-sql), timeout 120 s" in result.output


def test_a_tampered_listing_exits_one_and_says_who_is_larger(tmp_path):
    result = verify(write_listing(tmp_path, 200))
    assert result.exit_code == 1
    assert "DIFFERENT: the server is larger by 10 s." in result.output
    assert ["200", "190.000", "190", "-10"] in table_rows(result.output)
    flat = " ".join(result.output.split())
    assert "look at the window" in flat
    assert "only `" not in flat  # the engine is held to the upstream query, so no caveat


def test_when_heartline_is_larger(tmp_path):
    result = verify(write_listing(tmp_path, 100))
    assert result.exit_code == 1
    assert "DIFFERENT: heartline is larger by 90 s." in result.output
    assert ["100", "190.000", "190", "+90"] in table_rows(result.output)


def test_the_window_is_shown_in_utc_with_both_ends_included(tmp_path):
    output = " ".join(verify(write_listing(tmp_path, 190)).output.split())
    assert "window 2023-11-14 22:13:10Z to 2023-11-14 22:30:00Z (both ends included)" in output


def test_a_timeout_to_try(tmp_path):
    path = write_listing(tmp_path, 380)  # 30 + 30 + 310 + 10 at a 900 s timeout
    assert verify(path).exit_code == 1
    result = verify(path, "--timeout", "900")
    assert result.exit_code == 0, result.output
    assert "timeout 900 s" in result.output


def test_json(tmp_path):
    result = verify(write_listing(tmp_path, 200), "--json")
    assert result.exit_code == 1
    data = json.loads(result.output)
    assert data["matches"] is False
    assert (data["server_s"], data["computed_s"], data["computed_whole_s"]) == (200, 190.0, 190)
    assert data["difference_s"] == -10
    assert data["window"] == [EPOCH - 10, EPOCH + 1000]
    assert (data["heartbeats"], data["deleted"], data["rejected"]) == (5, 0, 0)
    assert data["fidelity"] == "reference-sql"


def test_rejected_rows_are_named_as_a_possible_cause(tmp_path):
    path = write_listing(tmp_path, 190)
    listing = json.loads(path.read_text())
    listing["heartbeats"].append({"id": 99, "entity": "/no-time.py", "type": "file"})
    listing["total_seconds"] = 5
    path.write_text(json.dumps(listing))
    result = verify(path)
    assert result.exit_code == 1
    assert "1 rejected (see `heartline import` on this file)" in " ".join(result.output.split())
    assert "Rows were rejected on import" in " ".join(result.output.split())


def test_a_file_that_is_not_a_listing_is_an_error_not_a_traceback(tmp_path):
    path = tmp_path / "rows.json"
    path.write_text(json.dumps([{"time": EPOCH}]))
    result = verify(path)
    assert result.exit_code == 1
    assert "error: not a Hackatime listing" in result.output
    assert "Traceback" not in result.output


def test_a_file_that_is_not_json_is_an_error(tmp_path):
    path = tmp_path / "junk.json"
    path.write_text("this is not json")
    result = verify(path)
    assert result.exit_code == 1
    assert "error:" in result.output


def test_a_missing_file_is_a_usage_error(tmp_path):
    assert verify(tmp_path / "missing.json").exit_code == 2


def test_nothing_is_written_next_to_the_listing(tmp_path):
    path = write_listing(tmp_path, 190)
    verify(path)
    assert [entry.name for entry in tmp_path.iterdir()] == ["listing.json"]

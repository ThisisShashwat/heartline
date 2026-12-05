"""The sentence under each split of the report says which way the rows differ from the total.

Gaps are measured inside each group, so under the `group` attribution the rows can add up to more
than the total, and the sentence said `lost -1h 36m 28s`, which reads as a loss of a negative time.
Four heartbeats of two projects, one after the other, 50 s apart (09:00:00 alpha, 09:00:50 beta,
09:01:40 alpha, 09:02:30 beta): the engine credits 3 x 50 = 150 s, but alpha's own gap is 100 s and
beta's is 100 s, so the groups add up to 200 s, 50 s more.
"""

import json

import pytest
from typer.testing import CliRunner

from heartline.cli import app

runner = CliRunner(env={"COLUMNS": "200"})
NINE = 1_699_952_400  # 2023-11-14 09:00:00Z


def beat(offset, project):
    return {"time": NINE + offset, "entity": f"/{project}/m.py", "type": "file", "project": project}


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    folder = tmp_path_factory.mktemp("split")
    beats = [beat(0, "alpha"), beat(50, "beta"), beat(100, "alpha"), beat(150, "beta")]
    export = folder / "beats.json"
    export.write_text(json.dumps(beats), encoding="utf-8")
    path = folder / "split.duckdb"
    assert runner.invoke(app, ["import", str(export), "--db", str(path)]).exit_code == 0
    out = folder / "report.md"
    result = runner.invoke(app, ["report", "--format", "md", "--out", str(out), "--db", str(path)])
    assert result.exit_code == 0, result.output
    return out.read_text(encoding="utf-8")


def test_rows_that_add_up_to_more_say_by_how_much(report):
    assert "The rows add up to 50s more than the 2m 30s ungrouped. Gaps are measured" in report


def test_no_sentence_is_a_loss_of_a_negative_time(report):
    assert "lost -" not in report


def test_a_split_that_lost_nothing_still_says_so(report):
    # No language is set, so that split is one group, which loses nothing.
    assert "The split lost 0s of 2m 30s." in report

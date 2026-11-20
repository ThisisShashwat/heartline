"""Datasets and reports for the tests of the two renderings (T070, T071)."""

import json

from typer.testing import CliRunner

from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.store.connect import connect

runner = CliRunner(env={"COLUMNS": "200"})


def imported(folder, name, rows):
    """Import `rows` as subject `me` into a database in `folder`, and return its path."""
    export = folder / f"{name}.json"
    export.write_text(json.dumps(rows), encoding="utf-8")
    path = folder / f"{name}.duckdb"
    result = runner.invoke(app, ["import", str(export), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def beat(time_s, project="demo", entity="/src/app.py"):
    row = {"time": time_s, "entity": entity, "type": "file", "category": "coding"}
    return {**row, "project": project, "language": "Python"}


def report_of(db, params=None, **options):
    with connect(db, read_only=True) as con:
        return build_report(con, None, params or EngineParams(), **options)

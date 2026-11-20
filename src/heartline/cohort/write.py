"""Writing the cohort table as JSON or Parquet (backlog T078, docs/cohort.md).

Both are raw: the `subject` column holds the names the database holds, so a file must not be
shared as it is. The Parquet file says what made it in its own key-value metadata, the way the
feature export does: `feature_version`, `heartline_version`, the session threshold, the zone, the
scope and `columns`, a JSON list of each column's name, type and definition.
"""

import json
import math
from pathlib import Path

import duckdb

from heartline import __version__
from heartline.cohort.table import CohortTable
from heartline.durations.scoped import quote_identifier, text

TABLE = "cohort"


def render_json(table: CohortTable) -> str:
    """The table as JSON: the columns with their definitions, what it was made with and the rows
    as objects keyed by column name. A NULL is `null`."""
    names = [column.name for column in table.columns]
    return json.dumps(
        {
            "heartline_version": __version__,
            "feature_version": table.feature_version,
            "session_threshold_s": table.threshold_s,
            "tz": table.params.tz,
            "scope": table.params.scope,
            "window": None
            if table.params.window is None
            else [_bound(e) for e in table.params.window],
            "columns": _columns(table),
            "rows": [dict(zip(names, row, strict=True)) for row in table.rows],
        },
        indent=2,
        allow_nan=False,
    )


def write_parquet(table: CohortTable, path: Path, overwrite: bool = False) -> None:
    """Write the table to the Parquet file `path`, one row per subject.

    Raises ValueError for a file that exists (unless `overwrite`) or a missing directory; nothing
    is written then.
    """
    if path.exists() and not overwrite:
        raise ValueError(f"{path} exists; pass --overwrite to replace it")
    if not path.parent.is_dir():
        raise ValueError(f"no directory {path.parent} to write {path.name} in")
    columns = ", ".join(f"{quote_identifier(c.name)} {c.dtype}" for c in table.columns)
    marks = ", ".join("?" for _ in table.columns)
    with duckdb.connect() as con:
        con.execute(f"CREATE TABLE {TABLE} ({columns})")
        con.executemany(f"INSERT INTO {TABLE} VALUES ({marks})", [list(row) for row in table.rows])
        con.execute(f"COPY {TABLE} TO {text(path.as_posix())} {_options(table)}")


def _bound(seconds: float) -> float | None:
    """An open end of the window is None, since JSON has no infinity."""
    return None if math.isinf(seconds) else seconds


def _columns(table: CohortTable) -> list[dict]:
    return [
        {"name": column.name, "dtype": column.dtype, "definition": column.definition}
        for column in table.columns
    ]


def _options(table: CohortTable) -> str:
    metadata = {
        "feature_version": table.feature_version,
        "heartline_version": __version__,
        "session_threshold_s": repr(table.threshold_s),
        "tz": table.params.tz,
        "scope": table.params.scope,
        "columns": json.dumps(_columns(table)),
    }
    pairs = ", ".join(f"{key}: {text(value)}" for key, value in metadata.items())
    return f"(FORMAT parquet, COMPRESSION zstd, KV_METADATA {{{pairs}}})"

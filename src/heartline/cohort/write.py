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
SCHEMA = "heartline.cohort-table/1"
FORMATS = (".json", ".parquet")


def as_dict(table: CohortTable) -> dict:
    """The table as plain data for JSON: the columns with their definitions, what it was made with
    and the rows as objects keyed by column name. A NULL is `None`."""
    names = [column.name for column in table.columns]
    return {
        "heartline_version": __version__,
        "feature_version": table.feature_version,
        "session_threshold_s": table.threshold_s,
        "tz": table.params.tz,
        "scope": table.params.scope,
        "window": None if table.params.window is None else [_bound(e) for e in table.params.window],
        "columns": _columns(table),
        "rows": [dict(zip(names, row, strict=True)) for row in table.rows],
    }


def render_json(table: CohortTable) -> str:
    """`as_dict(table)` as JSON text, indented, with the schema string first: the text of a `.json`
    file and of `heartline cohort table --json`, which a test holds to be one and the same."""
    return json.dumps({"schema": SCHEMA, **as_dict(table)}, indent=2, allow_nan=False)


def check_target(path: Path, overwrite: bool = False) -> None:
    """Raises ValueError for a name that does not end in `.json` or `.parquet`, a file that exists
    (unless `overwrite`) or a missing directory. A command asks before it reads a subject."""
    if path.suffix.lower() not in FORMATS:
        raise ValueError(
            f"cannot tell the format of {path.name}: end its name in .json or .parquet"
        )
    _check_free(path, overwrite)


def write_file(table: CohortTable, path: Path, overwrite: bool = False) -> None:
    """Write the table to `path`, as JSON for a name that ends in `.json` and as Parquet for one
    that ends in `.parquet` (`check_target`'s refusals; nothing is written then)."""
    check_target(path, overwrite)
    if path.suffix.lower() == ".json":
        write_json(table, path, overwrite)
    else:
        write_parquet(table, path, overwrite)


def write_json(table: CohortTable, path: Path, overwrite: bool = False) -> None:
    """Write `render_json(table)` and a newline to `path` as UTF-8, whatever the platform's line
    ends are. Raises ValueError for a file that exists (unless `overwrite`) or a missing
    directory; nothing is written then."""
    _check_free(path, overwrite)
    path.write_bytes((render_json(table) + "\n").encode("utf-8"))


def write_parquet(table: CohortTable, path: Path, overwrite: bool = False) -> None:
    """Write the table to the Parquet file `path`, one row per subject.

    Raises ValueError for a file that exists (unless `overwrite`) or a missing directory; nothing
    is written then.
    """
    _check_free(path, overwrite)
    columns = ", ".join(f"{quote_identifier(c.name)} {c.dtype}" for c in table.columns)
    marks = ", ".join("?" for _ in table.columns)
    with duckdb.connect() as con:
        con.execute(f"CREATE TABLE {TABLE} ({columns})")
        con.executemany(f"INSERT INTO {TABLE} VALUES ({marks})", [list(row) for row in table.rows])
        con.execute(f"COPY {TABLE} TO {text(path.as_posix())} {_options(table)}")


def _check_free(path: Path, overwrite: bool) -> None:
    if path.exists() and not overwrite:
        raise ValueError(f"{path} exists; pass --overwrite to replace it")
    if not path.parent.is_dir():
        raise ValueError(f"no directory {path.parent} to write {path.name} in")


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

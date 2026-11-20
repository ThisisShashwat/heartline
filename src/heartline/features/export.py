"""Writing the feature table to Parquet (backlog T039, architecture.md section 10).

One row per session: the `assemble.META_COLUMNS`, the `labels.LABEL_COLUMNS` when the sessions are
labelled with runs, and then every feature. The file says what made
it in its own key-value metadata, so a model built from it can tell which definitions it learned:
`feature_version` (the registry's fingerprint), `heartline_version`, the session threshold, the
zone and the scope, and `features`, a JSON list of each feature's name, version, type and
definition.

This export is raw: `subject` and the absolute times are what the database holds, and the file
must not be shared. `rewrite` is how the redacting export gets between the table and the file:
`features` may not import `privacy`, so the command layer passes it in (`commands/features.py`).
"""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import duckdb

from heartline import __version__
from heartline.durations.base import EngineParams
from heartline.durations.report import resolve_subject, subject_relation
from heartline.durations.scoped import text
from heartline.features.assemble import chunked_feature_table
from heartline.features.groups import all_columns, all_features
from heartline.features.labels import RunWindow, labelled_table
from heartline.features.registry import Feature, fingerprint
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, check_threshold


@dataclass(frozen=True)
class Exported:
    subject: str
    path: Path
    sessions: int
    features: int
    feature_version: str


Rewrite = Callable[[duckdb.DuckDBPyConnection, str, str], str]
"""`rewrite(con, subject, query)`: gets the connection, the subject and the SQL of the feature
table, and returns the SQL of the table to write. It may create temporary tables on `con`, and it
may raise to stop the export before the file is opened."""


def export_features(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    path: Path,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
    features: list[Feature] | None = None,
    overwrite: bool = False,
    windows: list[RunWindow] | None = None,
    rewrite: Rewrite | None = None,
) -> Exported:
    """Write the features of `subject` (the only stored one when None) to the Parquet file `path`.

    With `windows` the features are computed inside each run's window and the sessions carry the
    run's label (`labels.labelled_table`); without, over the whole subject. With `rewrite` the file
    holds what it returns in place of the table.

    Raises ValueError for a file that exists (unless `overwrite`), a missing directory, a subject
    that does not exist or any choice `session_features` refuses. Nothing is written then.
    """
    features = all_features() if features is None else features
    if path.exists() and not overwrite:
        raise ValueError(f"{path} exists; pass --overwrite to replace it")
    if not path.parent.is_dir():
        raise ValueError(f"no directory {path.parent} to write {path.name} in")
    check_threshold(threshold_s)
    subject = resolve_subject(con, subject)
    version = fingerprint(features, all_columns())
    with (
        subject_relation(con, subject) as relation,
        _table(con, relation, subject, params, features, windows, threshold_s) as table,
    ):
        query = table.sql_query() if rewrite is None else rewrite(con, subject, table.sql_query())
        options = _options(version, features, params, threshold_s)
        copy = f"COPY ({query}) TO {text(path.as_posix())} {options}"
        ((rows,),) = con.execute(copy).fetchall()
    return Exported(subject, path, rows, len(features), version)


@contextmanager
def _table(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    subject: str,
    params: EngineParams,
    features: list[Feature],
    windows: list[RunWindow] | None,
    threshold_s: float,
) -> Iterator[duckdb.DuckDBPyRelation]:
    """The table to write. The sessions of a whole subject are computed in slices, so that memory
    follows the slice and not the heartbeats (T076); the sessions inside each run's window are
    few and `labelled_table` stays one query."""
    if windows is None:
        with chunked_feature_table(con, relation, subject, params, features, threshold_s) as table:
            yield table
    else:
        yield labelled_table(con, relation, subject, params, features, windows, threshold_s)


def _options(
    version: str, features: list[Feature], params: EngineParams, threshold_s: float
) -> str:
    described = [
        {"name": f.name, "version": f.version, "dtype": f.dtype, "definition": f.definition}
        for f in features
    ]
    metadata = {
        "feature_version": version,
        "heartline_version": __version__,
        "session_threshold_s": repr(threshold_s),
        "tz": params.tz,
        "scope": params.scope,
        "features": json.dumps(described),
    }
    pairs = ", ".join(f"{key}: {text(value)}" for key, value in metadata.items())
    return f"(FORMAT parquet, COMPRESSION zstd, KV_METADATA {{{pairs}}})"

"""Writing the feature table to Parquet (backlog T039, architecture.md section 10).

One row per session: the `assemble.META_COLUMNS`, the `labels.LABEL_COLUMNS` when the sessions are
labelled with runs, and then every feature. The file says what made
it in its own key-value metadata, so a model built from it can tell which definitions it learned:
`feature_version` (the registry's fingerprint), `heartline_version`, the session threshold, the
zone and the scope, and `features`, a JSON list of each feature's name, version, type and
definition.

This export is raw: `subject` and the absolute times are what the database holds. Redaction is a
later item (T057), and until then the file must not be shared.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import duckdb

from heartline import __version__
from heartline.durations.base import EngineParams
from heartline.durations.report import resolve_subject, subject_relation
from heartline.durations.scoped import text
from heartline.features.assemble import feature_table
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


def export_features(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    path: Path,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
    features: list[Feature] | None = None,
    overwrite: bool = False,
    windows: list[RunWindow] | None = None,
) -> Exported:
    """Write the features of `subject` (the only stored one when None) to the Parquet file `path`.

    With `windows` the features are computed inside each run's window and the sessions carry the
    run's label (`labels.labelled_table`); without, over the whole subject.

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
    with subject_relation(con, subject) as relation:
        if windows is None:
            table = feature_table(con, relation, subject, params, features, threshold_s)
        else:
            table = labelled_table(con, relation, subject, params, features, windows, threshold_s)
        options = _options(version, features, params, threshold_s)
        copy = f"COPY ({table.sql_query()}) TO {text(path.as_posix())} {options}"
        ((rows,),) = con.execute(copy).fetchall()
    return Exported(subject, path, rows, len(features), version)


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

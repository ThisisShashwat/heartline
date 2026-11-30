"""A labelled table of sessions to train and evaluate on (backlog T084, docs/features.md).

Two sources give the same `Dataset`: the Parquet file of `heartline features export --runs`, whose
sessions carry the label of their run, and the sessions of every subject in a database, which carry
the label of their subject (`features.subject_labels`). A table with no label, a label missing from
some sessions or only one label is refused, because a detector learns from the difference between
labels and a session guessed to be one kind is worse than a session left out of the table.

The values are a matrix of floats with NaN where the feature is NULL: what a missing value means is
decided where the model is fitted (`detect.models`), never here.
"""

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

import duckdb
import numpy as np

from heartline.detect.split import Group
from heartline.durations.base import EngineParams
from heartline.durations.report import subject_relation
from heartline.features.assemble import META_COLUMNS, chunked_feature_table
from heartline.features.groups import all_columns, all_features
from heartline.features.labels import LABEL_COLUMNS
from heartline.features.registry import Feature, fingerprint
from heartline.features.subject_labels import subject_labels
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S
from heartline.store.queries import subjects

GROUP_COLUMNS = ("subject", "run_id")
"""The columns whose values are whole groups of sessions: what a split keeps on one side."""


@dataclass(frozen=True)
class Dataset:
    names: tuple[str, ...]  # the feature columns, in the table's order
    versions: tuple[int, ...]  # each feature's version, as the table says
    fingerprint: str  # `feature_version`: the registry's fingerprint of the features
    values: np.ndarray  # sessions by features, float, NaN for NULL
    labels: tuple[str, ...]  # one per session
    groups: dict[str, tuple[str, ...]]  # per session, for each of `GROUP_COLUMNS` the table has

    @property
    def sessions(self) -> int:
        return len(self.labels)

    def by_group(self, column: str) -> dict[str, Group]:
        """The groups named in `column` ("subject" or "run_id"), each with its label and its number
        of sessions. Raises ValueError for a column the table does not have and for a group whose
        sessions carry two labels."""
        if column not in self.groups:
            has = sorted(self.groups) or "none"
            raise ValueError(f"this table has no {column} column to group by: it has {has}")
        labels: dict[str, set[str]] = {}
        sessions: Counter[str] = Counter(self.groups[column])
        for name, label in zip(self.groups[column], self.labels, strict=True):
            labels.setdefault(name, set()).add(label)
        mixed = sorted(name for name, found in labels.items() if len(found) > 1)
        if mixed:
            raise ValueError(
                f"the sessions of {column} {', '.join(map(repr, mixed))} have two labels"
            )
        return {name: Group(next(iter(found)), sessions[name]) for name, found in labels.items()}


def load_parquet(path: Path) -> Dataset:
    """The table in the Parquet file `path`, written by `heartline features export`.

    Raises ValueError for a file that is not there or not a feature table of heartline's, a table
    with no `label` column (export with `--runs`), sessions without a label and a single label.
    """
    if not path.is_file():
        raise ValueError(f"no file {path}")
    con = duckdb.connect()
    try:
        meta = _metadata(con, path)
        columns = _columns(con.execute("SELECT * FROM read_parquet(?)", [path.as_posix()]))
    except duckdb.Error as error:
        raise ValueError(f"{path} cannot be read as a Parquet file: {error}") from error
    finally:
        con.close()
    return _dataset(columns, meta, str(path))


def from_database(
    con: duckdb.DuckDBPyConnection,
    params: EngineParams,
    csv: Path | None = None,
    threshold_s: float = DEFAULT_THRESHOLD_S,
    features: list[Feature] | None = None,
    shift_s: float = 0.0,
) -> Dataset:
    """The sessions of every subject in `con`, each labelled with its subject's label (`csv`, then
    the header of its file: `features.subject_labels.subject_labels`). With `shift_s` every
    heartbeat, and the window of `params` if it has one, is moved that many seconds first: the
    table the same behaviour would give at another time (`detect.checks.time_shift`).

    Raises ValueError for a subject with no label, naming it, and for what `load_parquet` refuses.
    """
    if shift_s and params.window:
        params = replace(params, window=(params.window[0] + shift_s, params.window[1] + shift_s))
    features = all_features() if features is None else features
    labelled = subject_labels(con, csv)
    unlabelled = [name for name in subjects(con) if labelled.get(name) is None]
    if unlabelled:
        raise ValueError(
            f"subjects with no label: {', '.join(map(repr, unlabelled))}; give them in a CSV "
            "with the header subject,label"
        )
    names = [*META_COLUMNS, *(feature.name for feature in features), "label"]
    rows: list[tuple] = []
    for name in subjects(con):
        with (
            subject_relation(con, name, shift_s) as relation,
            chunked_feature_table(con, relation, name, params, features, threshold_s) as table,
        ):
            rows += [(*row, labelled[name]) for row in table.fetchall()]
    columns = {name: [row[n] for row in rows] for n, name in enumerate(names)}
    meta = {
        "features": [_info(feature) for feature in features],
        "feature_version": fingerprint(features, all_columns()),
    }
    return _dataset(columns, meta, "the database")


def _metadata(con: duckdb.DuckDBPyConnection, path: Path) -> dict:
    """The feature list and fingerprint a heartline export keeps in the file's own metadata."""
    rows = con.execute(
        "SELECT key, value FROM parquet_kv_metadata(?)", [path.as_posix()]
    ).fetchall()
    found = {bytes(key).decode(): bytes(value).decode() for key, value in rows}
    if "features" not in found or "feature_version" not in found:
        raise ValueError(
            f"{path} is not a feature table of heartline: no `features` in its metadata"
        )
    return {
        "features": _listed(found["features"], path),
        "feature_version": found["feature_version"],
    }


def _listed(text: str, path: Path) -> list[dict]:
    """The features the metadata lists: a JSON list of objects with a text `name` and a whole
    number `version`, each name once."""
    try:
        listed = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise ValueError(f"{path}: the `features` in its metadata are not JSON") from error
    if not isinstance(listed, list) or not all(_is_feature(item) for item in listed):
        raise ValueError(f"{path}: the `features` in its metadata are not a list of features")
    if len({item["name"] for item in listed}) != len(listed):
        raise ValueError(f"{path}: the `features` in its metadata repeat a name")
    return listed


def _is_feature(item: object) -> bool:
    return (
        isinstance(item, dict)
        and isinstance(item.get("name"), str)
        and isinstance(item.get("version"), int)
        and not isinstance(item["version"], bool)
    )


def _columns(result: duckdb.DuckDBPyConnection) -> dict[str, list]:
    names = [column[0] for column in result.description]
    rows = result.fetchall()
    return {name: [row[n] for row in rows] for n, name in enumerate(names)}


def _info(feature: Feature) -> dict:
    return {"name": feature.name, "version": feature.version}


def _dataset(columns: dict[str, list], meta: dict, source: str) -> Dataset:
    """The `Dataset` of column-oriented `columns` and the metadata of the features in them."""
    wanted = [info["name"] for info in meta["features"]]
    require_no_identity(wanted)
    missing = [name for name in wanted if name not in columns]
    if missing:
        raise ValueError(f"{source} lacks the feature columns {', '.join(missing)}")
    labels = _labels(columns, source)
    try:
        values = np.array(
            [[np.nan if v is None else v for v in columns[name]] for name in wanted], dtype=float
        ).reshape(len(wanted), len(labels))
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"{source}: a feature column holds something that is not a number"
        ) from error
    groups = {c: tuple(str(v) for v in columns[c]) for c in GROUP_COLUMNS if c in columns}
    return Dataset(
        tuple(wanted),
        tuple(int(info["version"]) for info in meta["features"]),
        meta["feature_version"],
        values.T,
        labels,
        groups,
    )


def _labels(columns: dict[str, list], source: str) -> tuple[str, ...]:
    if "label" not in columns:
        raise ValueError(
            f"{source} has no label column: export the sessions with `heartline features export "
            "--runs`, or build the table from a database whose subjects have labels"
        )
    found = [label if label is None else str(label) for label in columns["label"]]
    unlabelled = sum(label in (None, "") for label in found)
    if unlabelled:
        raise ValueError(f"{source}: {unlabelled} of {len(found)} sessions have no label")
    if len(set(found)) < 2:
        raise ValueError(
            f"{source} has one label, {found[0]!r}: a detector learns the difference between two"
            if found
            else f"{source} has no sessions"
        )
    return tuple(found)


NOT_FEATURES = frozenset((*META_COLUMNS, *LABEL_COLUMNS))
"""The columns of a feature table that a model must not be trained on (`features.assemble`,
`features.labels`): who, when and which run."""

IDENTITY = frozenset((*NOT_FEATURES, "ai_session", "time", "created_at"))
"""The columns that name a person, a run, a session of the AI or an absolute time. A model that
reads one learns who or when and not how the time was spent; one that reads the label is the label.
`NOT_FEATURES` and the identifiers of the transcript and of the plugin's source."""


class LeakageError(ValueError):
    """The table or the folds let the label into the score, so a number from them means nothing."""


def require_no_identity(names: Iterable[str]) -> None:
    """Raises `LeakageError` naming each of `names` that is an identity column."""
    found = sorted(IDENTITY.intersection(names))
    if found:
        raise LeakageError(
            f"{', '.join(found)} cannot be a feature: it says who or when, so a model would learn "
            "the group and not the behaviour"
        )

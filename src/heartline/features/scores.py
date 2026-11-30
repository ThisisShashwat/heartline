"""The sessions of one subject scored by a model file (backlog T088, docs/model-card.md).

The feature table is the one `heartline features export` writes, the score is `heartline.scoring`'s
pure Python, and neither needs scikit-learn, so a model somebody sent can be run where it is not
installed. A score is a probability a model gives to one kind of session, never a finding about the
person: every result carries the model's status sentence and the flags' fixed sentence.
"""

import math
from typing import Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field

from heartline.durations.base import EngineParams
from heartline.durations.report import subject_relation
from heartline.features.assemble import chunked_feature_table
from heartline.features.groups import all_columns, all_features
from heartline.features.registry import fingerprint
from heartline.scoring.explain import TOP, contributions
from heartline.scoring.model import Model, check_table, score
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, check_threshold
from heartline.store.queries import resolve_subject

SCHEMA = "heartline.scores/1"


class Contributor(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    column: str
    value: float
    effect: float | None  # a logistic model's share of the log-odds; None for a tree's branch
    text: str


class SessionScore(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    start_time: float
    end_time: float
    heartbeats: int
    probability: float  # of the model's positive label
    contributors: list[Contributor]


class ScoreReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    schema_: Literal["heartline.scores/1"] = Field(default=SCHEMA, alias="schema")
    status: str  # the model's own: a baseline trained on invented data is a placeholder
    note: (
        str  # the flags' fixed sentence, which the caller gives (`features` does not import flags)
    )
    subject: str
    kind: str
    positive: str
    negative: str
    threshold_s: float  # seconds without a heartbeat that end a session
    sessions: list[SessionScore]


def score_subject(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    model: Model,
    params: EngineParams,
    note: str,
    threshold_s: float = DEFAULT_THRESHOLD_S,
    top: int = TOP,
) -> ScoreReport:
    """Every session of `subject` (the only stored one when None) with the model's probability and
    the `top` things that moved it, in the order of the sessions. `note` is printed with the result
    (the commands give the flags' sentence that a score is not a verdict).

    Raises ValueError for a subject that does not exist, a threshold that is not a positive number
    and a model fitted on features this build defines differently (`check_table`).
    """
    features = all_features()
    check_threshold(threshold_s)
    check_table(
        model,
        [f.name for f in features],
        [f.version for f in features],
        fingerprint(features, all_columns()),
    )
    subject = resolve_subject(con, subject)
    with (
        subject_relation(con, subject) as relation,
        chunked_feature_table(con, relation, subject, params, features, threshold_s) as table,
    ):
        columns = [column[0] for column in table.description]
        rows = [dict(zip(columns, row, strict=True)) for row in table.fetchall()]
    return ScoreReport(
        status=model.status,
        note=note,
        subject=subject,
        kind=model.kind,
        positive=model.positive,
        negative=model.negative,
        threshold_s=threshold_s,
        sessions=[_scored(model, row, top) for row in rows],
    )


def _scored(model: Model, row: dict, top: int) -> SessionScore:
    features = {f.name: _number(row[f.name]) for f in model.features}
    return SessionScore(
        start_time=row["start_time"],
        end_time=row["end_time"],
        heartbeats=int(row["heartbeats"]),
        probability=score(model, features),
        contributors=[
            Contributor(column=c.column, value=c.value, effect=c.effect, text=c.text)
            for c in contributions(model, features, top)
        ],
    )


def _number(value: object) -> float | None:
    """A cell of the feature table as a float; None for NULL and for NaN."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return float(value)

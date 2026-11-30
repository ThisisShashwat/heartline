"""A fitted detector as a JSON file and its score in pure Python (backlog T085, docs/model-card.md).

A model is data: the features it reads, what fills a missing one, how the others are scaled and
either a logistic regression's coefficients or a decision tree's nodes. Scoring one session is a
few multiplications, so it needs neither scikit-learn nor numpy, and a model file is read with
`json` and nothing else, so a file somebody sends can be read by eye and never runs code (a pickle
would).

A feature that is missing (NULL in the table) is never a 0: it gets the median of the training
data and, for a feature that was ever missing in training, a column that says it was missing.
"""

import json
import math
import struct
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SCHEMA = "heartline.model/1"
STATUS = "A baseline trained on invented data: a placeholder, not a detector of real behaviour."
MISSING = " is missing"  # the column of a feature `x` that says it was NULL is `x is missing`


class Feature(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    version: int = Field(ge=1)


class Node(BaseModel):
    """A node of the tree. A leaf has no `column`; a branch goes `left` when the column's value is
    at most `threshold` and `right` otherwise (scikit-learn's rule). Children come after their
    parent in the list, so a walk down always ends."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    column: str | None = None
    threshold: float | None = None
    left: int | None = None
    right: int | None = None
    probability: float = Field(ge=0, le=1)  # of the positive label among the training sessions here
    sessions: int = Field(ge=0)


class Trained(BaseModel):
    """What the model was fitted on, so a reader of the file can judge it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sessions: int = Field(ge=0)
    groups: int = Field(ge=0)
    group_by: str
    labels: dict[str, int]  # sessions per label


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_: Literal["heartline.model/1"] = Field(default=SCHEMA, alias="schema")
    kind: Literal["logistic", "tree"]
    status: str
    positive: str  # the label the score is the probability of
    negative: str
    features: list[Feature]
    fingerprint: str  # the registry's fingerprint of the features of the table it was fitted on
    medians: list[float]  # one per feature: what a missing value becomes
    indicators: list[str]  # the features that get a `... is missing` column, in column order
    means: list[float] = []  # logistic: one per feature, what the value is centred on
    scales: list[float] = []  # logistic: one per feature, what it is divided by
    coefficients: list[float] = []  # logistic: one per column
    intercept: float = 0.0
    nodes: list[Node] = []  # tree
    trained: Trained

    @model_validator(mode="after")
    def _consistent(self) -> "Model":
        names = [f.name for f in self.features]
        count = len(names)
        if len(set(names)) != count or not count:
            raise ValueError("the model's features must be one or more different names")
        if len(self.medians) != count:
            raise ValueError("there must be one median for each feature")
        if len(set(self.indicators)) != len(self.indicators) or not set(self.indicators) <= set(
            names
        ):
            raise ValueError("an indicator must name a different feature of the model")
        if self.positive == self.negative:
            raise ValueError("the positive and negative labels must differ")
        numbers = [*self.medians, *self.means, *self.scales, *self.coefficients, self.intercept]
        if not all(math.isfinite(x) for x in numbers):
            raise ValueError("every number in a model must be finite")
        if self.kind == "logistic":
            self._check_logistic(count)
        else:
            self._check_tree()
        return self

    def _check_logistic(self, count: int) -> None:
        if len(self.means) != count or len(self.scales) != count:
            raise ValueError("a logistic model has a mean and a scale for each feature")
        if any(s <= 0 for s in self.scales):
            raise ValueError("every scale must be positive")
        if len(self.coefficients) != count + len(self.indicators):
            raise ValueError("a logistic model has a coefficient for each column")
        if self.nodes:
            raise ValueError("a logistic model has no tree")

    def _check_tree(self) -> None:
        if not self.nodes:
            raise ValueError("a tree model has nodes")
        if self.means or self.scales or self.coefficients:
            raise ValueError("a tree model has no coefficients")
        columns = set(self.columns())
        for position, node in enumerate(self.nodes):
            branch = (node.column, node.threshold, node.left, node.right)
            if all(part is None for part in branch):
                continue
            if any(part is None for part in branch) or node.column not in columns:
                raise ValueError(f"node {position} is neither a leaf nor a branch on a column")
            if not (
                position < node.left < len(self.nodes) and position < node.right < len(self.nodes)
            ):
                raise ValueError(f"node {position} must have children after it, in the list")
            if not math.isfinite(node.threshold):
                raise ValueError(f"node {position} has a threshold that is not a number")

    def columns(self) -> list[str]:
        """The features' names, then a `... is missing` column for each indicator."""
        return [*(f.name for f in self.features), *(i + MISSING for i in self.indicators)]


def check_table(model: Model, names: list[str], versions: list[int], fingerprint: str) -> None:
    """Raises ValueError unless a table whose features are `names` at `versions`, with the
    fingerprint `fingerprint`, is the one the model was fitted on: a feature that was renamed or
    redefined is another feature, and a model that scores it scores something it never saw."""
    ours = {f.name: f.version for f in model.features}
    absent = sorted(set(ours) - set(names))
    if absent:
        raise ValueError(f"the table lacks features the model reads: {', '.join(absent)}")
    theirs = dict(zip(names, versions, strict=True))
    changed = sorted(n for n in ours if theirs[n] != ours[n])
    if changed:
        shown = ", ".join(f"{n} (model {ours[n]}, table {theirs[n]})" for n in changed)
        raise ValueError(f"the table's feature versions differ from the model's: {shown}")
    if fingerprint != model.fingerprint:
        raise ValueError(
            f"the table's feature fingerprint {fingerprint!r} is not the model's "
            f"{model.fingerprint!r}: the features were redefined since it was fitted"
        )


def row_values(model: Model, row: Mapping[str, float | None]) -> list[float]:
    """The model's columns for one session, `row` giving each feature's value (None or NaN when it
    is missing): a missing value is replaced by its median, and the indicator columns say so."""
    values: dict[str, float] = {}
    missing: set[str] = set()
    for feature, median in zip(model.features, model.medians, strict=True):
        value = row.get(feature.name)
        if value is None or math.isnan(value):
            missing.add(feature.name)
            values[feature.name] = median
        else:
            values[feature.name] = float(value)
    return [
        *(values[f.name] for f in model.features),
        *(float(i in missing) for i in model.indicators),
    ]


def score(model: Model, row: Mapping[str, float | None]) -> float:
    """The probability of the model's positive label for one session, from `row`'s features."""
    values = row_values(model, row)
    return _logistic(model, values) if model.kind == "logistic" else _tree(model, values)


def _logistic(model: Model, values: list[float]) -> float:
    count = len(model.features)
    scaled = [
        (v - m) / s for v, m, s in zip(values[:count], model.means, model.scales, strict=True)
    ]
    z = model.intercept + math.fsum(
        c * x for c, x in zip(model.coefficients, [*scaled, *values[count:]], strict=True)
    )
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


def _tree(model: Model, values: list[float]) -> float:
    return tree_path(model, values)[1].probability


def tree_path(model: Model, values: list[float]) -> tuple[list[tuple[Node, bool]], Node]:
    """The branches a session passes and the leaf it ends in. Each branch is the node and whether
    the session went left, its column's value being at most the threshold. scikit-learn compares a
    tree's columns as 32-bit floats, so this does too: a value within a rounding error of a
    threshold goes the way it goes there."""
    column = {name: _float32(v) for name, v in zip(model.columns(), values, strict=True)}
    node, steps = model.nodes[0], []
    while node.column is not None:
        left = column[node.column] <= node.threshold
        steps.append((node, left))
        node = model.nodes[node.left if left else node.right]
    return steps, node


def _float32(value: float) -> float:
    try:
        return struct.unpack("f", struct.pack("f", value))[0]
    except OverflowError:  # too big for 32 bits, which scikit-learn refuses and this can order
        return math.copysign(math.inf, value)


def dumps(model: Model) -> str:
    """The model as the text of its file: indented JSON with the schema first."""
    body = model.model_dump(by_alias=True, mode="json")
    return json.dumps({"schema": body.pop("schema"), **body}, indent=2) + "\n"


def save(model: Model, path: Path) -> None:
    path.write_text(dumps(model), encoding="utf-8")


def load(path: Path) -> Model:
    """The model in the file `path`. The file is read as JSON text and checked, and nothing in it is
    run. Raises ValueError for a file that is not there, not UTF-8 text, not JSON or not a model."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"{path} cannot be read as a text file: {error}") from error
    try:
        return Model.model_validate_json(text)
    except ValidationError as error:
        first = error.errors()[0]
        place = ".".join(str(p) for p in first["loc"])
        said = f"{place}: {first['msg']}" if place else first["msg"]
        raise ValueError(f"{path} is not a heartline model: {said}") from error

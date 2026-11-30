"""A model's decision in words (backlog T088, docs/model-card.md).

`describe` writes the whole model out: a logistic regression's coefficients ranked by size, or a
tree's rules. `contributions` says what pushed one session's score: a logistic model's columns by
the size of their share of the log-odds, or the branches of the tree the session went down. Both
read the model file and nothing else, so they work where scikit-learn is not installed, and none of
it is a verdict: the model is a placeholder unless its `status` says otherwise.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from heartline.scoring.model import Model, Node, row_values, tree_path

TOP = 3


@dataclass(frozen=True)
class Contribution:
    column: str
    value: float  # what the model read: a missing feature's median, or 0 or 1 for `x is missing`
    effect: float | None  # logistic: coefficient times the standardised value, in log-odds
    text: str


def contributions(
    model: Model, row: Mapping[str, float | None], top: int = TOP
) -> list[Contribution]:
    """What moved the score of one session. A logistic model: the `top` columns whose coefficient
    times the standardised value is furthest from 0, in that order (the intercept is not one). A
    tree: every branch the session passed, in order, as the comparison it made."""
    values = row_values(model, row)
    if model.kind == "logistic":
        return _shares(model, values)[:top]
    steps, _ = tree_path(model, values)
    columns = dict(zip(model.columns(), values, strict=True))
    return [_branch(node, columns[node.column], left) for node, left in steps]


def describe(model: Model) -> str:
    """The model in words: its kind, what it tells apart, what it was fitted on, then either every
    coefficient (largest first) or the tree's rules."""
    lines = [_opening(model), _caution(model)]
    lines += _coefficients(model) if model.kind == "logistic" else _rules(model, 0, 0)
    return "\n".join([*lines, model.status])


def _shares(model: Model, values: list[float]) -> list[Contribution]:
    count = len(model.features)
    scaled = [(v - m) / s for v, m, s in zip(values, model.means, model.scales, strict=False)]
    columns = model.columns()
    shares = []
    for n, (column, value) in enumerate(zip(columns, values, strict=True)):
        seen = scaled[n] if n < count else value
        effect = model.coefficients[n] * seen
        direction = "towards" if effect >= 0 else "away from"
        text = f"{column} {value:.4g}: {effect:+.3f} log-odds, {direction} {model.positive}"
        shares.append(Contribution(column, value, effect, text))
    return sorted(shares, key=lambda c: (-abs(c.effect), c.column))


def _branch(node: Node, value: float, left: bool) -> Contribution:
    relation = "at most" if left else "above"
    text = f"{node.column} {value:.4g} is {relation} {node.threshold:.4g}"
    return Contribution(node.column, value, None, text)


def _opening(model: Model) -> str:
    trained = model.trained
    kind = "Logistic regression" if model.kind == "logistic" else "Decision tree"
    labels = ", ".join(f"{label} {n}" for label, n in sorted(trained.labels.items()))
    return (
        f"{kind} telling `{model.positive}` from `{model.negative}`, fitted on {trained.sessions} "
        f"sessions of {trained.groups} groups (one group is one {trained.group_by}): {labels}. "
        f"It reads {len(model.features)} features, fingerprint {model.fingerprint}."
    )


def _caution(model: Model) -> str:
    if model.kind == "tree":
        return (
            "Each rule compares a column with a threshold: a session goes left when the value is "
            "at most the threshold. A leaf gives the share of the training sessions there that "
            f"were `{model.positive}`."
        )
    return (
        f"A coefficient is the change in the log-odds of `{model.positive}` for a session one "
        "standard deviation above the feature's training mean (a missing value is read as the "
        "training median, and `x is missing` is 0 or 1). Positive raises the score."
    )


def _coefficients(model: Model) -> list[str]:
    each = zip(model.features, model.means, model.scales, strict=True)
    spread = {f.name: (m, s) for f, m, s in each}
    lines = []
    for column, coefficient in sorted(
        zip(model.columns(), model.coefficients, strict=True), key=lambda p: (-abs(p[1]), p[0])
    ):
        mean, scale = spread.get(column, (None, None))
        about = "" if mean is None else f"  (mean {mean:.4g}, one standard deviation {scale:.4g})"
        lines.append(f"  {coefficient:+.4f}  {column}{about}")
    return [*lines, f"  intercept {model.intercept:+.4f}"]


def _rules(model: Model, index: int, depth: int) -> list[str]:
    node, pad = model.nodes[index], "  " * (depth + 1)
    if node.column is None:
        text = f"{node.probability:.3f} {model.positive} ({node.sessions} training sessions)"
        return [f"{pad}-> {text}"]
    lines = [f"{pad}if {node.column} <= {node.threshold:.4g}:"]
    lines += _rules(model, node.left, depth + 1)
    return [*lines, f"{pad}else:", *_rules(model, node.right, depth + 1)]

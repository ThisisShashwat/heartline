"""What a format parser hands the runner: heartbeats, and rows that could not become one.

A row that fails validation is never an exception. It becomes a `Rejected` with the reason, and the
runner stores it in `rejects` (architecture.md section 3, rule 4).
"""

from collections.abc import Callable
from typing import NamedTuple

from pydantic import ValidationError

from heartline.model.heartbeat import Heartbeat


class Rejected(NamedTuple):
    index: int  # position of the row in the source array, counting from 0
    reason: str
    raw: object  # the row exactly as the source had it


def map_row(
    index: int,
    raw: object,
    source_format: str,
    accepted: frozenset[str],
    renames: dict[str, str] | None = None,
    ignored: frozenset[str] = frozenset(),
    derive: Callable[[dict], dict] | None = None,
) -> Heartbeat | Rejected:
    """Turn one source row into a heartbeat of `source_format`, or say why it is not one.

    A row must be a JSON object whose keys are all in `accepted`, so a column the source adds later
    is rejected by name and never silently dropped. `renames` maps a source key to its canonical
    name and `ignored` keys are dropped on purpose. `derive` gets the raw row and returns canonical
    fields that are added to, or replace, the renamed ones (a lookup, or a value in another shape).
    `accepted` holds source names, so it never contains `source_format` and a file cannot override
    the format it was read as.
    """
    if not isinstance(raw, dict):
        return Rejected(index, "row is not a JSON object", raw)
    unknown = raw.keys() - accepted
    if unknown:
        return Rejected(index, f"unknown field: {', '.join(sorted(unknown))}", raw)
    renames = renames or {}
    fields = {renames.get(key, key): value for key, value in raw.items() if key not in ignored}
    if derive:
        fields |= derive(raw)
    try:
        return Heartbeat.model_validate({**fields, "source_format": source_format})
    except ValidationError as error:
        return Rejected(index, describe(error), raw)


def describe(error: ValidationError) -> str:
    """One line for the `rejects` table: each problem as `field: message`, in the model's order."""
    return "; ".join(
        f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
        for problem in error.errors(include_url=False)
    )

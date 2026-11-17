"""What a format parser hands the runner: heartbeats, and rows that could not become one.

A row that fails validation is never an exception. It becomes a `Rejected` with the reason, and the
runner stores it in `rejects` (architecture.md section 3, rule 4).
"""

from typing import NamedTuple

from pydantic import ValidationError

from heartline.model.heartbeat import Heartbeat


class Rejected(NamedTuple):
    index: int  # position of the row in the source array, counting from 0
    reason: str
    raw: object  # the row exactly as the source had it


def build_heartbeat(
    index: int, source_format: str, fields: dict, raw: object
) -> Heartbeat | Rejected:
    """Validate `fields` (already renamed to canonical names) as a heartbeat of `source_format`."""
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

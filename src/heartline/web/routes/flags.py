"""The flags: what in the data a reviewer may want to look at, each with its evidence."""

from fastapi import APIRouter

from heartline.flags import report
from heartline.flags.evaluate import build_flag_report
from heartline.web.deps import Cursor
from heartline.web.models import Flags
from heartline.web.params import FlagsParams

router = APIRouter(prefix="/api")


@router.get("/flags")
def flags(cur: Cursor, query: FlagsParams) -> Flags:
    """What `heartline flags --json` prints, with the flags' own default thresholds (the API has no
    `heartline.toml`): every flag asked for, with the settings it used, how much evidence it found
    and the first `limit` rows of it."""
    found = build_flag_report(
        cur,
        query.subject,
        query.flag,
        query.engine_params(),
        query.limit,
        threshold_s=query.threshold,
    )
    return Flags.model_validate(report.as_dict(found))

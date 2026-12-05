"""The engine contract (architecture.md section 7.1).

An engine reads a relation of ONE subject's heartbeats and returns a credit table with a row for
every heartbeat: the seconds its gap earned and why. Totals, breakdowns and per-day numbers are
plain SQL aggregates on top, so engines differ only in how credit is assigned. No row order is
promised, so a caller that needs one sorts.
"""

import math
from dataclasses import dataclass
from typing import ClassVar, Literal, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import duckdb

from heartline.model.heartbeat import Heartbeat

Fidelity = Literal["reference-sql", "reference-code", "documented"]

# `first` starts a partition and credits 0. `joined` credits the whole gap, `capped` the timeout
# in place of a longer gap (Hackatime). `dropped` credits nothing for a gap beyond the timeout and
# `split` is a gap an engine cuts for another reason, such as a change of project (Wakapi).
OUTCOMES = ("first", "joined", "capped", "dropped", "split")

# A row is about one heartbeat, `seq`: the one that ends the gap `gap_s`, measured from `prev_seq`.
# `owner_seq` is the heartbeat whose attributes receive the credit. Engines disagree about that:
# Hackatime credits the later heartbeat of a pair (`owner_seq = seq`), Wakapi the duration being
# extended (the earlier one). `seq` is what two engines' tables are joined on.
CREDIT_COLUMNS = ("seq", "owner_seq", "prev_seq", "time", "gap_s", "credit_s", "outcome")

# The heartbeat columns a credit table can be grouped by. They go into SQL text, so the list is
# fixed here and `time` is left out because the credit table has a column of that name already.
GROUPABLE = tuple(column for column in Heartbeat.model_fields if column not in CREDIT_COLUMNS)

# A group that is not a column: the local calendar day of `time` in `EngineParams.tz`, which is
# what Hackatime's `daily_durations` groups by. A gap is measured inside a day only.
DAY = "day"


@dataclass(frozen=True)
class EngineParams:
    timeout_s: float | None = None  # None means the engine's default
    group_by: tuple[str, ...] = ()  # heartbeat columns, e.g. ("project",)
    tz: str = "UTC"  # engines that split on local midnight
    window: tuple[float, float] | None = None  # [start, end) epoch seconds
    scope: str = "all"  # a named predicate, architecture.md section 7.2

    def __post_init__(self):
        if self.timeout_s is not None and not (0 < self.timeout_s < math.inf):
            raise ValueError(
                f"the timeout must be a positive number of seconds, got {self.timeout_s!r}"
            )
        unknown = [column for column in self.group_by if column not in (*GROUPABLE, DAY)]
        if unknown or len(set(self.group_by)) != len(self.group_by):
            available = ", ".join((*GROUPABLE, DAY))
            raise ValueError(f"cannot group by {self.group_by}, available: {available}")
        if DAY in self.group_by:
            check_zone(self.tz)


def check_zone(name: str) -> None:
    """Raises ValueError unless `name` is an IANA zone, since it goes into SQL text."""
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):  # OSError: Windows, a name such as `"`
        raise ValueError(f"unknown time zone {name!r}, use a name such as Asia/Kolkata") from None


class DurationEngine(Protocol):
    name: ClassVar[str]
    fidelity: ClassVar[Fidelity]
    default_timeout_s: ClassVar[float]
    description: ClassVar[str]  # one or two sentences for the CLI, with how far to trust it
    grouping: ClassVar[str]  # what `group_by` means for this engine, for the CLI

    def credits(
        self, con: duckdb.DuckDBPyConnection, relation: str, params: EngineParams
    ) -> duckdb.DuckDBPyRelation:
        """The credit table (`CREDIT_COLUMNS`) of the heartbeats in `relation`, a table or view."""
        ...


def timeout_of(engine: DurationEngine, params: EngineParams) -> float:
    return engine.default_timeout_s if params.timeout_s is None else params.timeout_s


def server_integer(total_s: float) -> int:
    """The whole seconds a server reports for a float total.

    Hackatime ends `duration_seconds` in `COALESCE(SUM(duration), 0)::integer` over float seconds.
    A DOUBLE cast rounds half to even and `round` does the same, so 0.5 and 2.5 give 0 and 2 and
    1.5 gives 2. A DECIMAL sum would round half away from zero instead, which is why `time` is a
    DOUBLE (architecture.md section 7.3, Rounding).
    """
    return round(total_s)

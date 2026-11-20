"""The columns of the cohort table (backlog T078, docs/cohort.md): what each one is called, its type
and its definition, from the engines, features and flags that are registered.

The order is fixed: who the subject is, how much of it there is, each engine's total, then each
chosen feature's median and 90th percentile over the subject's sessions, then for each flag the
sessions it has evidence in and the seconds of credit inside them. No column combines two flags.
"""

from dataclasses import dataclass

from heartline.durations.registry import ENGINES
from heartline.features.registry import Feature
from heartline.flags.registry import Flag, check_unique

PERCENTILES = (("p50", 0.5), ("p90", 0.9))
FLAG_CREDIT_ENGINE = "hackatime"  # the engine whose seconds a flag's sessions are said to cover
DTYPES = ("VARCHAR", "BIGINT", "DOUBLE")


@dataclass(frozen=True)
class Column:
    name: str
    dtype: str  # one of DTYPES, which is also what the Parquet file writes
    definition: str  # one sentence, including what a NULL means

    @property
    def numeric(self) -> bool:
        return self.dtype != "VARCHAR"


IDENTITY = (
    Column("subject", "VARCHAR", "The subject, as it was imported."),
    Column(
        "label", "VARCHAR", "What labels the subject (CSV or file header), NULL when nothing does."
    ),
)

FACTS = (
    Column("heartbeats", "BIGINT", "The heartbeats the scope and the window leave."),
    Column("first_time", "DOUBLE", "Epoch seconds of the first of them, NULL when there are none."),
    Column("last_time", "DOUBLE", "Epoch seconds of the last of them, NULL when there are none."),
    Column(
        "active_days",
        "BIGINT",
        "The calendar days in the time zone asked for on which at least one of them falls.",
    ),
    Column("sessions", "BIGINT", "The sessions they make at the threshold asked for."),
)


def percentile_name(feature: str, suffix: str) -> str:
    return f"{feature}_{suffix}"


def flag_sessions_name(flag_id: str) -> str:
    return f"flag_{flag_id}_sessions"


def flag_rows_name(flag_id: str) -> str:
    return f"flag_{flag_id}_rows"


def flag_credited_name(flag_id: str) -> str:
    return f"flag_{flag_id}_credited_s"


def credited_name(engine: str) -> str:
    return f"credited_s_{engine}"


def cohort_columns(features: list[Feature], flags: list[Flag]) -> list[Column]:
    """Every column of the table, in order. Raises ValueError for a name two columns share."""
    columns = [*IDENTITY, *FACTS, *_credits(), *_percentiles(features), *_flags(flags)]
    check_unique([column.name for column in columns])
    return columns


def _credits() -> list[Column]:
    return [
        Column(
            credited_name(name),
            "DOUBLE",
            f"The seconds the {name} engine credits for all of the heartbeats, the gaps between "
            "sessions included.",
        )
        for name in ENGINES
    ]


def _percentiles(features: list[Feature]) -> list[Column]:
    return [
        Column(
            percentile_name(feature.name, suffix),
            "DOUBLE",
            f"The {_ordinal(share)} of {feature.name} over the subject's sessions, NULL when no "
            f"session has a value. {feature.definition}",
        )
        for feature in features
        for suffix, share in PERCENTILES
    ]


def _ordinal(share: float) -> str:
    return "median" if share == 0.5 else f"{share * 100:g}th percentile"


def _flags(flags: list[Flag]) -> list[Column]:
    return [column for flag in flags for column in flag_columns(flag)]


def flag_columns(flag: Flag) -> list[Column]:
    """The two columns a flag has in the cohort table: the sessions with evidence and the credit
    inside them."""
    return [
        Column(
            flag_sessions_name(flag.id),
            "BIGINT",
            f"The sessions that have at least one piece of evidence of {flag.id}.",
        ),
        Column(
            flag_credited_name(flag.id),
            "DOUBLE",
            f"The seconds the {FLAG_CREDIT_ENGINE} engine credits inside those sessions.",
        ),
    ]

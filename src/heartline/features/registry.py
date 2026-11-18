"""What a feature is (backlog T035, architecture.md section 10).

A feature is one number per session, and it is defined three ways that have to agree: a name, a
sentence a reviewer can read, and the SQL that computes it. The SQL is an aggregate expression over
the rows of one session (`assemble.INPUT_COLUMNS`), so a feature is evaluated for every session in
one query. `version` changes when the SQL or the meaning does, and a feature that is renamed or
redefined is a new feature as far as a model trained on the old one is concerned.
"""

import hashlib
import json
import re
from dataclasses import dataclass

DTYPES = ("BIGINT", "DOUBLE")  # DuckDB type names, which are also what the Parquet export writes

NAME = re.compile(r"[a-z][a-z0-9_]*")


SESSION = "PARTITION BY session ORDER BY time, seq"  # the window of a column that looks back


@dataclass(frozen=True)
class InputColumn:
    """A value computed for each heartbeat, for the features that need to look at its neighbours
    (a switch is a heartbeat whose entity differs from the one before). `sql` is an expression
    over the input row and may use a window, `OVER (SESSION)` for one that stays in the session."""

    name: str
    sql: str

    def __post_init__(self):
        if not NAME.fullmatch(self.name):
            raise ValueError(
                f"a column name is lower case letters, digits and _, got {self.name!r}"
            )


def credit_column(engine: str) -> str:
    """The input column with the credit of the gap into each heartbeat under the engine `engine`
    (0 when the engine has no row for it)."""
    return f"credit_{engine}"


@dataclass(frozen=True)
class Feature:
    name: str  # a lower case identifier: it becomes a column name
    version: int
    dtype: str  # one of DTYPES
    definition: str  # one sentence, including what a NULL means
    sql: str  # an aggregate over the rows of one session

    def __post_init__(self):
        if not NAME.fullmatch(self.name):
            raise ValueError(
                f"a feature name is lower case letters, digits and _, got {self.name!r}"
            )
        if self.dtype not in DTYPES:
            raise ValueError(f"feature {self.name}: dtype {self.dtype!r}, available: {DTYPES}")
        if self.version < 1:
            raise ValueError(f"feature {self.name}: the version starts at 1, got {self.version}")
        if "\n" in self.definition or not self.definition.endswith("."):
            raise ValueError(f"feature {self.name}: the definition is one sentence ending in '.'")


def fingerprint(features: list[Feature], columns: list[InputColumn]) -> str:
    """Twelve hex digits that change whenever a feature's name, version, type or SQL changes, or an
    input column's name or SQL does. It does not cover the base columns `assemble` builds (the
    sessionizer's, the credits, `local_time`), so a change to those bumps the `version` of the
    features that read them."""
    wanted = [[f.name, f.version, f.dtype, f.sql] for f in features]
    inputs = [[c.name, c.sql] for c in columns]
    return hashlib.sha256(json.dumps([wanted, inputs]).encode()).hexdigest()[:12]


def check_unique[T: (Feature, InputColumn)](items: list[T]) -> list[T]:
    """`items` unchanged, or a ValueError naming a name that two of them share."""
    names = [item.name for item in items]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ValueError(f"names must be unique, repeated: {', '.join(repeated)}")
    return items

"""What a feature is (backlog T035, architecture.md section 10).

A feature is one number per session, and it is defined three ways that have to agree: a name, a
sentence a reviewer can read, and the SQL that computes it. The SQL is an aggregate expression over
the rows of one session (`assemble.INPUT_COLUMNS`), so a feature is evaluated for every session in
one query. `version` changes when the SQL or the meaning does, and a feature that is renamed or
redefined is a new feature as far as a model trained on the old one is concerned.
"""

import re
from dataclasses import dataclass

DTYPES = ("BIGINT", "DOUBLE")  # DuckDB type names, which are also what the Parquet export writes

NAME = re.compile(r"[a-z][a-z0-9_]*")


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


def check_unique(features: list[Feature]) -> list[Feature]:
    """`features` unchanged, or a ValueError naming a name that two of them share."""
    names = [feature.name for feature in features]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ValueError(f"feature names must be unique, repeated: {', '.join(repeated)}")
    return features

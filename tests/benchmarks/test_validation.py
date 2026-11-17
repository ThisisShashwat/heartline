"""How fast `Heartbeat.model_validate` is, which sets the ceiling for any import (T006).

Run with `uv run pytest -m slow -s tests/benchmarks/test_validation.py`.
"""

import time

import pytest

from benchmarks.rows import CLI_ROW, EXPORT_ROW
from heartline.model.heartbeat import Heartbeat

pytestmark = pytest.mark.slow

CALLS = 1_000_000


def rate(row: dict) -> float:
    validate = Heartbeat.model_validate
    start = time.perf_counter()
    for _ in range(CALLS):
        validate(row)
    return CALLS / (time.perf_counter() - start)


@pytest.mark.parametrize(
    ("label", "row"),
    [("hackatime export row", EXPORT_ROW), ("wakatime-cli row", CLI_ROW)],
)
def test_model_validate_rate(label, row):
    per_second = rate(row)
    print(f"{label}: {CALLS:,} model_validate calls, {per_second:,.0f} rows/s")
    assert per_second > 5_000

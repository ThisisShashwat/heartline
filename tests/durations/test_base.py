import math
from dataclasses import FrozenInstanceError

import pytest

from heartline.durations.base import (
    CREDIT_COLUMNS,
    GROUPABLE,
    OUTCOMES,
    EngineParams,
    timeout_of,
)
from heartline.durations.hackatime import Hackatime


def test_params_default_to_the_engines_own_choices():
    params = EngineParams()
    assert params == EngineParams(None, (), "UTC", None, "all")


def test_params_are_immutable():
    with pytest.raises(FrozenInstanceError):
        EngineParams().timeout_s = 5


@pytest.mark.parametrize("bad", [0, -1, -0.5, math.nan, math.inf])
def test_a_timeout_must_be_a_positive_number(bad):
    with pytest.raises(ValueError, match="the timeout must be a positive number of seconds"):
        EngineParams(timeout_s=bad)


def test_group_columns_are_heartbeat_columns_except_time():
    assert EngineParams(group_by=("project", "language")).group_by == ("project", "language")
    assert "project" in GROUPABLE
    assert "time" not in GROUPABLE


@pytest.mark.parametrize(
    "bad", [("nope",), ("project", "project"), ("time",), ("project; DROP TABLE heartbeats",)]
)
def test_an_unknown_or_repeated_group_column_is_refused(bad):
    with pytest.raises(ValueError, match="cannot group by"):
        EngineParams(group_by=bad)


def test_timeout_falls_back_to_the_engines_default():
    assert timeout_of(Hackatime(), EngineParams()) == 120.0
    assert timeout_of(Hackatime(), EngineParams(timeout_s=900)) == 900


def test_vocabulary_is_stable():
    assert OUTCOMES == ("first", "joined", "capped", "dropped", "split")
    assert CREDIT_COLUMNS == (
        "seq",
        "owner_seq",
        "prev_seq",
        "time",
        "gap_s",
        "credit_s",
        "outcome",
    )

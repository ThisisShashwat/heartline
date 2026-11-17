from typing import get_args

import pytest

from heartline.durations.base import Fidelity
from heartline.durations.registry import ENGINES, get_engine


def test_engines_are_keyed_by_their_name():
    assert ENGINES
    assert all(key == engine.name for key, engine in ENGINES.items())


def test_the_hackatime_engine_is_registered():
    assert get_engine("hackatime") is ENGINES["hackatime"]


@pytest.mark.parametrize("engine", ENGINES.values(), ids=list(ENGINES))
def test_every_engine_states_what_the_contract_needs(engine):
    assert engine.fidelity in get_args(Fidelity)
    assert engine.default_timeout_s > 0
    assert callable(engine.credits)


def test_an_unknown_engine_lists_the_known_ones():
    with pytest.raises(ValueError, match="unknown engine 'nope', available: hackatime"):
        get_engine("nope")

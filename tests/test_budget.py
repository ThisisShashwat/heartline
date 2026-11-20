"""`examples(n)`: a property's own count, kept under `ci` and scaled down under a light profile."""

import pytest
from hypothesis import HealthCheck, settings

from budget import FLOOR, examples


def count_under(profile_examples: int, asked: int) -> int:
    """What `examples(asked)` gives while a profile of `profile_examples` is the loaded one."""
    previous = settings.get_current_profile_name()
    settings.register_profile("budget-probe", max_examples=profile_examples)
    settings.load_profile("budget-probe")
    try:
        return examples(asked).max_examples
    finally:
        settings.load_profile(previous)


@pytest.mark.parametrize(
    ("asked", "wanted"),
    [(25, 5), (60, 12), (100, 20), (150, 30), (40, 8)],
)
def test_the_default_profile_of_20_runs_a_fifth_of_the_count(asked, wanted):
    # 20 examples is a fifth of the 100 that the default profile used to run: 25 x 1/5 = 5,
    # 60 x 1/5 = 12, 100 x 1/5 = 20, 150 x 1/5 = 30 and 40 x 1/5 = 8.
    assert count_under(20, asked) == wanted


def test_a_count_is_never_below_the_floor():
    assert count_under(20, 10) == FLOOR
    assert count_under(1, 150) == FLOOR


@pytest.mark.parametrize("profile_examples", [100, 200, 1000])
def test_a_profile_of_100_or_more_runs_the_count_as_asked(profile_examples):
    assert count_under(profile_examples, 25) == 25
    assert count_under(profile_examples, 150) == 150


def test_the_other_settings_are_passed_through():
    found = examples(25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    assert found.deadline is None
    assert HealthCheck.too_slow in found.suppress_health_check

"""How many examples a property test that sets its own number runs (docs/releasing.md).

A property whose examples are heavy (an example builds databases, writes files or runs a command,
0.1 to 1.5 s each) names its own count, which beats the Hypothesis profile. `examples(25)` runs 25
under the `ci` profile, the one CI and the release checklist use, and the same share of 25 as the
default profile has of 100 everywhere else, so a property is never relatively heavier in an
everyday run than the others are.
"""

from hypothesis import settings

# What a profile of 100 examples was before the default one was lowered (tests/conftest.py).
FULL = 100
FLOOR = 5  # fewer would not be a property at all


def share() -> float:
    """The share of the full effort the loaded profile asks for: 1 under `ci`, 1/5 by default."""
    return min(1.0, settings.default.max_examples / FULL)


def examples(count: int, **options) -> settings:
    """`settings` for `count` examples under `ci`, and fewer under a lighter profile."""
    return settings(max_examples=max(FLOOR, round(count * share())), **options)


def stride(step: int) -> int:
    """The step of a test that walks a file one `step` at a time (the cuts of an import): `step`
    under `ci`, and longer under a lighter profile, at most 4 times, so a light run still tries
    a cut every few dozen bytes."""
    return round(step / max(share(), 0.25))

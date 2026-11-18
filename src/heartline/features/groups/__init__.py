"""The feature groups. A group is a module with a `FEATURES` list; add it here to register it."""

from heartline.features.groups import prompt, timing
from heartline.features.registry import Feature, check_unique


def all_features() -> list[Feature]:
    """Every registered feature, group by group, in the order a table lists them."""
    return check_unique([*timing.FEATURES, *prompt.FEATURES])

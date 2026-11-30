"""The feature groups. A group is a module with a `FEATURES` list and, when its features look at
neighbouring heartbeats or at the local clock, a `COLUMNS` list; add it here to register it."""

from heartline.features.groups import entity, prompt, source, timeofday, timing
from heartline.features.registry import Feature, InputColumn, check_unique


def all_features() -> list[Feature]:
    """Every registered feature, group by group, in the order a table lists them."""
    groups = [timing, prompt, entity, timeofday, source]
    return check_unique([feature for group in groups for feature in group.FEATURES])


def all_columns() -> list[InputColumn]:
    """Every per-heartbeat column the registered features may use, group by group."""
    return check_unique([*entity.COLUMNS, *timeofday.COLUMNS])

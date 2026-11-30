"""The flag rules. A rule is a module with a `FLAGS` list; add it here to register it."""

from heartline.flags.registry import Flag, check_unique
from heartline.flags.rules import activity, clock, coverage, source, timing


def all_flags() -> list[Flag]:
    """Every registered flag, module by module, in the order a report lists them."""
    flags = [*clock.FLAGS, *timing.FLAGS, *activity.FLAGS, *coverage.FLAGS, *source.FLAGS]
    check_unique([flag.id for flag in flags])
    return flags


def get_flag(flag_id: str) -> Flag:
    """The flag with this id. Raises ValueError listing the ids when there is none."""
    for flag in all_flags():
        if flag.id == flag_id:
            return flag
    raise ValueError(f"unknown flag {flag_id!r}, available: {', '.join(f.id for f in all_flags())}")

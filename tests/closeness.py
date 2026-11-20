"""Comparing JSON the library built twice, where floats may differ in their last bits."""

import pytest


def close(actual, expected) -> bool:
    """`actual` is `expected` with every float equal to a billionth. Two runs over one database add
    a session's floats in the order the join gives them, which can differ in the last bits (run 025
    found the same in the feature table), so JSON text of two runs is not compared as text."""
    if isinstance(expected, dict):
        same = actual.keys() == expected.keys()
        return same and all(close(actual[key], expected[key]) for key in expected)
    if isinstance(expected, list):
        pairs = zip(actual, expected, strict=True) if len(actual) == len(expected) else None
        return pairs is not None and all(close(a, e) for a, e in pairs)
    if isinstance(expected, float):
        return actual == pytest.approx(expected, rel=1e-9, abs=1e-9)
    return actual == expected

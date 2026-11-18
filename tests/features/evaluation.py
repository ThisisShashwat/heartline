"""Helpers shared by the feature tests: evaluate features on the stored heartbeats and compare."""

import pytest

from heartline.durations.base import EngineParams
from heartline.durations.report import subject_relation
from heartline.features.assemble import session_features

NINE = 1_699_952_400  # 09:00:00 UTC on 14 November 2023


def evaluate(con, features, params=None, threshold_s=900.0, subject="me"):
    """One dict per session, from `session_features`, fetched while the subject's view exists."""
    with subject_relation(con, subject) as relation:
        found = session_features(con, relation, params or EngineParams(), features, threshold_s)
        return [dict(zip(found.columns, row, strict=True)) for row in found.fetchall()]


def same(actual, expected):
    if expected is None or actual is None:
        return actual is expected
    return actual == pytest.approx(expected, rel=1e-9, abs=1e-9)


def assert_same(actual: dict, expected: dict):
    wrong = {k: (actual[k], v) for k, v in expected.items() if not same(actual[k], v)}
    assert not wrong, f"(actual, expected) differ for {wrong}"

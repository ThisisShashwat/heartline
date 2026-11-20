"""The examples in docs/web.md are what the API answers on the synthetic day."""

import json
import re
from pathlib import Path

import pytest

DOC = Path(__file__).parents[2] / "docs" / "web.md"
BLOCK = re.compile(r"```text\nGET (\S+)\n(.*?)```", re.DOTALL)


def examples() -> list[tuple[str, str]]:
    """The (path, JSON) pairs of the fenced text blocks that start with `GET`."""
    return BLOCK.findall(DOC.read_text(encoding="utf-8"))


def test_the_page_has_the_examples_it_shows():
    assert [path for path, _ in examples()] == [
        "/api/subjects",
        "/api/summary?subject=demo",
        "/api/heartbeats?subject=demo&limit=4",
        "/api/durations?subject=demo&engine=hackatime&group_by=day&tz=Asia/Kolkata",
        "/api/cohort/flags?flag=future_time",
    ]


@pytest.mark.parametrize(("path", "shown"), examples())
def test_an_example_is_the_answer(demo_client, path, shown):
    response = demo_client.get(path)
    assert response.status_code == 200
    assert response.json() == json.loads(shown)

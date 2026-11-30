"""docs/features.md lists every registered feature with its registered definition."""

from pathlib import Path

from heartline.features.groups import all_features, entity, prompt, source, timeofday, timing
from heartline.features.labels import LABEL_COLUMNS

DOC = Path(__file__).parents[2] / "docs" / "features.md"
START, END = "<!-- features:start -->", "<!-- features:end -->"
GROUPS = {
    "timing": timing,
    "prompt": prompt,
    "entity": entity,
    "timeofday": timeofday,
    "source": source,
}


def registry_table() -> str:
    rows = ["| feature | group | type | version | definition |", "|---|---|---|---|---|"]
    for name, group in GROUPS.items():
        rows += [
            f"| `{f.name}` | {name} | {f.dtype} | {f.version} | {f.definition} |"
            for f in group.FEATURES
        ]
    return "\n".join(rows)


def doc_table() -> str:
    text = DOC.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text.count(START) == 1, "the table start marker is missing"
    assert text.count(END) == 1, "the table end marker is missing"
    return text.split(START)[1].split(END)[0].strip()


def test_the_table_in_the_doc_is_the_registry_table():
    assert doc_table() == registry_table(), (
        "docs/features.md is out of date: regenerate its table from the registry"
    )


def test_every_registered_feature_is_in_the_doc():
    names = {f"`{f.name}`" for f in all_features()}
    assert names <= set(doc_table().replace("|", " ").split())
    assert sum(len(group.FEATURES) for group in GROUPS.values()) == len(all_features())


def test_the_doc_names_the_columns_that_are_not_features():
    text = DOC.read_text(encoding="utf-8")
    for column in ("subject", "session_id", "start_time", "end_time", *LABEL_COLUMNS):
        assert f"`{column}`" in text


def test_the_doc_carries_the_prompt_count_warning():
    assert "`prompt_count == 1` is fixed by construction" in DOC.read_text(encoding="utf-8")

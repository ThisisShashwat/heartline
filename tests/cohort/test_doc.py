"""docs/cohort.md lists the columns the cohort table has, as the code defines them (T078)."""

from pathlib import Path

from heartline.cohort.columns import IDENTITY, cohort_columns
from heartline.cohort.evidence import evidence_columns
from heartline.cohort.outliers import DEFAULT_LIMIT, MIN_SUBJECTS, NORMAL_SCALE
from heartline.cohort.outliers import NOT_A_VERDICT as OUTLIER_SENTENCE
from heartline.features.groups import all_features
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags

DOC = Path(__file__).parents[2] / "docs" / "cohort.md"


def between(start: str, end: str) -> str:
    text = DOC.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text.count(start) == 1, f"the marker {start} is missing or repeated"
    assert text.count(end) == 1, f"the marker {end} is missing or repeated"
    return text.split(start)[1].split(end)[0].strip()


def table(rows) -> str:
    lines = ["| column | type | definition |", "|---|---|---|"]
    return "\n".join(lines + [f"| `{name}` | {dtype} | {text} |" for name, dtype, text in rows])


def generic(flag, column):
    """A flag's column as the doc writes it, with the flag's id left out."""
    return (
        column.name.replace(flag.id, "<id>"),
        column.dtype,
        column.definition.replace(flag.id, "the flag"),
    )


def test_the_fixed_columns_are_the_ones_the_code_has_with_no_feature_and_no_flag():
    fixed = cohort_columns([], [])
    rows = [(c.name, c.dtype, c.definition) for c in fixed]
    assert between("<!-- columns:start -->", "<!-- columns:end -->") == table(rows)


def test_every_flag_has_the_two_columns_the_doc_describes():
    described = between("<!-- flags:start -->", "<!-- flags:end -->")
    for flag in all_flags():
        found = cohort_columns([], [flag])[len(cohort_columns([], [])) :]
        assert table(generic(flag, column) for column in found) == described, flag.id


def test_every_flag_has_the_three_columns_the_evidence_section_describes():
    described = between("<!-- evidence:start -->", "<!-- evidence:end -->")
    for flag in all_flags():
        found = evidence_columns([flag])[len(IDENTITY) :]
        assert table(generic(flag, column) for column in found) == described, flag.id


def test_the_doc_says_what_a_sort_takes_and_that_there_is_no_rank():
    text = " ".join(DOC.read_text(encoding="utf-8").split())
    assert "exactly one flag id" in text
    assert "exactly one column" in text
    assert "There is no rank and no column that combines two flags" in text
    assert NOT_A_VERDICT in text


def test_the_doc_carries_the_outlier_sentence_and_the_numbers_the_code_uses():
    text = " ".join(DOC.read_text(encoding="utf-8").split())
    assert OUTLIER_SENTENCE in text
    assert "1.4826" in text
    assert NORMAL_SCALE == 1.4826
    assert f"beyond {DEFAULT_LIMIT}" in text
    assert f"Fewer than {MIN_SUBJECTS} subjects" in text


def test_the_doc_names_the_percentile_columns_and_its_example_is_a_real_one():
    text = DOC.read_text(encoding="utf-8")
    assert "`<feature>_p50` and\n`<feature>_p90`" in text
    registered = {f.name for f in all_features()}
    assert "gap_p50_s" in registered, "the doc's example names a feature that is gone"
    assert "`gap_p50_s_p90`" in text
    columns = [c.name for c in cohort_columns(all_features(), [])]
    assert "gap_p50_s_p90" in columns

"""The Markdown of an evaluation, and the evaluation on the cohort fixture (backlog T086)."""

from heartline.detect.evaluate import evaluate, to_markdown
from synthetic_tables import table


def test_the_markdown_opens_with_the_size_the_groups_and_the_sentence_about_labels():
    found = evaluate(table(True), "logistic", folds=5, repeats=2)
    text = to_markdown(found)
    lines = text.splitlines()
    assert lines[0] == "# Evaluation of the logistic baseline"
    assert lines[2] == "A score is only as good as the labels it was fitted against."
    opening = lines[4]
    assert "120 sessions in 20 groups (one group is one subject)" in opening
    assert "autonomous: 10 groups and 60 sessions, human: 10 groups and 60 sessions" in opening
    assert "never on the test sessions" in opening
    # Nothing about the model's numbers comes before it.
    assert text.index("ROC AUC") > text.index("never on the test sessions")
    for heading in ("## Pooled test sessions", "## Folds", "## Reliability", "## Coefficients"):
        assert heading in text
    assert "## Permutation importance on the held-out sessions" in text


def test_a_tree_has_no_coefficients_and_no_repeats_no_importance():
    text = to_markdown(evaluate(table(True), "tree", folds=5, repeats=0))
    assert "## Coefficients" not in text
    assert "## Permutation importance" not in text


def test_the_tables_have_a_row_per_fold_and_per_bin():
    text = to_markdown(evaluate(table(True), "logistic", folds=5, repeats=0))
    folds = text.split("## Folds")[1].split("## Reliability")[0]
    assert sum(line.startswith("| ") for line in folds.splitlines()) == 1 + 5  # header and folds
    bins = text.split("## Reliability")[1].split("## Coefficients")[0]
    assert sum(line.startswith("| ") for line in bins.splitlines()) == 1 + 10


def test_the_cohort_fixture_runs_end_to_end(cohort_data):
    for kind in ("logistic", "tree"):
        found = evaluate(cohort_data, kind, group="subject", folds=4, repeats=1)
        assert found.sessions == cohort_data.sessions
        assert sum(b.sessions for b in found.reliability) == cohort_data.sessions
        assert 0 <= found.pooled.brier <= 1
        assert all(0 <= f.threshold <= 1 for f in found.fold_results)
        assert found.groups_per_label == {"autonomous": 4, "human": 4, "human-prompted": 4}
        assert "heartline.evaluation/1" in found.model_dump_json(by_alias=True)

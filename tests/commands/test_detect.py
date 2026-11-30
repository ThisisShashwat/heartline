"""`heartline detect`: evaluate, fit, score and explain (T088).

The numbers are the library's, held to scikit-learn and to hand-worked cases by `tests/detect` and
`tests/scoring`; what is tested here is that each command connects to them, that every output says
the baseline is a placeholder and that a score is not a verdict, and that `score` and `explain` run
where scikit-learn is not installed. The cohort is the twelve subjects of three profiles (four of
each), so four folds is the most it can be split into.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.commands import detect as command
from heartline.detect import dataset
from heartline.detect.dataset import from_database
from heartline.durations.base import EngineParams
from heartline.features.export import export_features
from heartline.features.labels import RunWindow
from heartline.flags.registry import NOT_A_VERDICT
from heartline.scoring.model import STATUS, load, score
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch

runner = CliRunner(env={"COLUMNS": "200"})
START, RUN = 1_700_000_000.0, 600.0


def invoke(*args, db: Path):
    return runner.invoke(app, [*args, "--db", str(db)])


def fails_with(result, *words):
    """An `error:` line with `words` in it and exit status 1, never a traceback."""
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert result.exit_code == 1, result.output
    assert result.output.startswith("error:"), result.output
    for word in words:
        assert word in result.output


@pytest.fixture(scope="module", autouse=True)
def extract_once():
    """Each `detect evaluate` of a database extracts the features of all of its sessions, twice (the
    data and its time shifted copy), about 10 s each on the twelve subject cohort, and this file
    runs a dozen of them on that one cohort: 150 s of 220. What it tests is how the command uses the
    dataset, so the first extraction of each kind is real and the later ones reuse its result.
    `tests/detect/test_dataset.py` holds the extraction itself."""
    real = dataset.from_database
    kept: dict = {}

    def reuse(con, params, csv=None, threshold_s=DEFAULT_THRESHOLD_S, features=None, shift_s=0.0):
        if features is not None:
            return real(con, params, csv, threshold_s, features, shift_s)
        database = con.execute("PRAGMA database_list").fetchone()[2]
        key = (database, params, csv, threshold_s, shift_s)
        if key not in kept:
            kept[key] = real(con, params, csv, threshold_s, features, shift_s)
        return kept[key]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(dataset, "from_database", reuse)
        yield


@pytest.fixture(scope="module")
def cohort_data(cohort):
    """Every session of the cohort as the detector reads it (`tests/detect/conftest.py` has the
    same for that folder)."""
    with connect(cohort.path, read_only=True) as con:
        return from_database(con, EngineParams())


@pytest.fixture(scope="module")
def model_file(cohort, tmp_path_factory):
    path = tmp_path_factory.mktemp("detect-cmd") / "model.json"
    result = invoke("detect", "fit", "--out", str(path), db=cohort.path)
    assert result.exit_code == 0, result.output
    return path


@pytest.fixture
def runs_table(con, tmp_path):
    """Eight runs of ten minutes in one subject, even ones `autonomous` and odd ones `human`."""
    rows = []
    for n in range(8):
        rows += [heartbeat(time=START + n * RUN + 10 * k) for k in range(10)]
    insert_batch(con, create_import(con, "s", "hackatime-export"), "s", rows)
    windows = [
        RunWindow(
            f"r{n}",
            "autonomous" if n % 2 == 0 else "human",
            "v1",
            START + n * RUN,
            START + (n + 1) * RUN,
        )
        for n in range(8)
    ]
    path = tmp_path / "runs.parquet"
    export_features(con, "s", path, EngineParams(), windows=windows)
    return path


# --- fit -------------------------------------------------------------------------------------


def test_fit_writes_a_model_that_says_what_it_was_fitted_on(cohort, cohort_data, model_file):
    model = load(model_file)
    assert model.kind == "logistic"
    assert (model.positive, model.negative) == ("autonomous", "human, human-prompted")
    assert model.trained.sessions == cohort_data.sessions
    assert (model.trained.groups, model.trained.group_by) == (12, "subject")
    assert model.status == STATUS


def test_fit_prints_one_line_and_the_status(cohort, tmp_path):
    out = tmp_path / "tree.json"
    result = invoke("detect", "fit", "--model", "tree", "--out", str(out), db=cohort.path)
    assert result.exit_code == 0, result.output
    assert (
        f"wrote {out}: a tree model telling autonomous from human, human-prompted" in result.output
    )
    assert "12 groups (one group is one subject)" in result.output
    assert STATUS in result.output
    assert load(out).kind == "tree"


def test_fit_refuses_to_replace_a_file_unless_told_to(cohort, model_file, tmp_path):
    copy = tmp_path / "again.json"
    copy.write_text("keep me", encoding="utf-8")
    fails_with(invoke("detect", "fit", "--out", str(copy), db=cohort.path), "exists", "--overwrite")
    assert copy.read_text(encoding="utf-8") == "keep me"
    assert invoke("detect", "fit", "--out", str(copy), "--overwrite", db=cohort.path).exit_code == 0
    assert load(copy).kind == "logistic"


def test_fit_on_a_runs_table_groups_by_run(runs_table, tmp_path):
    out = tmp_path / "runs-model.json"
    result = runner.invoke(app, ["detect", "fit", str(runs_table), "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert (load(out).trained.groups, load(out).trained.group_by) == (8, "run_id")


# --- evaluate --------------------------------------------------------------------------------


def evaluated(cohort, *options):
    result = invoke("detect", "evaluate", "--folds", "4", "--json", *options, db=cohort.path)
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def test_evaluate_prints_the_evaluation_as_json_with_every_check_passing(cohort):
    found = evaluated(cohort, "--no-importance")
    assert found["schema"] == "heartline.evaluation/1"
    assert found["status"] == STATUS
    assert (found["kind"], found["group_by"], found["folds"]) == ("logistic", "subject", 4)
    assert sum(found["sessions_per_label"].values()) == found["sessions"]
    assert found["groups_per_label"] == {"autonomous": 4, "human": 4, "human-prompted": 4}
    assert [c["name"] for c in found["checks"]] == [
        "label_shuffle",
        "group_overlap",
        "construction_features",
        "time_of_day",
        "source_features",
        "identity_columns",
        "time_shift",
    ]
    assert {c["status"] for c in found["checks"]} == {"pass"}  # the shift too: a database was given
    assert found["importance"] == []


def test_the_options_reach_the_evaluation(cohort):
    found = evaluated(
        cohort, "--model", "tree", "--seed", "3", "--shuffles", "0", "--features", "all"
    )
    assert (found["kind"], found["seed"]) == ("tree", 3)
    assert len(found["features"]) > len(evaluated(cohort, "--no-importance")["features"])
    assert {c["name"]: c["status"] for c in found["checks"]}["label_shuffle"] == "skipped"
    assert found["importance"]  # not skipped without --no-importance


def test_no_checks_leaves_the_two_that_stop_an_evaluation(cohort):
    found = evaluated(cohort, "--no-checks", "--no-importance")
    assert [c["name"] for c in found["checks"]] == ["group_overlap", "identity_columns"]


def test_the_markdown_evaluation_opens_with_the_caveat_and_prints_the_checks(cohort):
    result = invoke("detect", "evaluate", "--folds", "4", "--no-importance", db=cohort.path)
    assert result.exit_code == 0, result.output
    text = result.output
    assert text.startswith("# Evaluation of the logistic baseline")
    assert "A score is only as good as the labels it was fitted against." in text
    assert STATUS in text
    assert "## Checks" in text
    assert "label shuffle" in text
    assert "real ROC AUC" in text


def test_out_writes_the_report_and_refuses_a_file_that_is_there(cohort, tmp_path):
    out = tmp_path / "evaluation.md"
    args = ("detect", "evaluate", "--folds", "4", "--no-importance", "--out", str(out))
    result = invoke(*args, db=cohort.path)
    assert result.exit_code == 0, result.output
    assert result.output.startswith(f"wrote the evaluation to {out}")
    assert "## Checks" in out.read_text(encoding="utf-8")
    fails_with(invoke(*args, db=cohort.path), "exists", "--overwrite")
    assert invoke(*args, "--overwrite", db=cohort.path).exit_code == 0
    as_json = tmp_path / "evaluation.json"
    result = invoke(*args[:-1], str(as_json), "--json", db=cohort.path)
    assert json.loads(as_json.read_text(encoding="utf-8"))["schema"] == "heartline.evaluation/1"


def test_a_runs_table_is_grouped_by_run_and_has_no_shift_to_check(runs_table):
    result = runner.invoke(
        app, ["detect", "evaluate", str(runs_table), "--folds", "2", "--json", "--no-importance"]
    )
    assert result.exit_code == 0, result.output
    found = json.loads(result.output)
    assert found["group_by"] == "run_id"
    assert found["groups_per_label"] == {"autonomous": 4, "human": 4}
    statuses = {c["name"]: c["status"] for c in found["checks"]}
    assert statuses["time_shift"] == "skipped"
    assert statuses["group_overlap"] == "pass"


def test_what_a_user_gets_wrong_is_an_error_line(cohort, tmp_path):
    fails_with(invoke("detect", "evaluate", "--model", "forest", db=cohort.path), "logistic, tree")
    fails_with(invoke("detect", "evaluate", db=cohort.path), "5 folds need 5 groups")
    fails_with(invoke("detect", "evaluate", "--positive", "robot", "--folds", "4", db=cohort.path))
    fails_with(invoke("detect", "evaluate", "--features", "some", "--folds", "4", db=cohort.path))
    fails_with(runner.invoke(app, ["detect", "evaluate", str(tmp_path / "no.parquet")]), "no file")
    fails_with(
        invoke(
            "detect",
            "evaluate",
            "--folds",
            "4",
            "--out",
            str(tmp_path / "no" / "x"),
            db=cohort.path,
        ),
        "no directory",
    )


# --- score -----------------------------------------------------------------------------------


def test_score_json_is_the_models_probability_of_each_session(cohort, cohort_data, model_file):
    result = invoke(
        "detect", "score", str(model_file), "--subject", "autonomous-3", "--json", db=cohort.path
    )
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    model = load(model_file)
    rows = [i for i, s in enumerate(cohort_data.groups["subject"]) if s == "autonomous-3"]
    expected = [
        score(
            model,
            {
                n: None if np.isnan(v) else v
                for n, v in zip(cohort_data.names, cohort_data.values[i], strict=True)
            },
        )
        for i in rows
    ]
    assert [s["probability"] for s in report["sessions"]] == pytest.approx(expected, abs=1e-9)
    assert report["schema"] == "heartline.scores/1"
    assert (report["subject"], report["positive"], report["threshold_s"]) == (
        "autonomous-3",
        "autonomous",
        900.0,
    )
    assert report["status"] == STATUS
    assert report["note"] == NOT_A_VERDICT
    assert all(len(s["contributors"]) == 3 for s in report["sessions"])


def test_score_top_and_the_session_threshold_arrive(cohort, model_file):
    options = ("detect", "score", str(model_file), "--subject", "human-1", "--json")
    few = json.loads(invoke(*options, "--top", "1", db=cohort.path).output)
    assert all(len(s["contributors"]) == 1 for s in few["sessions"])
    split = json.loads(invoke(*options, "--threshold", "30", db=cohort.path).output)
    assert split["threshold_s"] == 30.0
    assert len(split["sessions"]) > len(few["sessions"])  # a shorter threshold, more sessions


def test_score_text_says_the_baseline_is_a_placeholder_and_not_a_verdict(cohort, model_file):
    result = invoke(
        "detect", "score", str(model_file), "--subject", "human-1", "--limit", "2", db=cohort.path
    )
    assert result.exit_code == 0, result.output
    assert result.output.count(STATUS) == 2  # above and below the table
    assert NOT_A_VERDICT in result.output
    assert "P(autonomous)" in result.output
    assert "log-odds" in result.output
    assert "more, see --limit" in result.output


def test_score_errors(cohort, model_file, tmp_path):
    fails_with(
        invoke("detect", "score", str(tmp_path / "no.json"), db=cohort.path), "cannot be read"
    )
    foreign = tmp_path / "foreign.json"
    foreign.write_text('{"schema": "other"}', encoding="utf-8")
    fails_with(invoke("detect", "score", str(foreign), db=cohort.path), "is not a heartline model")
    fails_with(invoke("detect", "score", str(model_file), db=cohort.path), "subject")  # many
    fails_with(
        invoke(
            "detect",
            "score",
            str(model_file),
            "--subject",
            "human-1",
            "--threshold",
            "0",
            db=cohort.path,
        ),
        "threshold",
    )


# --- explain ---------------------------------------------------------------------------------


def test_explain_writes_the_model_in_words(model_file):
    result = runner.invoke(app, ["detect", "explain", str(model_file)])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0].startswith(
        "Logistic regression telling `autonomous` from `human, human-prompted`"
    )
    assert "intercept" in result.output
    assert lines[-1] == STATUS


# --- without scikit-learn --------------------------------------------------------------------


@pytest.fixture
def no_scikit_learn(monkeypatch):
    """The environment of a wheel installed without the extra: `import sklearn` fails, and so does
    `import heartline.detect`, as the first line of that package says."""
    for name in [
        n for n in sys.modules if n == "heartline.detect" or n.startswith("heartline.detect.")
    ]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "sklearn", None)


def test_evaluate_and_fit_say_how_to_install_the_extra(cohort, tmp_path, no_scikit_learn):
    for words in (["evaluate", "--folds", "4"], ["fit", "--out", str(tmp_path / "m.json")]):
        result = invoke("detect", *words, db=cohort.path)
        fails_with(result, "heartline[detect]", "uv sync --extra detect")
    assert not (tmp_path / "m.json").exists()


def test_score_and_explain_need_no_scikit_learn(cohort, model_file, no_scikit_learn):
    scored = invoke(
        "detect", "score", str(model_file), "--subject", "human-1", "--json", db=cohort.path
    )
    assert scored.exit_code == 0, scored.output
    assert json.loads(scored.output)["sessions"]
    assert runner.invoke(app, ["detect", "explain", str(model_file)]).exit_code == 0
    with pytest.raises(ImportError, match=r"heartline\.detect needs scikit-learn"):
        import heartline.detect  # noqa: F401


def test_the_constants_the_command_copies_are_the_checks(cohort):
    from heartline.detect import checks

    assert command.SHUFFLES == checks.SHUFFLES
    assert command.SHIFT_S == checks.SHIFT_DAYS * 86_400

"""`heartline.toml`: what is read from it and what is refused (backlog T044)."""

import pytest

from heartline.flags.thresholds import Thresholds, load_thresholds, parse_thresholds


def write(tmp_path, text):
    path = tmp_path / "heartline.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_flag_tables_and_the_session_threshold_are_read(tmp_path):
    path = write(
        tmp_path,
        """
[sessions]
threshold_s = 600

[flags.future_time]
tolerance_s = 60

[flags.metronomic_cadence]
min_gaps = 40
max_cv = 0.05
""",
    )
    assert load_thresholds(path) == Thresholds(
        {
            "future_time": {"tolerance_s": 60.0},
            "metronomic_cadence": {"min_gaps": 40.0, "max_cv": 0.05},
        },
        600.0,
    )


def test_the_session_threshold_asked_for_beats_the_files_which_beats_the_default():
    assert Thresholds().threshold(None) == 900.0
    assert Thresholds(session_threshold_s=450.0).threshold(None) == 450.0
    assert Thresholds(session_threshold_s=450.0).threshold(60.0) == 60.0
    assert Thresholds().threshold(60.0) == 60.0


def test_an_empty_file_sets_nothing(tmp_path):
    assert load_thresholds(write(tmp_path, "")) == Thresholds({}, None)


def test_a_flag_table_with_no_keys_is_kept_and_sets_nothing():
    assert parse_thresholds({"flags": {"future_time": {}}}) == Thresholds({"future_time": {}}, None)


def test_a_missing_file_and_text_that_is_not_toml_name_the_file(tmp_path):
    with pytest.raises(ValueError, match=r"cannot read .*nothing\.toml"):
        load_thresholds(tmp_path / "nothing.toml")
    path = write(tmp_path, "[flags\nx = ")
    with pytest.raises(ValueError, match=r"heartline\.toml is not valid TOML"):
        load_thresholds(path)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[thresholds]\nx = 1", "unknown section thresholds"),
        ("[sessions]\ntimeout = 1", "unknown key timeout in .sessions."),
        ("[sessions]\nthreshold_s = 'long'", r"sessions.threshold_s must be a number, got"),
        (
            "[flags.future_time]\ntolerance_s = true",
            "flags.future_time.tolerance_s must be a number",
        ),
        ("[flags.future_time]\ntolerance_s = '5 min'", "must be a number, got '5 min'"),
        ("flags = 3", "flags must be a table of its own"),
        ("[flags]\nfuture_time = 3", "future_time must be a table of its own"),
    ],
)
def test_a_file_this_version_does_not_understand_is_refused_naming_it(tmp_path, text, message):
    with pytest.raises(ValueError, match=message) as refused:
        load_thresholds(write(tmp_path, text))
    assert "heartline.toml" in str(refused.value)


def test_integers_become_floats(tmp_path):
    loaded = load_thresholds(write(tmp_path, "[flags.future_time]\ntolerance_s = 60"))
    assert loaded.flags["future_time"]["tolerance_s"] == 60.0
    assert isinstance(loaded.flags["future_time"]["tolerance_s"], float)

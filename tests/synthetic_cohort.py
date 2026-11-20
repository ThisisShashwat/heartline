"""A small database of synthetic subjects, made by the real commands, for the tests of the cohort
commands and the examples of docs/cohort.md (T080a).

`tests/conftest.py` has the twelve subject `cohort` fixture, which takes about a minute to build and
a minute to read as a table. These are three subjects of one day, which a command reads in seconds.
"""

from pathlib import Path

from typer.testing import CliRunner

from heartline.cli import app

SUBJECTS = ("autonomous-1", "human-1", "prompted-1")
# What the generator writes in the header of each profile's file.
LABELS = {"autonomous-1": "autonomous", "human-1": "human", "prompted-1": "human-prompted"}


def import_synthetic(db: Path, subjects: tuple[str, ...] = SUBJECTS) -> Path:
    """One day of the profile in each subject's name (`human-1` is profile `human`, seed 1), made
    by `heartline synth` and stored in `db` by the real `heartline import`. Returns `db`."""
    runner = CliRunner()
    for subject in subjects:
        profile, seed = subject.rsplit("-", 1)
        file = db.parent / f"{subject}.json"
        made = ["synth", "--profile", profile, "--days", "1", "--seed", seed, "--out", str(file)]
        stored = ["import", str(file), "--subject", subject, "--db", str(db)]
        for command in (made, stored):
            result = runner.invoke(app, command)
            assert result.exit_code == 0, result.output
    return db

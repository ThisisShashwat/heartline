"""What `uv build` makes: the metadata a package index shows, what is in the files and what runs.

The sdist and the wheel come from the `dist` fixture in `tests/conftest.py`. The smoke test installs
the wheel into a throwaway environment, so it finds out when a file the program reads at run time
(the migrations, the SQL, the dashboard) is not in the wheel: the source tree always has them.
"""

import json
import re
import shutil
import subprocess
import tarfile
import tomllib
import zipfile
from email.parser import Parser
from pathlib import Path

import pytest
from trove_classifiers import classifiers as known_classifiers

ROOT = Path(__file__).parents[1]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
LICENSE_FILES = [p for p in ROOT.glob("LICEN[CS]E*") if p.is_file()]


@pytest.fixture(scope="module")
def metadata(wheel):
    with zipfile.ZipFile(wheel) as archive:
        [name] = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
        return Parser().parsestr(archive.read(name).decode())


def required(metadata, extra: str | None = None) -> list[str]:
    """The `Requires-Dist` lines of the package itself, or of its extra `extra`."""
    marker = f"extra == '{extra}'" if extra else None
    lines = metadata.get_all("Requires-Dist")
    return [d for d in lines if (marker in d if marker else "extra ==" not in d)]


def named(requirements: list[str]) -> set[str]:
    return {re.split(r"[ <>=;(~!]", d, maxsplit=1)[0] for d in requirements}


@pytest.fixture(scope="module")
def wheel_names(wheel):
    with zipfile.ZipFile(wheel) as archive:
        return archive.namelist()


@pytest.fixture(scope="module")
def sdist_names(dist):
    [built] = dist.glob("heartline-*.tar.gz")
    with tarfile.open(built) as archive:
        return archive.getnames()


class TestTheMetadata:
    def test_name_version_and_python_come_from_pyproject(self, metadata):
        assert metadata["Name"] == "heartline"
        assert metadata["Version"] == PYPROJECT["version"]
        assert metadata["Requires-Python"] == PYPROJECT["requires-python"]

    def test_the_summary_is_the_description_on_one_line(self, metadata):
        assert metadata["Summary"] == PYPROJECT["description"]
        assert "\n" not in metadata["Summary"]
        assert len(metadata["Summary"]) > 40

    def test_the_long_description_is_the_readme(self, metadata):
        # A checkout with CRLF line ends (Windows with autocrlf) puts them in the wheel as well.
        payload = metadata.get_payload().replace("\r\n", "\n").strip()
        assert payload == (ROOT / "README.md").read_text("utf-8").replace("\r\n", "\n").strip()
        assert metadata["Description-Content-Type"] == "text/markdown"

    def test_every_classifier_is_one_a_package_index_accepts(self):
        unknown = [c for c in PYPROJECT["classifiers"] if c not in known_classifiers]
        assert unknown == []

    def test_the_classifiers_reach_the_wheel(self, metadata):
        assert metadata.get_all("Classifier") == PYPROJECT["classifiers"]

    def test_the_classifiers_claim_only_what_is_tested(self):
        # An interpreter is claimed when a CI job runs the suite on it (tests/test_ci.py holds the
        # jobs and the classifiers to each other). 3.13 has no job, so it is not claimed: say each
        # new one here when CI runs it.
        found = (re.search(r":: (3\.\d+)$", c) for c in PYPROJECT["classifiers"])
        assert {match[1] for match in found if match} == {"3.12", "3.14"}

    def test_there_are_keywords(self, metadata):
        assert "hackatime" in metadata["Keywords"].split(",")

    def test_the_dependencies_are_the_ones_pyproject_lists(self, metadata):
        listed = {re.split(r"[ <>=;]", d, maxsplit=1)[0] for d in PYPROJECT["dependencies"]}
        assert named(required(metadata)) == listed

    def test_the_detector_is_an_extra_and_scikit_learn_is_not_a_dependency(self, metadata):
        """The tool that counts hours does not need numpy and scipy (docs/phase2.md section 5)."""
        assert metadata.get_all("Provides-Extra") == ["detect"]
        assert "scikit-learn" not in named(required(metadata))
        assert named(required(metadata, extra="detect")) == {"scikit-learn"}
        assert set(PYPROJECT["optional-dependencies"]) == {"detect"}

    def test_no_test_only_package_is_a_dependency(self, metadata):
        built = " ".join(metadata.get_all("Requires-Dist"))
        for dev_only in ("pytest", "hypothesis", "syrupy", "ruff", "httpx2", "import-linter"):
            assert dev_only not in built

    def test_the_license_is_declared_only_with_a_license_file(self, metadata, wheel_names):
        """The license is the author's decision (docs/releasing.md). Whichever way it goes, the
        metadata, the classifier and the file have to agree."""
        declared = metadata["License-Expression"] or metadata["License"]
        classified = [c for c in PYPROJECT["classifiers"] if c.startswith("License ::")]
        packed = [n for n in wheel_names if "/licenses/" in n]
        if LICENSE_FILES:
            assert declared, "there is a LICENSE file and the metadata does not name the license"
            assert packed, "the LICENSE file is not in the wheel"
        else:
            assert not declared
            assert not classified
            assert not packed


class TestTheEntryPoint:
    def test_the_command_is_heartline(self, wheel):
        with zipfile.ZipFile(wheel) as archive:
            [name] = [n for n in archive.namelist() if n.endswith("entry_points.txt")]
            text = archive.read(name).decode()
        assert "[console_scripts]" in text
        assert "heartline = heartline.cli:app" in text


class TestTheFiles:
    def test_the_wheel_has_the_files_the_program_reads_at_run_time(self, wheel_names):
        assert "heartline/store/migrations/0001_init.sql" in wheel_names
        assert any(n.startswith("heartline/durations/reference/") for n in wheel_names)
        assert any(n.endswith("sessionize.sql") for n in wheel_names)
        assert "heartline/web/static/index.html" in wheel_names
        assert {"heartline/schemas/days.json", "heartline/schemas/evaluation.json"} <= set(
            wheel_names
        )

    def test_the_wheel_holds_no_tests_and_no_other_top_level_package(self, wheel_names):
        tops = {n.split("/")[0] for n in wheel_names}
        assert tops == {"heartline", f"heartline-{PYPROJECT['version']}.dist-info"}

    @pytest.mark.parametrize("pattern", [r"\.duckdb", r"\.salt$", r"(^|/)\.env", r"\.wal$"])
    def test_no_data_or_secret_is_packed(self, pattern, wheel_names, sdist_names):
        assert [n for n in wheel_names + sdist_names if re.search(pattern, n)] == []

    def test_the_sdist_has_the_build_inputs(self, sdist_names):
        root = f"heartline-{PYPROJECT['version']}"
        for needed in ("pyproject.toml", "README.md", "src/heartline/__init__.py"):
            assert f"{root}/{needed}" in sdist_names


def isolated(wheel, *command, cwd, program="heartline"):
    """Run `heartline ...` (or another `program`) from the wheel alone, in an environment made for
    this one call."""
    uv = shutil.which("uv")
    result = subprocess.run(
        [uv, "run", "--isolated", "--no-project", "--with", str(wheel), program, *command],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode and re.search(r"Failed to fetch|error sending request", result.stderr):
        pytest.skip(f"the package index cannot be reached: {result.stderr.strip().splitlines()[0]}")
    return result


class TestTheInstalledWheel:
    """`uv run --isolated` makes a new environment, installs the wheel and its dependencies from
    the package index, and runs the command: the program as a user gets it."""

    def test_version(self, wheel, tmp_path):
        result = isolated(wheel, "--version", cwd=tmp_path)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == f"heartline {PYPROJECT['version']}"

    def test_the_detector_says_to_install_its_extra_and_nothing_else_needs_it(
        self, wheel, tmp_path
    ):
        """No scikit-learn here: `import heartline.detect` stops with the way to install it, and
        the command line and the app, which the other tests of this class run, still import."""
        result = isolated(wheel, "-c", "import heartline.detect", cwd=tmp_path, program="python")
        assert result.returncode == 1
        assert "ImportError: heartline.detect needs scikit-learn" in result.stderr
        assert "pip install 'heartline[detect]'" in result.stderr
        both = "import sys, heartline.cli, heartline.web.app; assert 'sklearn' not in sys.modules"
        assert isolated(wheel, "-c", both, cwd=tmp_path, program="python").returncode == 0

    def test_a_model_file_is_scored_and_explained_without_scikit_learn(
        self, wheel, tmp_path, cohort
    ):
        """The model is fitted here, where scikit-learn is, and read by the wheel, where it is
        not: `detect explain` and `detect score` are the commands of someone who was sent a file."""
        from typer.testing import CliRunner

        from heartline.cli import app

        model = tmp_path / "model.json"
        fitted = CliRunner().invoke(
            app, ["detect", "fit", "--out", str(model), "--db", str(cohort.path)]
        )
        assert fitted.exit_code == 0, fitted.output
        for command in (
            ["synth", "--out", "demo.json", "--days", "2"],
            ["--db", "demo.duckdb", "import", "demo.json", "--subject", "demo"],
        ):
            assert isolated(wheel, *command, cwd=tmp_path).returncode == 0
        explained = isolated(wheel, "detect", "explain", str(model), cwd=tmp_path)
        assert explained.returncode == 0, explained.stderr
        assert explained.stdout.startswith("Logistic regression telling `autonomous`")
        scored = isolated(
            wheel, "--db", "demo.duckdb", "detect", "score", str(model), "--json", cwd=tmp_path
        )
        assert scored.returncode == 0, scored.stderr
        assert json.loads(scored.stdout)["sessions"]
        blocked = isolated(wheel, "detect", "fit", "--out", "x.json", cwd=tmp_path)
        assert blocked.returncode == 1
        assert "pip install 'heartline[detect]'" in blocked.stderr

    def test_the_schemas_are_printed_from_the_wheel_alone(self, wheel, tmp_path):
        listed = isolated(wheel, "schema", "--list", cwd=tmp_path)
        assert listed.returncode == 0, listed.stderr
        assert "heartline.days/1" in listed.stdout
        printed = isolated(wheel, "schema", "heartline.evaluation/1", cwd=tmp_path)
        assert printed.returncode == 0, printed.stderr
        assert json.loads(printed.stdout)["title"] == "heartline.evaluation/1"

    def test_a_synthetic_file_imports_and_has_credit(self, wheel, tmp_path):
        """The generator, the importer, the migrations and the SQL of the Hackatime engine, all of
        them as the wheel holds them."""
        made = isolated(wheel, "synth", "--out", "demo.json", "--days", "2", cwd=tmp_path)
        assert made.returncode == 0, made.stderr
        credited = int(re.search(r"\((\d+) s credited", made.stdout).group(1))
        loaded = isolated(
            wheel, "--db", "demo.duckdb", "import", "demo.json", "--subject", "demo", cwd=tmp_path
        )
        assert loaded.returncode == 0, loaded.stderr
        report = isolated(wheel, "--db", "demo.duckdb", "durations", "--json", cwd=tmp_path)
        assert report.returncode == 0, report.stderr
        assert json.loads(report.stdout)["total"]["server_s"] == credited > 0

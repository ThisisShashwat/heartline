"""The release checklist (docs/releasing.md) is complete and agrees with the code.

Nothing here publishes anything. The checklist is what a person runs before a release, so these
tests hold it to what CI runs, to the coverage gate in pyproject.toml, to the version and to the
open decisions it must not hide.
"""

import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[1]
RELEASING = (ROOT / "docs" / "releasing.md").read_text(encoding="utf-8")
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
WORKFLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))


def checklist() -> list[str]:
    """The commands of the first code block after the heading "The local checklist"."""
    section = RELEASING.split("## The local checklist", 1)[1]
    block = re.search(r"```bash\n(.*?)```", section, re.DOTALL)[1]
    return [re.sub(r"\s+#.*$", "", line).strip() for line in block.splitlines() if line.strip()]


def ci_commands(*jobs: str) -> list[str]:
    return [
        step["run"].strip()
        for job in jobs
        for step in WORKFLOW["jobs"][job]["steps"]
        if "run" in step
    ]


class TestTheChecklist:
    @pytest.mark.parametrize(
        "command",
        [
            *ci_commands("lint"),
            *ci_commands("frontend"),
            "uv build",
        ],
    )
    def test_every_gate_ci_runs_is_in_it(self, command):
        assert command in checklist()

    def test_it_runs_the_suite_with_the_coverage_gate_and_the_ci_profile(self):
        assert "uv run pytest --cov --hypothesis-profile=ci" in checklist()
        assert "uv run pytest --cov" in ci_commands("test")

    def test_the_profile_it_names_is_the_one_ci_sets_and_conftest_registers(self):
        (named,) = re.findall(r"--hypothesis-profile=(\w+)", " ".join(checklist()))
        assert WORKFLOW["env"]["HYPOTHESIS_PROFILE"] == named
        conftest = (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
        assert f'register_profile("{named}"' in conftest

    def test_it_builds_the_dashboard_before_the_package(self):
        commands = checklist()
        assert commands.index("npm --prefix web run build") < commands.index("uv build")

    def test_it_builds_the_docs_the_way_the_readme_says(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        built = "uv run sphinx-build -W --keep-going -b html docs site"
        assert built in checklist()
        assert built in readme

    def test_it_installs_the_wheel_of_the_version_in_pyproject(self):
        version = PYPROJECT["project"]["version"]
        assert f"dist/heartline-{version}-py3-none-any.whl" in " ".join(checklist())


class TestTheCommandsTable:
    """docs/releasing.md "The commands" describes the options that pyproject.toml sets."""

    ADDOPTS = PYPROJECT["tool"]["pytest"]["ini_options"]["addopts"]

    def test_the_suite_runs_in_parallel_by_module(self):
        assert "-n logical --maxprocesses 4" in self.ADDOPTS
        assert "--dist loadscope" in self.ADDOPTS
        assert "`-n logical --maxprocesses 4 --dist loadscope`" in RELEASING

    def test_each_command_in_the_table_is_written_out(self):
        for command in [
            "`uv run pytest`",
            "`uv run pytest -n0 path::test -x`",
            "`uv run pytest --cov --hypothesis-profile=ci`",
            "`uv run pytest -m slow -n0`",
        ]:
            assert command in RELEASING

    def test_the_slow_tests_stay_out_of_the_default_run(self):
        assert "-m 'not slow'" in self.ADDOPTS


class TestThePostgresOracle:
    def test_the_checklist_says_how_to_run_it_with_nothing_installed(self):
        assert "scripts/oracle_local.py" in RELEASING
        assert (ROOT / "scripts" / "oracle_local.py").is_file()


class TestTheDecisionsItLeavesOpen:
    @pytest.mark.parametrize(
        "phrase",
        [
            "The license.",
            "Where the repository lives.",
            "The README's links.",
            "The name.",
            "Whether to release before real data: settled.",
            "Which documentation goes on the public site: settled.",
        ],
    )
    def test_each_decision_is_listed(self, phrase):
        assert f"**{phrase}**" in RELEASING

    def test_the_license_is_the_one_blocking_step(self):
        assert "## The one blocking step: the license" in RELEASING
        assert "**do not publish before choosing**" in RELEASING
        assert RELEASING.count("blocking step") == 1

    def test_no_agent_publishes(self):
        assert "No agent publishes anything" in RELEASING

    def test_the_license_is_not_chosen_in_pyproject(self):
        # Choosing one is the author's decision: this fails when they do, and then they delete this
        # test with the blocking step of docs/releasing.md (test_packaging.py keeps the rest).
        assert "license" not in PYPROJECT["project"]


class TestTheCoverageGate:
    def test_pyproject_has_one(self):
        gate = PYPROJECT["tool"]["coverage"]["report"]["fail_under"]
        assert 90 <= gate <= 100

    def test_the_checklist_says_the_same_figure(self):
        gate = PYPROJECT["tool"]["coverage"]["report"]["fail_under"]
        assert f"{gate} percent" in RELEASING

    def test_the_report_is_of_the_package(self):
        assert PYPROJECT["tool"]["coverage"]["run"]["source"] == ["heartline"]


class TestTheChangelog:
    CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

    def test_the_current_version_has_a_section(self):
        version = PYPROJECT["project"]["version"]
        assert re.search(rf"^## \[{re.escape(version)}\]", self.CHANGELOG, re.MULTILINE)

    def test_there_is_a_section_for_what_comes_next(self):
        assert "## [Unreleased]" in self.CHANGELOG

    def test_the_unreleased_section_is_first(self):
        headings = re.findall(r"^## \[(.+?)\]", self.CHANGELOG, re.MULTILINE)
        assert headings[0] == "Unreleased"

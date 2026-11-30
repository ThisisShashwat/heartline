"""The CI workflow, read and not run.

`.github/workflows/ci.yml` cannot execute here (the repository has no remote), so these tests check
what can be checked without GitHub: that it parses, that it follows GitHub's own workflow schema
(the one `check-jsonschema` ships), and that every command, script, group and file it names exists.
Whether the jobs pass is found out on the first push (docs/releasing.md).
"""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
SCRIPTS = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))["scripts"]


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def steps(workflow, job=None):
    jobs = [workflow["jobs"][job]] if job else workflow["jobs"].values()
    return [step for spec in jobs for step in spec["steps"]]


def commands(workflow, job=None):
    return [step["run"] for step in steps(workflow, job) if "run" in step]


def test_it_follows_the_github_workflow_schema():
    result = subprocess.run(
        [
            *(sys.executable, "-m", "check_jsonschema"),
            *("--builtin-schema", "vendor.github-workflows"),
            str(WORKFLOW),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_jobs_are_the_ones_the_backlog_asks_for(workflow):
    assert set(workflow["jobs"]) == {"lint", "frontend", "test", "wheel", "oracle"}


def test_the_tests_run_on_linux_macos_and_windows(workflow):
    assert workflow["jobs"]["test"]["strategy"]["matrix"]["os"] == [
        "ubuntu-latest",
        "macos-latest",
        "windows-latest",
    ]
    assert workflow["jobs"]["test"]["strategy"]["fail-fast"] is False


@pytest.mark.parametrize(
    ("job", "command"),
    [
        ("lint", "uv run ruff check ."),
        ("lint", "uv run ruff format --check ."),
        ("lint", "uv run lint-imports"),
        ("test", "uv run pytest"),
        ("test", "uv run pytest --cov"),
        ("frontend", "npm --prefix web test"),
        ("frontend", "npm --prefix web run build"),
        ("wheel", "uv build"),
    ],
)
def test_each_gate_of_the_standing_rules_is_a_step(workflow, job, command):
    assert command in commands(workflow, job)


def test_every_action_is_pinned_to_a_major_version(workflow):
    used = [step["uses"] for step in steps(workflow) if "uses" in step]
    assert used
    assert [u for u in used if not re.fullmatch(r"[\w./-]+@v\d+", u)] == []


def test_every_npm_script_it_runs_exists(workflow):
    called = []
    for command in commands(workflow):
        called += re.findall(r"npm --prefix web (?:run )?([\w:-]+)", command)
    scripts = set(called) - {"ci", "exec"}
    assert scripts
    assert scripts <= set(SCRIPTS)


def test_every_dependency_group_it_syncs_exists(workflow):
    groups = set()
    for command in commands(workflow):
        groups |= set(re.findall(r"--group (\w+)", command))
    assert groups == {"oracle"}
    assert groups <= set(PYPROJECT["dependency-groups"])


def test_the_lock_file_is_used_as_it_is_everywhere(workflow):
    syncs = [c for c in commands(workflow) if c.startswith("uv sync")]
    assert syncs
    assert all("--locked" in c for c in syncs)


def test_the_python_it_uses_is_the_one_the_classifiers_claim(workflow):
    wanted = workflow["env"]["UV_PYTHON"]
    assert f"Programming Language :: Python :: {wanted}" in PYPROJECT["project"]["classifiers"]
    assert PYPROJECT["project"]["requires-python"] == f">={wanted}"


def test_the_frontend_lock_file_it_caches_on_exists(workflow):
    paths = {
        s["with"]["cache-dependency-path"]
        for s in steps(workflow)
        if "cache-dependency-path" in s.get("with", {})
    }
    assert paths == {"web/package-lock.json"}
    assert (ROOT / "web" / "package-lock.json").is_file()


PAGES = ROOT / ".github" / "workflows" / "pages.yml"


@pytest.fixture(scope="module")
def pages():
    return yaml.safe_load(PAGES.read_text(encoding="utf-8"))


class TestThePagesWorkflow:
    """The demo site's workflow (T102): read, never run, like ci.yml."""

    def test_it_follows_the_github_workflow_schema(self):
        result = subprocess.run(
            [
                *(sys.executable, "-m", "check_jsonschema"),
                *("--builtin-schema", "vendor.github-workflows"),
                str(PAGES),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    def test_it_runs_on_a_push_to_main_and_by_hand(self, pages):
        triggers = pages[True]  # YAML reads the key `on` as True
        assert triggers["push"]["branches"] == ["main"]
        assert "workflow_dispatch" in triggers

    def test_it_may_write_pages_and_nothing_else(self, pages):
        assert pages["permissions"] == {"contents": "read", "pages": "write", "id-token": "write"}

    def test_it_builds_then_deploys_with_the_pages_environment(self, pages):
        assert list(pages["jobs"]) == ["build", "deploy"]
        deploy = pages["jobs"]["deploy"]
        assert deploy["needs"] == "build"
        assert deploy["environment"]["name"] == "github-pages"
        assert [s["uses"] for s in deploy["steps"]] == ["actions/deploy-pages@v5"]

    def test_every_action_is_pinned_to_a_major_version(self, pages):
        used = [s["uses"] for s in steps(pages) if "uses" in s]
        assert "actions/upload-pages-artifact@v5" in used
        assert [u for u in used if not re.fullmatch(r"[\w./-]+@v\d+", u)] == []

    def test_it_builds_the_demo_with_the_command_that_exists_and_uploads_what_it_builds(
        self, pages
    ):
        from commands.tree import COMMANDS

        [build] = [c for c in commands(pages, "build") if c.startswith("uv run heartline demo")]
        assert build == "uv run heartline demo build --out build/demo"
        assert "out" in COMMANDS["demo build"]
        [upload] = [
            s for s in steps(pages, "build") if "upload-pages-artifact" in s.get("uses", "")
        ]
        assert upload["with"]["path"] == "build/demo"

    def test_the_lock_files_are_used_as_they_are(self, pages):
        run = commands(pages, "build")
        assert "uv sync --locked" in run
        assert "npm --prefix web ci" in run
        assert (ROOT / "web" / "package-lock.json").is_file()


class TestTheOracleJob:
    def test_it_has_a_postgres_service_that_is_waited_for(self, workflow):
        service = workflow["jobs"]["oracle"]["services"]["postgres"]
        assert service["image"].startswith("postgres:")
        assert "--health-cmd" in service["options"]

    def test_the_dsn_it_sets_is_the_variable_the_tests_read(self, workflow):
        conftest = (ROOT / "tests" / "oracle" / "conftest.py").read_text(encoding="utf-8")
        variable = re.search(r'DSN_VARIABLE = "(\w+)"', conftest)[1]
        env = workflow["jobs"]["oracle"]["env"]
        assert variable in env
        assert env[variable].startswith("postgresql://postgres:postgres@localhost:5432/")

    def test_the_dsn_reaches_the_service_it_starts(self, workflow):
        job = workflow["jobs"]["oracle"]
        assert job["services"]["postgres"]["ports"] == ["5432:5432"]
        assert job["services"]["postgres"]["env"]["POSTGRES_PASSWORD"] == "postgres"

    def test_it_runs_the_oracle_directory_which_exists(self, workflow):
        assert "uv run pytest tests/oracle -v" in commands(workflow, "oracle")
        assert (ROOT / "tests" / "oracle").is_dir()

    def test_only_this_job_has_the_database(self, workflow):
        assert [name for name, job in workflow["jobs"].items() if "services" in job] == ["oracle"]

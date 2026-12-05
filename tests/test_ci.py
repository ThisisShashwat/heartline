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
    assert set(workflow["jobs"]) == {
        *("lint", "text-scan", "frontend", "test", "newest-python", "wheel", "oracle"),
        *("detect", "schemas", "accessibility", "demo"),
    }


def test_the_text_scan_job_runs_the_tests_of_the_whole_tree_scan(workflow):
    (command,) = [c for c in commands(workflow, "text-scan") if "pytest" in c]
    targets = pytest_targets(command)
    assert "tests/demo/test_tree_markers.py" in targets
    assert all((ROOT / target).is_file() for target in targets)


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


def pythons(workflow) -> set[str]:
    """Every interpreter a job runs on: the workflow's, and the one a job sets for itself."""
    own = {
        job["env"]["UV_PYTHON"]
        for job in workflow["jobs"].values()
        if "UV_PYTHON" in job.get("env", {})
    }
    return {workflow["env"]["UV_PYTHON"], *own}


def test_the_pythons_it_uses_are_the_ones_the_classifiers_claim(workflow):
    claimed = {
        classifier.rsplit(" :: ", 1)[1]
        for classifier in PYPROJECT["project"]["classifiers"]
        if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", classifier)
    }
    assert pythons(workflow) == claimed
    oldest = min(claimed, key=lambda version: int(version.split(".")[1]))
    assert PYPROJECT["project"]["requires-python"] == f">={oldest}"


def test_the_newest_python_is_the_one_a_stranger_gets(workflow):
    """`uv tool install` takes the newest interpreter that `requires-python` allows, so the newest
    one claimed has a job of its own that runs the whole suite."""
    newest = max(pythons(workflow), key=lambda version: int(version.split(".")[1]))
    (job,) = [
        spec for spec in workflow["jobs"].values() if spec.get("env", {}).get("UV_PYTHON") == newest
    ]
    assert "uv run pytest" in [step.get("run") for step in job["steps"]]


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
        assert build == "uv run heartline demo build --public --out build/demo"
        assert {"out", "public"} <= set(COMMANDS["demo build"])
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


def pytest_targets(command: str) -> list[str]:
    """The paths (and `path::test` ids) a `uv run pytest ...` line names."""
    words = command.split()
    return [w for w in words[words.index("pytest") + 1 :] if not w.startswith("-") and w != "slow"]


def static_pattern() -> str:
    """The Playwright project `static`'s file pattern, from the config."""
    config = (ROOT / "web" / "playwright.config.ts").read_text(encoding="utf-8")
    return re.search(r"const STATIC = /(.+)/;", config)[1]


class TestTheJobsPhase2Added:
    """The detector's extra, the schemas, the accessibility tests and the static demo (T094). Each
    job names files and tests that have to exist, and the ones that matter are named here."""

    def test_the_detector_job_installs_without_the_dev_group_and_without_the_extra_first(
        self, workflow
    ):
        run = commands(workflow, "detect")
        assert run[0] == "uv sync --locked --no-dev"
        assert any("--extra detect" in c and c.startswith("uv sync") for c in run)
        assert "detect" in PYPROJECT["project"]["optional-dependencies"]

    def test_the_message_it_looks_for_is_the_one_a_missing_extra_gives(self, workflow):
        step = next(s for s in steps(workflow, "detect") if "grep -F" in s.get("run", ""))
        wanted = re.search(r'grep -F "([^"]+)"', step["run"])[1]
        source = (ROOT / "src" / "heartline" / "detect" / "__init__.py").read_text(encoding="utf-8")
        assert wanted in source
        assert "heartline detect fit" in step["run"]

    def test_every_extra_it_runs_with_exists(self, workflow):
        used = set()
        for command in commands(workflow):
            used |= set(re.findall(r"--extra (\w+)", command))
        assert used == {"detect"}

    def test_the_schema_job_runs_test_files_that_exist(self, workflow):
        (command,) = [c for c in commands(workflow, "schemas") if "pytest" in c]
        targets = pytest_targets(command)
        assert "tests/test_schema_files.py" in targets
        assert all((ROOT / target).is_file() for target in targets)

    def test_the_accessibility_job_runs_the_tests_that_hold_axe(self, workflow):
        (command,) = [c for c in commands(workflow, "accessibility") if "pytest" in c]
        targets = pytest_targets(command)
        assert "tests/report/test_browser.py" in targets
        for target in targets:
            path, _, test = target.partition("::")
            assert (ROOT / path).is_file()
            if test:
                assert f"def {test}(" in (ROOT / path).read_text(encoding="utf-8")
        # The first test runs the Playwright project `pages`, which holds the dashboard's axe.
        browser = (ROOT / "tests" / "web" / "test_browser.py").read_text(encoding="utf-8")
        assert 'run_project(npm, "pages")' in browser
        assert not re.search(static_pattern(), "a11y.spec.ts")
        assert (ROOT / "web" / "e2e" / "a11y.spec.ts").is_file()

    def test_the_demo_job_runs_the_slow_tests_that_open_the_built_site(self, workflow):
        (command,) = [c for c in commands(workflow, "demo") if "pytest" in c]
        assert pytest_targets(command) == ["tests/demo/test_site.py"]
        assert "-m slow" in command
        source = (ROOT / "tests" / "demo" / "test_site.py").read_text(encoding="utf-8")
        assert "pytest.mark.slow" in source
        # The project `static` has the axe tests over the demo's dashboard.
        assert re.search(static_pattern(), "a11y.static.spec.ts")
        assert (ROOT / "web" / "e2e" / "a11y.static.spec.ts").is_file()

    def test_the_jobs_that_open_a_browser_install_chromium_and_its_system_libraries(self, workflow):
        for job in ("accessibility", "demo"):
            run = commands(workflow, job)
            assert "npm --prefix web exec -- playwright install-deps chromium" in run
            assert "npm --prefix web run e2e:install" in run

"""When the session builds the dashboard (tests/dashboard.py): only if it is missing or stale."""

import os
import subprocess
from pathlib import Path

import pytest

import dashboard


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A `web/` with one source file and a `static/` with a build, the build the newer."""
    web, static = tmp_path / "web", tmp_path / "static"
    (web / "src").mkdir(parents=True)
    static.mkdir()
    for name in ("index.html", "vite.config.ts", "tsconfig.json", "package.json"):
        (web / name).write_text("{}")
    (web / "src" / "App.tsx").write_text("x")
    (static / "index.html").write_text("built")
    monkeypatch.setattr(dashboard, "WEB", web)
    monkeypatch.setattr(dashboard, "BUNDLED", static)
    set_times(web, 1_000)
    set_times(static, 2_000)
    return web, static


@pytest.fixture
def installed(tree):
    """The same tree, with the packages installed (a `node_modules` folder)."""
    web, _ = tree
    (web / "node_modules").mkdir()
    return tree


def set_times(folder: Path, seconds: int) -> None:
    for path in [folder, *folder.rglob("*")]:
        if path.is_file():
            os.utime(path, (seconds, seconds))


def test_a_build_newer_than_every_source_is_not_stale(tree):
    assert dashboard.is_stale() is False


def test_no_build_is_stale(tree):
    _, static = tree
    (static / "index.html").unlink()
    assert dashboard.is_stale() is True


@pytest.mark.parametrize("name", ["src/App.tsx", "index.html", "vite.config.ts", "package.json"])
def test_a_source_newer_than_the_build_makes_it_stale(tree, name):
    web, _ = tree
    os.utime(web / name, (3_000, 3_000))
    assert dashboard.is_stale() is True


def test_a_new_file_under_src_makes_it_stale(tree):
    web, _ = tree
    (web / "src" / "New.tsx").write_text("y")
    os.utime(web / "src" / "New.tsx", (3_000, 3_000))
    assert dashboard.is_stale() is True


class Recorder:
    def __init__(self, returncode=0):
        self.calls = []
        self.returncode = returncode

    def __call__(self, command, **options):
        self.calls.append((command, options["cwd"]))
        return subprocess.CompletedProcess(command, self.returncode, "out", "err")


def test_a_fresh_build_is_left_alone(installed, monkeypatch):
    run = Recorder()
    monkeypatch.setattr(dashboard.shutil, "which", lambda name: "npm")
    monkeypatch.setattr(dashboard.subprocess, "run", run)
    assert dashboard.build_if_stale() is None
    assert run.calls == []


def test_a_stale_build_is_made_in_the_web_folder(installed, monkeypatch):
    web, _ = installed
    os.utime(web / "src" / "App.tsx", (3_000, 3_000))
    run = Recorder()
    monkeypatch.setattr(dashboard.shutil, "which", lambda name: "npm")
    monkeypatch.setattr(dashboard.subprocess, "run", run)
    assert dashboard.build_if_stale() is None
    assert run.calls == [(["npm", "run", "build"], web)]


def test_a_failed_build_says_what_it_printed(installed, monkeypatch):
    web, _ = installed
    os.utime(web / "src" / "App.tsx", (3_000, 3_000))
    monkeypatch.setattr(dashboard.shutil, "which", lambda name: "npm")
    monkeypatch.setattr(dashboard.subprocess, "run", Recorder(returncode=1))
    assert dashboard.build_if_stale() == "outerr"


def test_without_npm_it_does_nothing(installed, monkeypatch):
    web, _ = installed
    os.utime(web / "src" / "App.tsx", (3_000, 3_000))
    run = Recorder()
    monkeypatch.setattr(dashboard.shutil, "which", lambda name: None)
    monkeypatch.setattr(dashboard.subprocess, "run", run)
    assert dashboard.build_if_stale() is None
    assert run.calls == []


def test_without_installed_packages_it_does_nothing(tree, monkeypatch):
    web, _ = tree
    os.utime(web / "src" / "App.tsx", (3_000, 3_000))
    run = Recorder()
    monkeypatch.setattr(dashboard.shutil, "which", lambda name: "npm")
    monkeypatch.setattr(dashboard.subprocess, "run", run)
    assert dashboard.build_if_stale() is None
    assert run.calls == []

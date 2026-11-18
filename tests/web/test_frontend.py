"""The built dashboard served at `/`, beside the API, and inside the wheel.

The wheel test builds the real thing: the Vite build in `web/` (when it is not there yet), then
`uv build --wheel`, then serves the files it finds in the wheel.
"""

import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from heartline.web.app import create_app
from heartline.web.frontend import BUNDLED, has_frontend

ROOT = Path(__file__).parents[2]
PAGE = '<!doctype html><title>fake dashboard</title><script src="/assets/app.js"></script>'
SCRIPT = "console.log('fake');"


@pytest.fixture
def fake_build(tmp_path):
    """A directory shaped like Vite's output, with a page and one asset."""
    build = tmp_path / "static"
    (build / "assets").mkdir(parents=True)
    (build / "index.html").write_text(PAGE)
    (build / "assets" / "app.js").write_text(SCRIPT)
    return build


@pytest.fixture
def served(db_file, fake_build):
    with TestClient(create_app(db_file, frontend=fake_build)) as client:
        yield client


class TestAFakeBuild:
    def test_the_page_is_at_the_root(self, served):
        response = served.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert response.text == PAGE

    def test_an_asset_is_served_as_javascript(self, served):
        response = served.get("/assets/app.js")
        assert response.status_code == 200
        assert "javascript" in response.headers["content-type"]
        assert response.text == SCRIPT

    def test_the_api_and_its_documentation_are_not_shadowed(self, served):
        assert served.get("/api/health").json()["status"] == "ok"
        assert served.get("/openapi.json").json()["info"]["title"] == "heartline"
        assert "swagger" in served.get("/docs").text.lower()

    def test_an_unknown_api_path_is_still_a_json_404(self, served):
        response = served.get("/api/nothing")
        assert response.status_code == 404
        assert response.json() == {"detail": "Not Found"}

    def test_an_unknown_asset_is_a_404_and_not_the_page(self, served):
        assert served.get("/assets/missing.js").status_code == 404

    def test_a_path_out_of_the_directory_is_not_served(self, served, fake_build):
        (fake_build.parent / "secret.txt").write_text("not for the browser")
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
            assert "not for the browser" not in served.get(path).text

    def test_the_page_is_only_read(self, served):
        assert served.post("/").status_code == 405


class TestWithoutABuild:
    def test_a_directory_with_no_page_leaves_the_api_alone(self, db_file, tmp_path):
        with TestClient(create_app(db_file, frontend=tmp_path)) as client:
            assert client.get("/").status_code == 404
            assert client.get("/api/health").status_code == 200

    def test_a_directory_that_does_not_exist_leaves_the_api_alone(self, db_file, tmp_path):
        with TestClient(create_app(db_file, frontend=tmp_path / "nowhere")) as client:
            assert client.get("/").status_code == 404
            assert client.get("/api/health").status_code == 200

    def test_has_frontend_wants_a_page_and_not_just_a_directory(self, tmp_path, fake_build):
        assert not has_frontend(tmp_path)
        assert not has_frontend(tmp_path / "nowhere")
        assert has_frontend(fake_build)


@pytest.fixture(scope="module")
def built_frontend():
    """The Vite build in the package, made now if it is not there (it needs `npm`)."""
    if not has_frontend(BUNDLED):
        npm = shutil.which("npm")
        if npm is None:
            pytest.skip("no built dashboard and no npm: run `npm --prefix web run build`")
        subprocess.run([npm, "--prefix", str(ROOT / "web"), "run", "build"], check=True)
    return BUNDLED


@pytest.fixture(scope="module")
def wheel(built_frontend, tmp_path_factory):
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("no uv on the path to build a wheel")
    out = tmp_path_factory.mktemp("wheel")
    subprocess.run([uv, "build", "--wheel", "--out-dir", str(out), str(ROOT)], check=True)
    [built] = out.glob("heartline-*.whl")
    return built


def assets_of(page: str) -> list[str]:
    """The paths the page loads: its scripts and stylesheets."""
    return re.findall(r'(?:src|href)="/(assets/[^"]+)"', page)


class TestTheWheel:
    def test_it_holds_the_page_and_every_asset_the_page_loads(self, wheel):
        with zipfile.ZipFile(wheel) as archive:
            names = set(archive.namelist())
            page = archive.read("heartline/web/static/index.html").decode()
        needed = assets_of(page)
        assert needed, "the page loads no script or stylesheet"
        for asset in needed:
            assert f"heartline/web/static/{asset}" in names

    def test_it_holds_the_lazy_chunk_the_page_imports_later(self, wheel):
        with zipfile.ZipFile(wheel) as archive:
            names = archive.namelist()
        assert any(re.fullmatch(r"heartline/web/static/assets/Timeline-.+\.js", n) for n in names)

    def test_a_request_for_the_root_returns_the_page_in_the_wheel(self, wheel, db_file, tmp_path):
        with zipfile.ZipFile(wheel) as archive:
            archive.extractall(tmp_path / "installed")
        unpacked = tmp_path / "installed" / "heartline" / "web" / "static"
        with TestClient(create_app(db_file, frontend=unpacked)) as client:
            response = client.get("/")
            assert response.status_code == 200
            assert response.text == (unpacked / "index.html").read_text()
            assert "<title>heartline</title>" in response.text
            for asset in assets_of(response.text):
                assert client.get(f"/{asset}").status_code == 200

    def test_the_default_app_serves_the_bundled_build(self, built_frontend, db_file):
        with TestClient(create_app(db_file)) as client:
            assert client.get("/").text == (built_frontend / "index.html").read_text()

"""The detector needs scikit-learn and nothing else does (T084).

`heartline.detect` says how to install the extra when scikit-learn is missing, and importing the
command line, which the whole tool starts from, never imports scikit-learn.
"""

import importlib
import subprocess
import sys

import pytest

DETECT = ("heartline.detect", "heartline.detect.split", "heartline.detect.dataset")


def test_without_scikit_learn_importing_the_package_says_to_install_the_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "sklearn", None)  # what a missing package looks like
    for name in DETECT:
        monkeypatch.delitem(sys.modules, name, raising=False)
    with pytest.raises(ImportError, match=r"pip install 'heartline\[detect\]'"):
        importlib.import_module("heartline.detect")
    with pytest.raises(ImportError, match="needs scikit-learn"):
        importlib.import_module("heartline.detect.dataset")


def test_with_scikit_learn_the_package_imports():
    importlib.import_module("heartline.detect")


def test_the_command_line_and_the_app_never_import_scikit_learn():
    code = (
        "import sys; import heartline.cli, heartline.web.app; "
        "assert 'sklearn' not in sys.modules, 'scikit-learn was imported'"
    )
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr

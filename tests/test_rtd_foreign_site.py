"""A foreign site that does not answer must not fail a docs check.

Seen on scitex-session #125, 2026-12-25: docs.scipy.org timed out once, Sphinx
wrote a warning about its inventory, and ``-W`` made the finished build a failure.

The end of the real build step is run under bash with the real Sphinx. The
inventory address is a closed port on this machine, so nothing leaves it.
"""

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/rtd-sphinx-build.yml"
SPHINX = Path(sys.executable).parent / "sphinx-build"
CLOSED_PORT = (
    "extensions = ['sphinx.ext.intersphinx']\n"
    "intersphinx_timeout = 2\n"
    "intersphinx_mapping = {'far': ('http://127.0.0.1:9/', None)}\n"
)
GOOD_PAGE = "Title\n=====\n\nText.\n"
BAD_PAGE = GOOD_PAGE + "\n:doc:`a page that is not there`\n"


def _build_part():
    steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["docs-sphinx"]["steps"]
    run = next(step["run"] for step in steps if step.get("id") == "build")
    return "set -eo pipefail\n" + run[run.index("WARNINGS=$(mktemp)") :]


def _build(folder, conf, page, strict="true"):
    (folder / ".venv/bin").mkdir(parents=True)
    (folder / ".venv/bin/sphinx-build").symlink_to(SPHINX)
    (folder / "docs").mkdir()
    (folder / "docs/conf.py").write_text(conf)
    (folder / "docs/index.rst").write_text(page)
    return subprocess.run(
        ["bash", "-c", _build_part()],
        cwd=folder,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(folder),
            "CONFDIR": "docs",
            "FAIL_ON_WARNING": strict,
            "SPHINX_OPTS": "-W" if strict == "true" else "",
            "GITHUB_OUTPUT": str(folder / "output.txt"),
        },
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_an_unreachable_inventory_alone_does_not_fail_the_build(tmp_path):
    # Arrange
    conf = CLOSED_PORT
    # Act
    done = _build(tmp_path, conf, GOOD_PAGE)
    # Assert
    assert done.returncode == 0, done.stdout + done.stderr


def test_an_unreachable_inventory_is_named_in_a_notice(tmp_path):
    # Arrange
    conf = CLOSED_PORT
    # Act
    done = _build(tmp_path, conf, GOOD_PAGE)
    # Assert
    assert "::warning title=foreign site not reached::" in done.stdout


def test_the_finished_build_is_handed_on_after_an_unreachable_inventory(tmp_path):
    # Arrange
    conf = CLOSED_PORT
    # Act
    _build(tmp_path, conf, GOOD_PAGE)
    # Assert
    assert (tmp_path / "output.txt").read_text() == "html_dir=docs/_build/html\n"


@pytest.mark.parametrize("conf", ["", CLOSED_PORT], ids=["site-fine", "site-away"])
def test_a_mistake_in_the_docs_still_fails_the_build(tmp_path, conf):
    # Arrange
    page = BAD_PAGE
    # Act
    done = _build(tmp_path, conf, page)
    # Assert
    assert done.returncode == 1, done.stdout + done.stderr


def test_a_build_that_breaks_keeps_its_own_exit_code(tmp_path):
    # Arrange
    conf = CLOSED_PORT + "raise RuntimeError('broken')\n"
    # Act
    done = _build(tmp_path, conf, GOOD_PAGE)
    # Assert
    assert done.returncode == 2, done.stdout + done.stderr


def test_clean_docs_pass_without_a_notice(tmp_path):
    # Arrange
    conf = ""
    # Act
    done = _build(tmp_path, conf, GOOD_PAGE)
    # Assert
    assert (done.returncode, "::warning" in done.stdout) == (0, False)

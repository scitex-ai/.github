"""Run scripts/scitex-ci-scratch-prune with the real uv in throwaway folders."""

from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parents[1] / "scripts/scitex-ci-scratch-prune"
_OLD = 1_600_000_000  # 2020
# Everything the script calls except docker, which must stay out of reach here.
_TOOLS = (
    "basename",
    "bash",
    "cut",
    "env",
    "find",
    "getent",
    "id",
    "rm",
    "stat",
    "tail",
    "uv",
)


@pytest.fixture
def layout(tmp_path):
    """A CI folder with a uv cache: one entry in use, one nothing refers to; all files old."""
    root = tmp_path / "ci"
    cache = root / "uv-cache"
    wheel = tmp_path / "demo-1.0-py3-none-any.whl"
    _write_wheel(wheel)
    environment = {**os.environ, "UV_CACHE_DIR": str(cache), "UV_NO_CONFIG": "1"}
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "-q",
            "--offline",
            "--target",
            str(tmp_path / "site"),
            str(wheel),
        ],
        env=environment,
        check=True,
        timeout=60,
    )
    unused = cache / "archive-v0/nothing-refers-to-this/data.txt"
    unused.parent.mkdir(parents=True)
    unused.write_text("x")
    old_temp = root / "runner/_work/_temp/left-behind.txt"
    old_temp.parent.mkdir(parents=True)
    old_temp.write_text("x")
    for path in root.rglob("*"):
        if not path.is_symlink():
            os.utime(path, (_OLD, _OLD))
    return root


def _write_wheel(path):
    import base64
    import hashlib
    import zipfile

    files = {
        "demo/__init__.py": b"value = 1\n",
        "demo-1.0.dist-info/METADATA": b"Metadata-Version: 2.1\nName: demo\nVersion: 1.0\n",
        "demo-1.0.dist-info/WHEEL": b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    record = "".join(
        f"{name},sha256={base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b'=').decode()},{len(body)}\n"
        for name, body in files.items()
    )
    files["demo-1.0.dist-info/RECORD"] = (
        record + "demo-1.0.dist-info/RECORD,,\n"
    ).encode()
    with zipfile.ZipFile(path, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)


def _prune(root, **extra):
    tools = root.parent / "tools"
    tools.mkdir(exist_ok=True)
    for name in _TOOLS:
        link = tools / name
        if not link.is_symlink():
            link.symlink_to(shutil.which(name))
    empty = root.parent / "host-tmp"
    empty.mkdir(exist_ok=True)
    return subprocess.run(
        [str(tools / "bash"), str(_SCRIPT)],
        env={
            "PATH": str(tools),
            "HOME": str(root.parent),
            "CI_PRUNE_LAYOUTS": str(root),
            "CI_PRUNE_HOST_TMPS": str(empty),
            **extra,
        },
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout


def _files(folder):
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*"))


def _installed_package(root):
    return list((root / "uv-cache").glob("archive-v0/*/demo/__init__.py"))


def test_old_files_of_an_entry_in_use_stay(layout):
    # Arrange
    before = _installed_package(layout)
    # Act
    _prune(layout)
    # Assert
    assert _installed_package(layout) == before != []


def test_an_entry_nothing_refers_to_goes(layout):
    # Arrange
    unused = layout / "uv-cache/archive-v0/nothing-refers-to-this"
    # Act
    _prune(layout)
    # Assert
    assert not unused.exists()


def test_a_cache_in_use_is_left_alone_and_the_log_says_so(layout):
    # Arrange
    cache = layout / "uv-cache"
    before = _files(cache)
    with (cache / ".lock").open("r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        # Act
        said = _prune(layout, UV_LOCK_TIMEOUT_S="1")
    # Assert
    assert ("uv cache left alone, uv cache prune failed" in said, _files(cache)) == (
        True,
        before,
    )


def test_dry_run_names_the_command_and_removes_nothing(layout):
    # Arrange
    before = _files(layout)
    # Act
    said = _prune(layout, DRY_RUN="1")
    # Assert
    assert ("uv cache prune" in said, _files(layout)) == (True, before)


def test_old_runner_temp_files_still_go(layout):
    # Arrange
    old = layout / "runner/_work/_temp/left-behind.txt"
    # Act
    _prune(layout)
    # Assert
    assert not old.exists()

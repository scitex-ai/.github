"""Run scripts/scitex-ci-scratch-prune with the real uv in throwaway folders."""

from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parents[1] / "scripts/scitex-ci-scratch-prune"
_OLD = 1_600_000_000  # 2020
# Everything the script calls except docker, which must stay out of reach here.
_TOOLS = (
    "basename",
    "bash",
    "cut",
    "date",
    "env",
    "find",
    "getent",
    "id",
    "rm",
    "rmdir",
    "sort",
    "stat",
    "tail",
    "uniq",
    "uv",
    "xargs",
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


def _in_days(days):
    """A later clock for the script: when a file arrived cannot be set back."""
    return str(int(time.time()) + days * 86400)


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
    _prune(layout, CI_PRUNE_NOW=_in_days(4))
    # Assert
    assert not old.exists()


def test_a_fresh_file_deep_in_an_old_folder_stays(layout):
    # Arrange
    temp = layout / "runner/_work/_temp"
    fresh = temp / "old-folder/deeper/fresh.txt"
    fresh.parent.mkdir(parents=True)
    (temp / "old-folder/old.txt").write_text("x")
    fresh.write_text("x")
    # Four days on, everything here is old; only this file is written later.
    later = time.time() + 3 * 86400
    os.utime(fresh, (later, later))
    for path in (temp / "old-folder/old.txt", fresh.parent, temp / "old-folder"):
        os.utime(path, (_OLD, _OLD))
    # Act
    _prune(layout, CI_PRUNE_NOW=_in_days(4))
    # Assert
    assert _files(temp) == [
        "old-folder",
        "old-folder/deeper",
        "old-folder/deeper/fresh.txt",
    ]


def test_old_folders_go_once_nothing_is_left_in_them(layout):
    # Arrange
    temp = layout / "runner/_work/_temp"
    (temp / "a/b c/empty").mkdir(parents=True)
    (temp / "a/b c/old.txt").write_text("x")
    # Act
    _prune(layout, CI_PRUNE_NOW=_in_days(4))
    # Assert
    assert (temp.is_dir(), _files(temp)) == (True, [])


def test_a_file_unpacked_just_now_stays_whatever_its_own_date(layout):
    # Arrange
    unpacked = layout / "runner/_work/_temp/tool/package.json"
    unpacked.parent.mkdir()
    unpacked.write_text("{}")
    os.utime(unpacked, (_OLD, _OLD))
    os.utime(unpacked.parent, (_OLD, _OLD))
    # Act
    _prune(layout)
    # Assert
    assert unpacked.exists()


def test_dry_run_counts_old_files_and_removes_none(layout):
    # Arrange
    before = _files(layout)
    # Act
    said = _prune(layout, DRY_RUN="1", CI_PRUNE_NOW=_in_days(4))
    # Assert
    assert ("would remove: 1 old file(s) in" in said, _files(layout)) == (True, before)


@pytest.mark.parametrize(("fresh", "stays"), [(True, True), (False, False)])
def test_a_job_folder_in_tmp_goes_only_without_fresh_files(layout, fresh, stays):
    # Arrange
    folder = layout.parent / "host-tmp/ci-demo"
    inside = folder / "deeper/file.txt"
    inside.parent.mkdir(parents=True)
    inside.write_text("x")
    if fresh:
        later = time.time() + 3 * 86400
        os.utime(inside, (later, later))
    os.utime(folder, (_OLD, _OLD))
    # Act
    _prune(layout, CI_PRUNE_NOW=_in_days(4))
    # Assert
    assert folder.exists() is stays

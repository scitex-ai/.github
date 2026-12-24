"""Real shell controls for the uv cache a self-hosted runner keeps between jobs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_pytest_declared_install import _install_script, _install_step, _workflow

# A small installer in the place of uv: "unpacks" one package into its cache and
# hard-links it into the environment, as uv does.
_LINKING_UV = (
    f"#!/usr/bin/env -S {sys.executable} -I -S\n"
    + """import json, os, pathlib, sys
cache = pathlib.Path(os.environ['UV_CACHE_DIR'])
with open('uv-calls.jsonl', 'a') as stream:
    stream.write(json.dumps([str(cache), sys.argv[1:]]) + '\\n')
if sys.argv[1] == 'venv':
    pathlib.Path('.venv/bin').mkdir(parents=True)
    sys.exit(0)
archive = cache / 'archive-v0/one/package.py'
if not archive.exists():
    archive.parent.mkdir(parents=True)
    archive.write_text('value = 1\\n')
if os.environ.get('FAIL_INSTALL'):
    sys.exit(2)
installed = pathlib.Path('.venv/package.py')
if not installed.exists():
    os.link(archive, installed)
pytest = pathlib.Path('.venv/bin/pytest')
pytest.write_text('#!/bin/sh\\nexit 0\\n')
pytest.chmod(0o700)
"""
)


def _steps():
    return _workflow()["jobs"]["pytest-matrix"]["steps"]


def _claim_step():
    return next(step for step in _steps() if step.get("id") == "kept-uv-cache")


def _claim(work, **limits):
    """Run the claim step for a new job of the runner that owns ``work``."""
    temp = work / "_temp"
    temp.mkdir(parents=True, exist_ok=True)
    output = work / "job-output"
    output.write_text("")
    # The disk of the machine that runs this test may itself be full.
    settings = {**_claim_step()["env"], "MAX_DISK_PERCENT": 101, **limits}
    result = subprocess.run(
        ["/bin/bash", "-c", _claim_step()["run"]],
        env={
            **os.environ,
            **{key: str(value) for key, value in settings.items()},
            "RUNNER_TEMP": str(temp),
            "GITHUB_OUTPUT": str(output),
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return Path(output.read_text().strip().removeprefix("path=")), result.stdout


def _install(work, name, cache, **extra):
    """Run the actual install shell of job ``name`` against the claimed cache."""
    checkout = work / name
    binary = checkout / "bin"
    binary.mkdir(parents=True)
    uv = binary / "uv"
    uv.write_text(_LINKING_UV)
    uv.chmod(0o700)
    script = (
        _install_script()
        + 'printf "%s\\n" "$UV_CACHE_DIR" "${KEPT_UV_CACHE-unset}" > seen-by-tests\n'
    )
    result = subprocess.run(
        ["/bin/bash", "-c", script],
        cwd=checkout,
        env={
            **os.environ,
            "UV_CACHE_DIR": str(work / "private"),
            "KEPT_UV_CACHE": str(cache),
            "DEPENDENCY_GROUP": "",
            "PATH": str(binary) + os.pathsep + os.defpath,
            **extra,
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result, checkout


def _finished_job(work):
    cache, _ = _claim(work)
    result, checkout = _install(work, "first", cache)
    assert result.returncode == 0, result.stderr
    return cache, checkout


def test_next_job_of_the_runner_gets_the_sealed_cache_back(tmp_path):
    # Arrange
    work = tmp_path / "_work"
    cache, checkout = _finished_job(work)
    # Act
    again, said = _claim(work)
    # Assert
    assert again == cache == work.resolve() / "_scitex-uv-cache"
    assert (again / "archive-v0/one/package.py").samefile(checkout / ".venv/package.py")
    assert "emptied" not in said


def test_only_the_install_uses_the_kept_cache_and_it_asks_the_index_again(tmp_path):
    # Arrange
    work = tmp_path / "_work"
    # Act
    cache, checkout = _finished_job(work)
    calls = [
        json.loads(line)
        for line in (checkout / "uv-calls.jsonl").read_text().splitlines()
    ]
    # Assert
    assert [used for used, _ in calls] == [str(cache)] * 3
    assert "--refresh" in calls[1][1]
    assert (checkout / "seen-by-tests").read_text().splitlines() == [
        str(work / "private"),
        "unset",
    ]


def _write_into_installed_file(cache, checkout):
    with (checkout / ".venv/package.py").open("a") as stream:
        stream.write("value = 2\n")


def _overwrite_with_same_size_and_an_old_time(cache, checkout):
    installed = checkout / ".venv/package.py"
    installed.write_text("value = 3\n")
    os.utime(installed, (1, 1))


def _delete_one_cached_file(cache, checkout):
    (cache / "archive-v0/one/package.py").unlink()


def _remove_the_seal_by_hand(cache, checkout):
    cache.with_name(cache.name + ".seal").unlink()


@pytest.mark.parametrize(
    "damage",
    [
        _write_into_installed_file,
        _overwrite_with_same_size_and_an_old_time,
        _delete_one_cached_file,
        _remove_the_seal_by_hand,
    ],
)
def test_a_cache_that_differs_from_its_seal_is_emptied(tmp_path, damage):
    # Arrange
    work = tmp_path / "_work"
    damage(*_finished_job(work))
    # Act
    again, said = _claim(work)
    # Assert
    assert list(again.iterdir()) == []
    assert "uv cache emptied" in said


def test_an_install_that_did_not_finish_leaves_no_trusted_cache(tmp_path):
    # Arrange
    work = tmp_path / "_work"
    cache, _ = _claim(work)
    result, _ = _install(work, "first", cache, FAIL_INSTALL="1")
    assert (result.returncode, (cache / "archive-v0/one/package.py").exists()) == (
        2,
        True,
    )
    # Act
    again, said = _claim(work)
    # Assert
    assert list(again.iterdir()) == []
    assert "it has no seal" in said


def test_a_cache_over_the_size_limit_is_emptied(tmp_path):
    # Arrange
    work = tmp_path / "_work"
    _finished_job(work)
    # Act
    again, said = _claim(work, MAX_GB=0)
    # Assert
    assert list(again.iterdir()) == []
    assert "uv cache emptied" in said


def test_a_full_disk_keeps_no_cache_and_offers_none_to_the_install(tmp_path):
    # Arrange
    work = tmp_path / "_work"
    cache, _ = _finished_job(work)
    # Act
    _, said = _claim(work, MAX_DISK_PERCENT=0)
    # Assert
    assert (work / "job-output").read_text() == ""
    assert not cache.exists()
    assert "no uv cache kept" in said


def test_hosted_runners_and_the_off_switch_use_the_private_cache_only():
    # Arrange
    names = [step.get("name") for step in _steps()]
    # Act
    claim = _claim_step()
    # Assert
    assert (
        claim["if"]
        == "runner.environment == 'self-hosted' && vars.CI_KEEP_UV_CACHE != 'false'"
    )
    assert names.index(_install_step()["name"]) == names.index(claim["name"]) + 1
    assert (
        _install_step()["env"]["KEPT_UV_CACHE"]
        == "${{ steps.kept-uv-cache.outputs.path }}"
    )

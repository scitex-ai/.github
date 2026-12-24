"""Real shell controls for the uv cache a self-hosted runner keeps between jobs."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_pytest_declared_install import _install_script, _install_step, _workflow

_RUNNER = "scitex-ci-02"

# A small installer in the place of uv: "unpacks" one package into its cache and
# hard-links it into the environment, as uv does. With WAIT_IN_INSTALL it stays
# in the middle of that, so that a test can stop the job there.
_LINKING_UV = (
    f"#!/usr/bin/env -S {sys.executable} -I -S\n"
    + """import json, os, pathlib, sys, time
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
if os.environ.get('WAIT_IN_INSTALL'):
    pathlib.Path('half-installed').write_text(str(os.getpid()))
    while not pathlib.Path('go-on').exists():
        time.sleep(0.02)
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


def _claim(work, **settings):
    """Run the claim step for a new job of the runner that owns ``work``."""
    temp = work / "_temp"
    temp.mkdir(parents=True, exist_ok=True)
    output = work / "job-output"
    output.write_text("")
    # The disk of the machine that runs this test may itself be full.
    environment = {
        **_claim_step()["env"],
        "KEEP_ON": "true",
        "MAX_DISK_PERCENT": 101,
        "RUNNER_NAME": _RUNNER,
        **settings,
    }
    result = subprocess.run(
        ["/bin/bash", "-c", _claim_step()["run"]],
        env={
            **os.environ,
            **{key: str(value) for key, value in environment.items()},
            "RUNNER_TEMP": str(temp),
            "GITHUB_OUTPUT": str(output),
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    given = dict(line.split("=", 1) for line in output.read_text().splitlines())
    return SimpleNamespace(
        path=given.get("path", ""), claim=given.get("claim", ""), said=result.stdout
    )


def _start_install(work, name, claimed, **extra):
    """Start the actual install shell of job ``name`` in its own checkout."""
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
    process = subprocess.Popen(
        ["/bin/bash", "-c", script],
        cwd=checkout,
        start_new_session=True,
        env={
            **os.environ,
            "UV_CACHE_DIR": str(work / "private"),
            "KEPT_UV_CACHE": claimed.path,
            "KEPT_UV_CLAIM": claimed.claim,
            "DEPENDENCY_GROUP": "",
            "PATH": str(binary) + os.pathsep + os.defpath,
            **extra,
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return process, checkout


def _install(work, name, claimed, **extra):
    process, checkout = _start_install(work, name, claimed, **extra)
    said, _ = process.communicate(timeout=30)
    calls = [
        json.loads(line)
        for line in (checkout / "uv-calls.jsonl").read_text().splitlines()
    ]
    return SimpleNamespace(
        code=process.returncode,
        said=said,
        checkout=checkout,
        calls=calls,
        caches={used for used, _ in calls},
    )


def _until(condition):
    end = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < end, "waited 20 s in vain"
        time.sleep(0.02)


@pytest.fixture
def work(tmp_path):
    return tmp_path / "_work"


@pytest.fixture
def finished(work):
    """One job that installed and ended well."""
    claimed = _claim(work)
    job = _install(work, "first", claimed)
    if job.code:
        pytest.fail(job.said)
    return SimpleNamespace(
        cache=Path(claimed.path),
        claimed=claimed,
        installed=job.checkout / ".venv/package.py",
        **vars(job),
    )


@pytest.fixture
def half_installed(work):
    """A job in the middle of its install; whatever is left of it ends with the test."""
    claimed = _claim(work)
    process, checkout = _start_install(work, "first", claimed, WAIT_IN_INSTALL="1")
    _until((checkout / "half-installed").exists)
    yield SimpleNamespace(process=process, checkout=checkout, cache=Path(claimed.path))
    (checkout / "go-on").touch()
    process.communicate(timeout=30)


# --- which runners keep one ---------------------------------------------------


@pytest.mark.parametrize(
    "keep_on, kept",
    [
        ("", False),
        ("false", False),
        ("true", True),
        ("scitex-ci-02", True),
        ("scitex-ci-01,scitex-ci-02", True),
        ("scitex-ci-01, scitex-ci-02", True),
        ("scitex-ci-02-05", False),
        ("scitex-ci-0", False),
        ("ci-02", False),
        ("scitex-ci-0.", False),
        ("scitex-ci-01,scitex-ci-02-05", False),
    ],
)
def test_the_variable_names_the_runners_exactly(work, keep_on, kept):
    # Arrange
    # Act
    claimed = _claim(work, KEEP_ON=keep_on)
    # Assert
    assert bool(claimed.path) is kept


def test_a_runner_with_a_longer_name_is_not_meant(work):
    # Arrange
    # Act
    claimed = _claim(work, KEEP_ON="scitex-ci-02", RUNNER_NAME="scitex-ci-02-05")
    # Assert
    assert claimed.path == ""


def test_a_runner_that_is_no_longer_named_loses_its_cache(work, finished):
    # Arrange
    # Act
    _claim(work, KEEP_ON="false")
    # Assert
    assert not finished.cache.exists()


def test_the_claim_step_reads_the_organization_variable():
    # Arrange
    # Act
    step = _claim_step()
    # Assert
    assert step["env"]["KEEP_ON"] == "${{ vars.CI_KEEP_UV_CACHE }}"


def test_hosted_runners_never_keep_one():
    # Arrange
    # Act
    step = _claim_step()
    # Assert
    assert step["if"] == "runner.environment == 'self-hosted'"


def test_the_install_step_follows_the_claim_directly():
    # Arrange
    names = [step.get("name") for step in _steps()]
    # Act
    after = names[names.index(_claim_step()["name"]) + 1]
    # Assert
    assert after == _install_step()["name"]


def test_the_install_step_gets_cache_and_claim():
    # Arrange
    # Act
    given = {
        key: value
        for key, value in _install_step()["env"].items()
        if key.startswith("KEPT_")
    }
    # Assert
    assert given == {
        "KEPT_UV_CACHE": "${{ steps.kept-uv-cache.outputs.path }}",
        "KEPT_UV_CLAIM": "${{ steps.kept-uv-cache.outputs.claim }}",
    }


# --- a job that ended well ----------------------------------------------------


def test_the_cache_lies_beside_the_runner_temp(work, finished):
    # Arrange
    # Act
    # Assert
    assert finished.cache == work.resolve() / "_scitex-uv-cache"


def test_next_job_of_the_runner_gets_the_sealed_cache_back(work, finished):
    # Arrange
    # Act
    again = _claim(work)
    # Assert
    assert (Path(again.path) / "archive-v0/one/package.py").samefile(finished.installed)


def test_every_uv_call_of_the_install_uses_the_kept_cache(finished):
    # Arrange
    # Act
    # Assert
    assert finished.caches == {str(finished.cache)}


def test_the_install_asks_the_index_again(finished):
    # Arrange
    # Act
    arguments = finished.calls[1][1]
    # Assert
    assert "--refresh" in arguments


def test_the_tests_see_the_private_cache_only(work, finished):
    # Arrange
    # Act
    seen = (finished.checkout / "seen-by-tests").read_text().splitlines()
    # Assert
    assert seen == [str(work / "private"), "unset"]


# --- a cache that must not be trusted -----------------------------------------


def _write_into_installed_file(job):
    with job.installed.open("a") as stream:
        stream.write("value = 2\n")


def _overwrite_with_same_size_and_an_old_time(job):
    job.installed.write_text("value = 3\n")
    os.utime(job.installed, (1, 1))


def _delete_one_cached_file(job):
    (job.cache / "archive-v0/one/package.py").unlink()


def _remove_the_seal_by_hand(job):
    job.cache.with_name(job.cache.name + ".seal").unlink()


@pytest.mark.parametrize(
    "damage",
    [
        _write_into_installed_file,
        _overwrite_with_same_size_and_an_old_time,
        _delete_one_cached_file,
        _remove_the_seal_by_hand,
    ],
)
def test_a_cache_that_differs_from_its_seal_is_emptied(work, finished, damage):
    # Arrange
    damage(finished)
    # Act
    again = _claim(work)
    # Assert
    assert list(Path(again.path).iterdir()) == []


def test_the_log_names_the_changed_file(work, finished):
    # Arrange
    _write_into_installed_file(finished)
    # Act
    again = _claim(work)
    # Assert
    assert "archive-v0/one/package.py" in again.said


def test_a_failed_install_leaves_no_trusted_cache(work):
    # Arrange
    _install(work, "first", _claim(work), FAIL_INSTALL="1")
    # Act
    again = _claim(work)
    # Assert
    assert list(Path(again.path).iterdir()) == []


def test_a_cache_over_the_size_limit_is_emptied(work, finished):
    # Arrange
    # Act
    again = _claim(work, MAX_GB=0)
    # Assert
    assert list(Path(again.path).iterdir()) == []


def test_a_full_disk_offers_no_cache_to_the_install(work, finished):
    # Arrange
    # Act
    again = _claim(work, MAX_DISK_PERCENT=0)
    # Assert
    assert again.path == ""


def test_a_full_disk_keeps_no_cache(work, finished):
    # Arrange
    # Act
    _claim(work, MAX_DISK_PERCENT=0)
    # Assert
    assert not finished.cache.exists()


# --- a job stopped in the middle, and two jobs at once ------------------------


def test_a_job_killed_while_installing_leaves_files_but_no_seal(half_installed):
    # Arrange
    seal = half_installed.cache.with_name(half_installed.cache.name + ".seal")
    # Act
    os.killpg(half_installed.process.pid, signal.SIGKILL)
    half_installed.process.wait(timeout=30)
    # Assert
    assert (
        (half_installed.cache / "archive-v0/one/package.py").exists(),
        seal.exists(),
    ) == (True, False)


def test_the_job_after_a_killed_one_starts_empty(work, half_installed):
    # Arrange
    os.killpg(half_installed.process.pid, signal.SIGKILL)
    half_installed.process.wait(timeout=30)
    # Act
    again = _claim(work)
    # Assert
    assert ("it has no seal" in again.said, list(Path(again.path).iterdir())) == (
        True,
        [],
    )


def test_an_installer_that_outlives_its_killed_job_keeps_other_jobs_out(
    work, half_installed
):
    # Arrange — only the shell of the job dies, its installer goes on writing.
    os.kill(half_installed.process.pid, signal.SIGKILL)
    half_installed.process.wait(timeout=30)
    # Act
    again = _claim(work)
    # Assert
    assert ("still holds it" in again.said, again.path) == (True, "")


def test_a_second_job_beside_an_installing_one_uses_its_private_cache(
    work, half_installed
):
    # Arrange — another repository on the same runner.
    second = _claim(work)
    # Act
    job = _install(work, "other-repository", second)
    # Assert
    assert (job.code, job.caches) == (0, {str(work / "private")})


def test_a_job_whose_claim_was_taken_over_uses_its_private_cache(work):
    # Arrange — both jobs claim before one of them installs.
    first = _claim(work)
    _claim(work)
    # Act
    job = _install(work, "first", first)
    # Assert
    assert (job.code, job.caches) == (0, {str(work / "private")})


def test_a_claim_is_void_once_another_job_installed_and_ended(work):
    # Arrange
    first = _claim(work)
    _install(work, "other-repository", _claim(work))
    # Act
    job = _install(work, "first", first)
    # Assert
    assert job.caches == {str(work / "private")}


def test_a_process_started_by_the_tests_keeps_the_next_job_out(work):
    # Arrange — a helper that outlives the install step of its job.
    script = _install_script() + "sleep 30 > /dev/null 2>&1 &\necho $! > helper\n"
    claimed = _claim(work)
    checkout = _install(work, "first", claimed).checkout
    second = _claim(work)
    helper = subprocess.run(
        ["/bin/bash", "-c", "rm -r .venv\n" + script],
        cwd=checkout,
        stdout=subprocess.DEVNULL,
        timeout=30,
        check=True,
        env={
            **os.environ,
            "UV_CACHE_DIR": str(work / "private"),
            "KEPT_UV_CACHE": second.path,
            "KEPT_UV_CLAIM": second.claim,
            "DEPENDENCY_GROUP": "",
            "PATH": str(checkout / "bin") + os.pathsep + os.defpath,
        },
    ) and int((checkout / "helper").read_text())
    # Act
    again = _claim(work)
    os.kill(helper, signal.SIGKILL)
    # Assert
    assert again.path == ""


def test_a_leftover_process_that_writes_during_the_install_fails_the_job(
    work, finished
):
    # Arrange — it belongs to the first job and changes the file they share.
    process, checkout = _start_install(
        work, "second", _claim(work), WAIT_IN_INSTALL="1"
    )
    _until((checkout / "half-installed").exists)
    _write_into_installed_file(finished)
    # Act
    (checkout / "go-on").touch()
    said, _ = process.communicate(timeout=30)
    # Assert
    assert (process.returncode, "cannot be trusted" in said) == (1, True)

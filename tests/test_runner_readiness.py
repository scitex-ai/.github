"""Real-shell checks for scripts/runner-readiness.sh (host readiness gate)."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/runner-readiness.sh"


def _run(tmp_path, *args):
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(tmp_path),
        "READINESS_ACCOUNT_HOME": str(tmp_path),
        "READINESS_MIN_FREE_GIB": "0",
    }
    return subprocess.run(
        ["/bin/bash", str(SCRIPT), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.fixture
def runner_dir(tmp_path):
    runner = tmp_path / "actions-runner-org-02"
    runner.mkdir()
    (runner / ".runner").write_text("{}")
    run = runner / "run.sh"
    run.write_text("#!/bin/sh\n")
    run.chmod(0o755)
    (runner / ".env").write_text("RUNNER_TOOL_CACHE=/x\nAGENT_TOOLSDIRECTORY=/x\n")
    return runner


def test_dangling_scitex_link_is_reported(tmp_path, runner_dir):
    # Arrange
    (tmp_path / ".scitex").mkdir()
    (tmp_path / ".scitex" / "cloud").symlink_to(tmp_path / "missing-state" / "cloud")
    # Act
    result = _run(tmp_path, str(runner_dir))
    # Assert
    assert (
        "FAIL  dangling ~/.scitex/* symlinks (create their targets): cloud"
        in result.stdout
    )


def test_present_scitex_link_passes(tmp_path, runner_dir):
    # Arrange
    (tmp_path / "state" / "cloud").mkdir(parents=True)
    (tmp_path / ".scitex").mkdir()
    (tmp_path / ".scitex" / "cloud").symlink_to(tmp_path / "state" / "cloud")
    # Act
    result = _run(tmp_path, str(runner_dir))
    # Assert
    assert "PASS  no dangling ~/.scitex/* symlinks" in result.stdout


def test_missing_per_runner_tool_cache_fails(tmp_path, runner_dir):
    # Arrange
    (runner_dir / ".env").write_text("LANG=C.UTF-8\n")
    # Act
    result = _run(tmp_path, str(runner_dir))
    # Assert
    assert "lacks RUNNER_TOOL_CACHE" in result.stdout


def test_relative_ci_scratch_root_fails(tmp_path, runner_dir):
    # Arrange
    with (runner_dir / ".env").open("a") as env:
        env.write("CI_SCRATCH_ROOT=relative/ci\n")
    # Act
    result = _run(tmp_path, str(runner_dir))
    # Assert
    assert "CI_SCRATCH_ROOT=relative/ci must be an absolute" in result.stdout


def test_directory_that_is_not_a_runner_fails(tmp_path):
    # Arrange
    plain = tmp_path / "not-a-runner"
    plain.mkdir()
    # Act
    result = _run(tmp_path, str(plain))
    # Assert
    assert "not-a-runner: not a configured runner dir" in result.stdout


def test_any_failure_exits_nonzero(tmp_path):
    # Arrange
    plain = tmp_path / "not-a-runner"
    plain.mkdir()
    # Act
    result = _run(tmp_path, str(plain))
    # Assert
    assert result.returncode == 1


def test_no_runner_dir_is_a_failure_not_a_vacuous_pass(tmp_path):
    # Arrange
    # Act
    result = _run(tmp_path)
    # Assert
    assert "FAIL  no RUNNER_DIR given" in result.stdout

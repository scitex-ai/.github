"""Real-shell checks for the job-owned HOME action (scripts/job-home.sh)."""

import os
import pwd
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/job-home.sh"
ACTION = ROOT / ".github/actions/job-home/action.yml"
JOB_HOME_ACTION = "scitex-ai/.github/.github/actions/job-home"
ACCOUNT_HOME = pwd.getpwuid(os.getuid()).pw_dir


def _run(mode, env):
    return subprocess.run(
        ["/bin/bash", str(SCRIPT), mode],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


def _github_env(path):
    pairs = (line.split("=", 1) for line in path.read_text().splitlines())
    return dict(pairs)


@pytest.fixture
def runner(tmp_path):
    temp = tmp_path / "_temp"
    temp.mkdir()
    github_env = tmp_path / "github_env"
    github_env.write_text("")
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": ACCOUNT_HOME,
        "RUNNER_TEMP": str(temp),
        "GITHUB_ENV": str(github_env),
        "JOB_HOME_RUNNER_ENVIRONMENT": "self-hosted",
    }
    return env, temp, github_env


@pytest.fixture
def exported(runner):
    env, temp, github_env = runner
    _run("setup", env)
    return _github_env(github_env), temp


def test_setup_succeeds_on_self_hosted(runner):
    # Arrange
    env, _temp, _github_env_path = runner
    # Act
    result = _run("setup", env)
    # Assert
    assert result.returncode == 0, result.stderr


def test_setup_exports_home_inside_runner_temp(exported):
    # Arrange
    values, temp = exported
    # Act
    home = Path(values["HOME"]).resolve()
    # Assert
    assert home.parent == temp.resolve()


@pytest.mark.parametrize(
    "key,suffix",
    [
        ("XDG_CONFIG_HOME", ".config"),
        ("XDG_CACHE_HOME", ".cache"),
        ("XDG_DATA_HOME", ".local/share"),
        ("XDG_STATE_HOME", ".local/state"),
        ("SCITEX_DIR", ".scitex"),
    ],
)
def test_setup_exports_existing_state_dirs_under_the_job_home(exported, key, suffix):
    # Arrange
    values, _temp = exported
    # Act
    path = Path(values[key])
    # Assert
    assert (path, path.is_dir()) == (Path(values["HOME"]) / suffix, True)


def test_setup_points_caches_at_the_ci_owned_root_not_the_job_home(exported):
    # Arrange
    values, _temp = exported
    root = ACCOUNT_HOME + "/.cache/scitex-ci"
    # Act
    caches = (
        values["CI_SCRATCH_ROOT"],
        values["UV_CACHE_DIR"],
        values["PIP_CACHE_DIR"],
    )
    # Assert
    assert caches == (root, root + "/uv-cache", root + "/pip-cache")


def test_setup_keeps_runner_provided_cache_settings(runner):
    # Arrange
    env, _temp, github_env = runner
    env = dict(env, CI_SCRATCH_ROOT="/scratch/ci", UV_CACHE_DIR="/srv/uv")
    # Act
    _run("setup", env)
    values = _github_env(github_env)
    # Assert
    assert (
        values["CI_SCRATCH_ROOT"],
        values["UV_CACHE_DIR"],
        values["PIP_CACHE_DIR"],
    ) == (
        "/scratch/ci",
        "/srv/uv",
        "/scratch/ci/pip-cache",
    )


def test_setup_rejects_relative_ci_scratch_root(runner):
    # Arrange
    env, _temp, _github_env_path = runner
    env = dict(env, CI_SCRATCH_ROOT="relative/ci")
    # Act
    result = _run("setup", env)
    # Assert
    assert result.returncode == 1


def test_verify_accepts_the_exported_environment(runner):
    # Arrange
    env, _temp, github_env = runner
    _run("setup", env)
    # Act
    result = _run("verify", dict(env, **_github_env(github_env)))
    # Assert
    assert result.returncode == 0, result.stdout + result.stderr


def test_verify_refuses_the_account_home(runner):
    # Arrange
    env, temp, _github_env_path = runner
    env = dict(env, SCITEX_DIR=str(temp / "x"))
    # Act
    result = _run("verify", env)
    # Assert
    assert "is not a job-owned directory" in result.stdout


def test_verify_refuses_scitex_dir_outside_runner_temp(runner):
    # Arrange
    env, temp, _github_env_path = runner
    home = temp / "job-home.test"
    home.mkdir()
    env = dict(env, HOME=str(home), SCITEX_DIR=ACCOUNT_HOME + "/.scitex")
    # Act
    result = _run("verify", env)
    # Assert
    assert "SCITEX_DIR" in result.stdout


def test_hosted_runner_is_left_unchanged(runner):
    # Arrange
    env, _temp, github_env = runner
    env = dict(env, JOB_HOME_RUNNER_ENVIRONMENT="github-hosted")
    # Act
    _run("setup", env)
    # Assert
    assert github_env.read_text() == ""


def test_action_runs_setup_then_verify():
    # Arrange
    steps = yaml.safe_load(ACTION.read_text())["runs"]["steps"]
    # Act
    modes = [step["run"].rsplit(" ", 1)[-1] for step in steps]
    # Assert
    assert modes == ["setup", "verify"]


def test_hub_cli_import_smoke_isolates_home_before_checkout():
    # Arrange
    workflow = ROOT / ".github/workflows/hub-cli-import-smoke.yml"
    steps = yaml.safe_load(workflow.read_text())["jobs"]["cli-import-smoke"]["steps"]
    uses = [step.get("uses", "").split("@")[0] for step in steps]
    # Act
    order = (uses.index(JOB_HOME_ACTION), uses.index("actions/checkout"))
    # Assert
    assert order[0] < order[1]

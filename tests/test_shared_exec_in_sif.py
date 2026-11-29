"""Real-shell checks for the shared SIF driver (scripts/exec-in-sif.sh)."""

import hashlib
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "scripts/exec-in-sif.sh"
ACTION = ROOT / ".github/actions/sif-exec/action.yml"


@pytest.fixture
def host(tmp_path):
    """A fake host: an `apptainer` on PATH that records its argv, a SIF, a runner temp."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    record = tmp_path / "argv"
    fake = bindir / "apptainer"
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{record}"\n')
    fake.chmod(0o755)
    sif = tmp_path / "ci-cpu.sif"
    sif.write_bytes(b"not really a sif")
    temp = tmp_path / "runner-temp"
    temp.mkdir()
    checkout = tmp_path / "checkout"
    (checkout / ".github/ci").mkdir(parents=True)
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin",
        "HOME": str(tmp_path / "home"),
        "RUNNER_TEMP": str(temp),
        "SCITEX_CI_SIF": str(sif),
        "SCITEX_CI_SIF_SHA256": hashlib.sha256(sif.read_bytes()).hexdigest(),
        "SCITEX_CI_APPTAINER": "~/.env-3.11/bin/apptainer",
        "GITHUB_REPOSITORY": "scitex-ai/some-leaf",
    }
    return env, checkout, record, fake


def _run(env, checkout):
    return subprocess.run(
        ["/bin/bash", str(DRIVER), "run-in-sif.sh", "3.12"],
        cwd=checkout,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def test_missing_spartan_shim_falls_back_to_path_apptainer(host):
    # Arrange
    env, checkout, _record, fake = host
    # Act
    result = _run(env, checkout)
    # Assert
    assert f"apptainer={fake} (via PATH)" in result.stdout


def test_executable_shim_is_preferred(host, tmp_path):
    # Arrange
    env, checkout, _record, fake = host
    shim = tmp_path / "home/.env-3.11/bin/apptainer"
    shim.parent.mkdir(parents=True)
    shim.symlink_to(fake)
    # Act
    result = _run(env, checkout)
    # Assert
    assert "(via SCITEX_CI_APPTAINER)" in result.stdout


def test_runs_the_leaf_inner_script_inside_the_sif(host):
    # Arrange
    env, checkout, record, _fake = host
    # Act
    _run(env, checkout)
    argv = record.read_text().splitlines()
    # Assert
    assert argv[-4:] == [
        env["SCITEX_CI_SIF"],
        "bash",
        ".github/ci/run-in-sif.sh",
        "3.12",
    ]


def test_scratch_is_job_owned_under_runner_temp_and_named_for_the_leaf(host):
    # Arrange
    env, checkout, _record, _fake = host
    # Act
    result = _run(env, checkout)
    # Assert
    assert f"job_scratch={env['RUNNER_TEMP']}/some-leaf-sif." in result.stdout


def test_sif_digest_mismatch_refuses_to_run(host):
    # Arrange
    env, checkout, _record, _fake = host
    env = dict(env, SCITEX_CI_SIF_SHA256="0" * 64)
    # Act
    result = _run(env, checkout)
    # Assert
    assert "CI SIF digest mismatch" in result.stdout


def test_no_apptainer_anywhere_is_a_hard_error(host):
    # Arrange
    env, checkout, _record, fake = host
    fake.unlink()
    env = dict(env, PATH="/nonexistent")
    # Act
    result = _run(env, checkout)
    # Assert
    assert result.returncode == 1


def test_action_refuses_an_inner_path_outside_dot_github_ci():
    # Arrange
    run = yaml.safe_load(ACTION.read_text())["runs"]["steps"][0]["run"]
    # Act
    guard = "''|*/*|.*)"
    # Assert
    assert guard in run


def test_action_invokes_the_shared_driver():
    # Arrange
    run = yaml.safe_load(ACTION.read_text())["runs"]["steps"][0]["run"]
    # Act
    target = '"${{ github.action_path }}/../../../scripts/exec-in-sif.sh"'
    # Assert
    assert target in run


def _stage_in_store(env, payload):
    """Put a content-addressed image in the runner store under the fake HOME."""
    digest = hashlib.sha256(payload).hexdigest()
    store = Path(env["HOME"]) / ".scitex/dev/runtime/containers"
    store.mkdir(parents=True, exist_ok=True)
    image = store / f"ci-cpu-sha256-{digest}.sif"
    image.write_bytes(payload)
    return image, digest


def test_absent_configured_sif_resolves_to_the_verified_store_copy(host, tmp_path):
    # Arrange
    env, checkout, record, _fake = host
    image, digest = _stage_in_store(env, b"store image")
    env = dict(
        env,
        SCITEX_CI_SIF=str(tmp_path / "no-such-dir/ci-cpu.sif"),
        SCITEX_CI_SIF_SHA256=digest,
    )
    # Act
    _run(env, checkout)
    argv = record.read_text().splitlines()
    # Assert
    assert argv[-4] == str(image)


def test_unset_configured_sif_resolves_to_the_verified_store_copy(host):
    # Arrange
    env, checkout, record, _fake = host
    image, digest = _stage_in_store(env, b"store image")
    env = dict(env, SCITEX_CI_SIF_SHA256=digest)
    del env["SCITEX_CI_SIF"]
    # Act
    _run(env, checkout)
    argv = record.read_text().splitlines()
    # Assert
    assert argv[-4] == str(image)


def test_mismatched_configured_sif_resolves_to_the_pinned_store_copy(host):
    # Arrange
    env, checkout, record, _fake = host
    image, digest = _stage_in_store(env, b"pinned image")
    env = dict(env, SCITEX_CI_SIF_SHA256=digest)
    # Act
    _run(env, checkout)
    argv = record.read_text().splitlines()
    # Assert
    assert argv[-4] == str(image)


def test_tampered_store_copy_is_refused_and_never_executed(host, tmp_path):
    # Arrange
    env, checkout, record, _fake = host
    digest = hashlib.sha256(b"pinned image").hexdigest()
    store = Path(env["HOME"]) / ".scitex/dev/runtime/containers"
    store.mkdir(parents=True)
    (store / f"ci-cpu-sha256-{digest}.sif").write_bytes(b"tampered bytes")
    env = dict(
        env,
        SCITEX_CI_SIF=str(tmp_path / "missing.sif"),
        SCITEX_CI_SIF_SHA256=digest,
    )
    # Act
    result = _run(env, checkout)
    # Assert
    assert (result.returncode, record.exists()) == (1, False)


def test_unresolved_sif_error_names_every_path_tried(host, tmp_path):
    # Arrange
    env, checkout, _record, _fake = host
    hint = tmp_path / "missing.sif"
    env = dict(env, SCITEX_CI_SIF=str(hint), SCITEX_CI_SIF_SHA256="0" * 64)
    store_copy = (
        Path(env["HOME"]) / f".scitex/dev/runtime/containers/ci-cpu-sha256-{'0' * 64}.sif"
    )
    # Act
    result = _run(env, checkout)
    # Assert
    assert f"{hint} (missing)" in result.stdout and f"{store_copy} (missing)" in result.stdout


def test_malformed_digest_is_refused(host):
    # Arrange
    env, checkout, record, _fake = host
    env = dict(env, SCITEX_CI_SIF_SHA256="../../etc/passwd")
    # Act
    result = _run(env, checkout)
    # Assert
    assert (result.returncode, record.exists()) == (1, False)

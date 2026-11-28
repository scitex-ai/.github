"""Execute pytest-matrix's docker capability routing (scitex-ai/.github#146)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/pytest-matrix.yml"
NODE_BIN = shutil.which("node")
NATIVE = {
    "group": "Organization",
    "labels": ["self-hosted", "Linux", "X64", "scitex-org-cpu"],
}


def _workflow():
    return yaml.safe_load(WORKFLOW.read_text())


def _route(admitted, postgres, tmp_path):
    step = _workflow()["jobs"]["pytest-route"]["steps"][0]
    body = step["run"].split("node <<'NODE'\n", 1)[1].rsplit("\nNODE", 1)[0]
    out = tmp_path / "outputs"
    env = {
        "PATH": "/usr/bin:/bin",
        "GITHUB_OUTPUT": str(out),
        "ADMITTED_RUNS_ON": json.dumps(admitted),
        "NEEDS_DOCKER": "true" if postgres else "false",
    }
    if NODE_BIN is None:
        pytest.skip("node is required to execute the routing script")
    done = subprocess.run(
        [NODE_BIN, "-"],
        input=body,
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(out.read_text().split("=", 1)[1])


def test_postgres_on_native_destination_requires_docker(tmp_path):
    # Arrange
    admitted = NATIVE
    # Act
    routed = _route(admitted, True, tmp_path)
    # Assert
    assert routed == {"group": "Organization", "labels": NATIVE["labels"] + ["docker"]}


def test_without_postgres_native_destination_is_unchanged(tmp_path):
    # Arrange
    admitted = NATIVE
    # Act
    routed = _route(admitted, False, tmp_path)
    # Assert
    assert routed == NATIVE


def test_hosted_destination_is_never_given_a_capability_label(tmp_path):
    # Arrange
    admitted = ["ubuntu-latest"]
    # Act
    routed = _route(admitted, True, tmp_path)
    # Assert
    assert routed == ["ubuntu-latest"]


def test_docker_is_not_duplicated(tmp_path):
    # Arrange
    admitted = {"group": "Organization", "labels": NATIVE["labels"] + ["docker"]}
    # Act
    routed = _route(admitted, True, tmp_path)
    # Assert
    assert routed["labels"].count("docker") == 1


def test_route_job_is_hosted_and_holds_no_authority():
    # Arrange
    job = _workflow()["jobs"]["pytest-route"]
    # Act
    shape = (job["runs-on"], job["permissions"], any("uses" in s for s in job["steps"]))
    # Assert
    assert shape == ("ubuntu-latest", {}, False)


def test_matrix_job_runs_where_the_route_job_points():
    # Arrange
    job = _workflow()["jobs"]["pytest-matrix"]
    # Act
    runs_on = " ".join(str(job["runs-on"]).split())
    # Assert
    assert (
        "fromJSON(needs.pytest-route.outputs.runs_on)" in runs_on,
        job["needs"],
    ) == (True, ["runner-admission", "pytest-route"])

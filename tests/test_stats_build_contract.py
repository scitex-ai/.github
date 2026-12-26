"""Stats builds upload only bytes whose archive identity and installed wheel are proven."""

import json
from pathlib import Path

import pytest
import test_leaf_release_contract as leaf
import yaml

ROOT = Path(__file__).resolve().parents[1]
FACTS = json.loads((ROOT / "tests/fixtures/release-core/stats-native.json").read_text())
OWNER = "scitex-ai/scitex-stats"
STATS_BUILD = "inputs.operation == 'build' && fromJSON(needs.profile.outputs.plan).profile == 'stats'"


@pytest.fixture(scope="module")
def steps():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/leaf-release-sif.yml").read_text()
    )
    return workflow["jobs"]["native"]["steps"]


@pytest.fixture(scope="module")
def proof(steps):
    return next(row for row in steps if "release-identity.py" in row.get("run", ""))


def test_stats_build_selects_only_the_qualified_build_interpreter():
    # Arrange
    operation = "build"
    # Act
    plan = leaf.dispatch(repository=OWNER, operation=operation)["plan"]
    # Assert
    assert plan["versions"] == ["3.12"]


def test_stats_build_keeps_the_registered_closure_runner_and_resource():
    # Arrange
    operation = "build"
    # Act
    plan = leaf.dispatch(repository=OWNER, operation=operation)["plan"]
    # Assert
    assert (
        plan["leafSources"],
        plan["sharedResource"],
        plan["runner"]["labels"][-1],
        plan["timeoutMinutes"],
    ) == (FACTS["leaf_sources"], FACTS["shared_resource"], "scitex-compute-03", 30)


def test_stats_proof_runs_after_build_and_before_cleanup_and_upload(steps, proof):
    # Arrange
    build = next(
        i
        for i, row in enumerate(steps)
        if row.get("run", "").endswith("build-in-sif.sh 3.12")
    )
    cleanup = next(
        i
        for i, row in enumerate(steps)
        if row.get("name") == "Remove only the owned resource bootstrap files"
    )
    upload = next(
        i
        for i, row in enumerate(steps)
        if str(row.get("uses")).split("@")[0] == "actions/upload-artifact"
    )
    # Act
    position = steps.index(proof)
    # Assert
    assert build < position < cleanup < upload


def test_stats_proof_runs_only_for_stats_builds(proof):
    # Arrange
    expected = STATS_BUILD
    # Act
    condition = proof["if"]
    # Assert
    assert condition == expected


def test_stats_proof_writes_probes_then_reverifies_the_same_bytes(proof):
    # Arrange
    tokens = (
        "identity write-proof",
        "probe-wheel-in-sif.sh 3.12",
        "identity verify-proof",
    )
    # Act
    order = [proof["run"].index(token) for token in tokens]
    # Assert
    assert order == sorted(order)


def test_stats_proof_fails_on_the_first_failed_command(proof):
    # Arrange
    body = proof["run"]
    # Act
    first = body.splitlines()[0]
    # Assert
    assert first == "set -euo pipefail"


def test_stats_probe_expects_the_tag_version(proof):
    # Arrange
    body = proof["run"]
    # Act
    present = [
        'version="${RELEASE_TAG#v}"' in body,
        '--expected-version "$version"' in body,
    ]
    # Assert
    assert present == [True, True]


def test_stats_identity_helper_runs_isolated_with_a_clean_environment(proof):
    # Arrange
    body = proof["run"]
    # Act
    present = [
        "/usr/bin/env -i PATH=/usr/bin:/bin" in body,
        "/usr/bin/python3 -I" in body,
    ]
    # Assert
    assert present == [True, True]


def test_stats_probe_receives_the_verified_runtime_and_image(proof):
    # Arrange
    plan = "fromJSON(needs.profile.outputs.plan)"
    # Act
    env = proof["env"]
    # Assert
    assert env == {
        "SCITEX_CI_SIF": "${{ steps.inputs.outputs.sif }}",
        "SCITEX_CI_SIF_SHA256": "${{ " + plan + ".image.sha256 }}",
        "SCITEX_CI_APPTAINER": "${{ steps.inputs.outputs.apptainer }}",
        "SCITEX_CI_APPTAINER_SHA256": "${{ " + plan + ".runtime.sha256 }}",
    }

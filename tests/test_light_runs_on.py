"""Hosted-split experiment wiring: light legs read CI_LIGHT_RUNS_ON before the caller's runs_on.

Card ci-hosted-split-for-public-light-legs-20261129. Revert = delete the org variable.
Light legs: quality-audit, non-postgres pytest-matrix, import-smoke, rtd-sphinx-build,
and the result-only pytest-aggregate gate.
runner-admission itself is byte-frozen and still decides the destination
(tests/test_member_admission.py covers a hosted request staying hosted).
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _admission_runs_on(name):
    workflow = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
    return workflow["jobs"]["runner-admission"]["with"]["runs_on"]


def test_quality_audit_prefers_the_light_variable():
    # Arrange
    name = "quality-audit.yml"
    # Act
    expression = _admission_runs_on(name)
    # Assert
    assert expression == "${{ vars.CI_LIGHT_RUNS_ON || inputs.runs_on }}"


def test_pytest_matrix_moves_only_non_postgres_runs():
    # Arrange
    name = "pytest-matrix.yml"
    # Act
    expression = _admission_runs_on(name)
    # Assert
    assert (
        expression
        == "${{ (!inputs.postgres && vars.CI_LIGHT_RUNS_ON) || inputs.runs_on }}"
    )


def test_import_smoke_prefers_the_light_variable():
    # Arrange
    name = "import-smoke.yml"
    # Act
    expression = _admission_runs_on(name)
    # Assert
    assert expression == "${{ vars.CI_LIGHT_RUNS_ON || inputs.runs_on }}"


def test_rtd_sphinx_build_prefers_the_light_variable():
    # Arrange
    name = "rtd-sphinx-build.yml"
    # Act
    expression = _admission_runs_on(name)
    # Assert
    assert expression == "${{ vars.CI_LIGHT_RUNS_ON || inputs.runs_on }}"


def test_pytest_aggregate_reads_the_light_variable_before_admission():
    # Arrange: the gate reads only needs.pytest-matrix.result.
    workflow = yaml.safe_load((ROOT / ".github/workflows/pytest-matrix.yml").read_text())
    # Act
    runs_on = " ".join(workflow["jobs"]["pytest-aggregate"]["runs-on"].split())
    # Assert
    assert runs_on.endswith(
        "|| fromJSON(vars.CI_LIGHT_RUNS_ON || needs.runner-admission.outputs.runs_on) }}"
    )


def test_pytest_aggregate_keeps_its_native_membership_backstop():
    # Arrange
    workflow = yaml.safe_load((ROOT / ".github/workflows/pytest-matrix.yml").read_text())
    # Act
    first = workflow["jobs"]["pytest-aggregate"]["steps"][0]
    # Assert
    assert first["if"] == (
        "runner.environment == 'self-hosted' && "
        "needs.runner-admission.outputs.native_authorized != 'true'"
    )


def test_pytest_aggregate_checks_out_nothing():
    # Arrange
    workflow = yaml.safe_load((ROOT / ".github/workflows/pytest-matrix.yml").read_text())
    # Act
    uses = [s.get("uses", "") for s in workflow["jobs"]["pytest-aggregate"]["steps"]]
    # Assert
    assert uses == [""] * len(uses)


def test_frozen_or_privileged_workflows_do_not_read_the_light_variable():
    # Arrange
    names = [
        "runner-admission.yml",
        "release-publish.yml",
        "leaf-release-sif.yml",
        "ci-sif-matrix.yml",
    ]
    # Act
    readers = [
        n
        for n in names
        if "CI_LIGHT_RUNS_ON" in (ROOT / ".github/workflows" / n).read_text()
    ]
    # Assert
    assert readers == []

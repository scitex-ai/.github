"""Hosted-split experiment wiring: light legs read CI_LIGHT_RUNS_ON before the caller's runs_on.

Card ci-hosted-split-for-public-light-legs-20261129. Revert = delete the org variable.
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


def test_frozen_or_privileged_workflows_do_not_read_the_light_variable():
    # Arrange
    names = [
        "runner-admission.yml",
        "import-smoke.yml",
        "rtd-sphinx-build.yml",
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

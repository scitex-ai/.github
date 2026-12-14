"""The organization ruleset's required CLA workflow is the single CLA configuration."""

from pathlib import Path

import yaml


_ROOT = Path(__file__).resolve().parents[1]
_REQUIRED = _ROOT / ".github" / "workflows" / "cla-required.yml"
_PIN = "d743699bed7ae67977fc878c95f80e65004f5b73"


def _workflow() -> dict:
    return yaml.safe_load(_REQUIRED.read_text(encoding="utf-8"))


def test_required_workflow_starts_only_on_pull_request_target() -> None:
    # Arrange
    workflow = _workflow()

    # Act
    events = set(workflow[True])

    # Assert
    assert events == {"pull_request_target"}


def test_required_workflow_covers_the_pull_request_lifecycle() -> None:
    # Arrange
    workflow = _workflow()

    # Act
    types = set(workflow[True]["pull_request_target"]["types"])

    # Assert
    assert types == {"opened", "reopened", "synchronize", "edited", "closed"}


def test_required_workflow_has_a_single_caller_job() -> None:
    # Arrange
    workflow = _workflow()

    # Act
    jobs = list(workflow["jobs"])

    # Assert
    assert jobs == ["call"]


def test_required_workflow_calls_the_pinned_ledger_workflow() -> None:
    # Arrange
    workflow = _workflow()

    # Act
    uses = workflow["jobs"]["call"]["uses"]

    # Assert
    assert uses == f"scitex-ai/.github/.github/workflows/cla.yml@{_PIN}"


def test_required_workflow_signs_with_the_ledger_app() -> None:
    # Arrange
    workflow = _workflow()

    # Act
    app_id = workflow["jobs"]["call"]["with"]["ledger_app_id"]

    # Assert
    assert app_id == "6165505"


def test_required_workflow_links_the_cla_on_the_receiving_default_branch() -> None:
    # Arrange
    workflow = _workflow()

    # Act
    branch = workflow["jobs"]["call"]["with"]["default_branch"]

    # Assert
    assert branch == "${{ github.event.repository.default_branch }}"


def test_required_workflow_maps_only_the_ledger_app_key() -> None:
    # Arrange
    workflow = _workflow()

    # Act
    secrets = workflow["jobs"]["call"]["secrets"]

    # Assert
    assert secrets == {
        "CLA_LEDGER_APP_PRIVATE_KEY": "${{ secrets.CLA_LEDGER_APP_PRIVATE_KEY }}"
    }

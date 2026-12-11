"""The reusable CLA workflow keeps one organization-wide signature ledger."""

from pathlib import Path

import yaml


_ROOT = Path(__file__).resolve().parents[1]
_WORKFLOW = _ROOT / ".github" / "workflows" / "cla.yml"


def _workflow() -> dict:
    return yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))


def _cla_step() -> dict:
    steps = _workflow()["jobs"]["CLAssistant"]["steps"]
    return next(step for step in steps if step.get("name") == "CLA Assistant")


def test_cla_signatures_are_stored_in_the_org_repository() -> None:
    inputs = _cla_step()["with"]

    assert inputs["remote-organization-name"] == "scitex-ai"
    assert inputs["remote-repository-name"] == ".github"
    assert inputs["branch"] == "cla"
    assert inputs["path-to-signatures"] == "signatures/cla.json"


def test_cla_document_stays_in_the_calling_repository() -> None:
    document = _cla_step()["with"]["path-to-document"]

    assert "${{ github.repository }}" in document
    assert "${{ inputs.default_branch }}" in document


def test_outsider_triggerable_cla_jobs_keep_hosted_default_and_no_checkout() -> None:
    workflow = _workflow()
    assert workflow[True]["workflow_call"]["inputs"]["runs_on"]["default"] == (
        '["ubuntu-latest"]'
    )

    for job in workflow["jobs"].values():
        if "uses" in job:
            assert job["uses"] == "./.github/workflows/runner-admission.yml"
            continue
        assert job["runs-on"] == "${{ fromJSON(needs.runner-admission.outputs.runs_on) }}"
        assert "runner-admission" in job["needs"]
        assert all("actions/checkout" not in str(step.get("uses", "")) for step in job["steps"])


def test_ledger_app_token_is_scoped_to_the_signature_repository() -> None:
    steps = _workflow()["jobs"]["CLAssistant"]["steps"]
    gate = next(step for step in steps if step.get("name") == "Check signature ledger authentication")
    mint = next(step for step in steps if step.get("id") == "ledger-token")
    assert steps.index(gate) < steps.index(mint) < steps.index(_cla_step())
    assert '"$RUNNER_ENVIRONMENT" != github-hosted' in gate["run"]
    assert mint["if"] == "${{ inputs.ledger_app_id != '' }}"
    assert set(mint["with"]) == {
        "app-id", "private-key", "owner", "repositories", "permission-contents"
    }
    assert mint["with"]["owner"] == "scitex-ai"
    assert mint["with"]["repositories"] == ".github"
    assert mint["with"]["permission-contents"] == "write"
    assert _cla_step()["env"]["PERSONAL_ACCESS_TOKEN"] == (
        "${{ inputs.ledger_app_id == '' && secrets.GH_PERSONAL_ACCESS_TOKEN "
        "|| steps.ledger-token.outputs.token }}"
    )

"""The CLA step pins the fork commit that skips the re-run lookup outside issue_comment.

A run started by the organization ruleset has no workflow file in the receiving
repository, so the upstream action's "re-run the last failed check" lookup failed
the check on every pull request. The pinned fork commit runs that lookup only
after a signing comment.
"""

from pathlib import Path

import yaml

_ROOT = Path(__file__).resolve().parents[1]
_WORKFLOW = _ROOT / ".github" / "workflows" / "cla.yml"
_ACTION = "scitex-ai/github-action@80baae97ea5ef9b00f9e26f82d1c933aec53a0d3"


def test_cla_step_pins_the_rerun_guarded_action() -> None:
    # Arrange
    steps = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))["jobs"][
        "CLAssistant"
    ]["steps"]

    # Act
    uses = next(step["uses"] for step in steps if step.get("name") == "CLA Assistant")

    # Assert
    assert uses == _ACTION

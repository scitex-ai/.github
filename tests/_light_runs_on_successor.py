"""Revert the CI_LIGHT_RUNS_ON successor so byte- and shape-pinned tests keep
checking everything else against the source they captured.

Card ci-hosted-split-for-public-light-legs-20261129. The successor changes
exactly one thing in import-smoke.yml and rtd-sphinx-build.yml: the
runner-admission request reads the org variable before the caller's runs_on,
with a comment block naming the card. Reverting those, and nothing else, must
give back the captured bytes; any other drift still fails the pinned tests.
"""

import re

LIGHT_REQUEST = "${{ vars.CI_LIGHT_RUNS_ON || inputs.runs_on }}"
CALLER_REQUEST = "${{ inputs.runs_on }}"
_COMMENT = re.compile(
    r"(?m)^  # HOSTED-SPLIT \(card [^\n]*\n(?:  # [^\n]*\n)*(?=  runner-admission:\n)"
)


def revert_light_text(text):
    """The captured workflow text: comment block removed, request restored."""
    if (
        text.count(f"runs_on: {LIGHT_REQUEST}\n") != 1
        or len(_COMMENT.findall(text)) != 1
    ):
        raise AssertionError("light successor not found exactly once")
    return _COMMENT.sub("", text).replace(
        f"runs_on: {LIGHT_REQUEST}\n", f"runs_on: {CALLER_REQUEST}\n"
    )


def revert_light_admission(workflow):
    """The parsed workflow with the admission request restored (in place)."""
    admission = workflow["jobs"]["runner-admission"]["with"]
    if admission["runs_on"] != LIGHT_REQUEST:
        raise AssertionError(f"unexpected admission request {admission['runs_on']!r}")
    admission["runs_on"] = CALLER_REQUEST
    return workflow

"""Revert the commit-pin successor, and nothing else.

The successor names every action by its commit instead of a tag or a branch
(test_actions_by_commit.py). Tests that compare a whole workflow with the source
they captured revert exactly the names below; any other drift, another commit
included, still fails them. A name that was pinned before carries another note
behind its commit and stays as it is.
"""

import re

OWN = "65e5a18cd5551c7d83f07db260d4998ca9c59012"
CODEQL = "bd1677e6543e453c6fa94c1e3b3227af5a7d69d6"
CAPTURED = {
    "actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4.4.0": "v4",
    "actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09 # v5.1.0": "v5",
    "actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093 # v4.3.0": "v4",
    "actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020 # v4.4.0": "v4",
    "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5.6.0": "v5",
    "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4.6.2": "v4",
    "astral-sh/setup-uv@37802adc94f370d6bfd71619e3f0bf239e1f3b78 # v7.6.0": "v7",
    "astral-sh/setup-uv@caf0cab7a618c569241d31dcd442f54681755d39 # v3": "v3",
    "codecov/codecov-action@0fb7174895f61a3b6b78fc075e0cd60383518dac # v5.5.5": "v5",
    f"github/codeql-action/analyze@{CODEQL} # v3.39.6": "v3",
    f"github/codeql-action/autobuild@{CODEQL} # v3.39.6": "v3",
    f"github/codeql-action/init@{CODEQL} # v3.39.6": "v3",
    f"scitex-ai/.github/.github/actions/job-home@{OWN} # main of 26 Dec 2026": "main",
    f"scitex-ai/.github/.github/actions/release-script-values@{OWN} # main of 26 Dec 2026": "main",
    "softprops/action-gh-release@3bb12739c298aeb8a4eeaf626c5b8d85266b0e65 # v2.6.2": "v2",
}
_PIN = re.compile(r"(?m)(?<=uses: )([^@\s]+)@([0-9a-f]{40} # [^\n]+)$")


def revert_commit_pins(text):
    """The workflow text with the captured tag or branch behind each action."""

    def captured(match):
        name, pin = match.groups()
        known = CAPTURED.get(f"{name}@{pin}")
        return match.group(0) if known is None else f"{name}@{known}"

    return _PIN.sub(captured, text)

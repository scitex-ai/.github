"""Every action a shared workflow uses is named by its commit.

A tag such as `v4` can be moved by whoever holds the action's repository, and
these workflows publish our packages. Calls inside this repository
(`./.github/...`) run the commit that is running already.
"""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FILES = sorted(ROOT.glob(".github/**/*.y*ml"))
COMMIT = re.compile(r"[^@\s]+@[0-9a-f]{40}")


def _uses(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "uses" and isinstance(value, str):
                yield value
            else:
                yield from _uses(value)
    elif isinstance(node, list):
        for item in node:
            yield from _uses(item)


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_every_action_is_named_by_its_commit(path):
    # Arrange
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    # Act
    loose = [
        value
        for value in _uses(document)
        if not value.startswith("./") and not COMMIT.fullmatch(value)
    ]
    # Assert
    assert loose == []

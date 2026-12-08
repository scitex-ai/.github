"""Scope decisions for the CI configuration inventory."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit-actions-variable-scopes.py"
SPEC = importlib.util.spec_from_file_location("actions_variable_scopes", SCRIPT)
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


@pytest.mark.parametrize(
    ("visibility", "private", "targets", "expected"),
    [
        ("all", False, None, True),
        ("private", False, None, False),
        ("private", True, None, True),
        ("selected", False, {39}, True),
        ("selected", False, {12}, False),
        ("selected", False, None, None),
    ],
)
def test_organization_visibility_is_explicit(visibility, private, targets, expected):
    variable = {"visibility": visibility}
    repository = {"private": private, "id": 39}
    assert AUDIT.is_visible(variable, repository, targets) is expected


@pytest.mark.parametrize(
    ("repository", "visible", "expected"),
    [
        ({"value": "shared"}, True, "redundant repository override"),
        ({"value": "different"}, True, "different repository override"),
        ({"value": "different"}, False, "repository only"),
        ({"value": "different"}, None, "repository; organization unknown"),
        (None, True, "organization"),
        (None, None, "organization unknown"),
    ],
)
def test_override_report_compares_values_without_exposing_them(repository, visible, expected):
    assert AUDIT.compare_scope(repository, {"value": "shared"}, visible) == expected

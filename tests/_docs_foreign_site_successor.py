"""Revert the foreign-site successor of rtd-sphinx-build.yml, and nothing else.

The successor changes one command of the build step: it keeps Sphinx's warnings
in a file and accepts the finished build when the only warning is an inventory
that could not be fetched (behaviour: test_rtd_foreign_site.py). Reverting it
must give back the captured step; any other drift still fails the pinned tests.
"""

FIRST = "WARNINGS=$(mktemp)\n"
LAST = '[ "$rc" = 0 ] || exit "$rc"\n'
BUILD = (
    '.venv/bin/sphinx-build $SPHINX_OPTS -b html "$CONFDIR" "$CONFDIR/_build/html"\n'
)


def revert_foreign_site(workflow):
    """The parsed workflow with the captured build command restored (in place)."""
    steps = workflow["jobs"]["docs-sphinx"]["steps"]
    (build,) = [step for step in steps if step.get("id") == "build"]
    before, rest = build["run"].split(FIRST)
    _, after = rest.split(LAST)
    build["run"] = before + BUILD + after
    return workflow

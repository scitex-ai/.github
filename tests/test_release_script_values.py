"""scripts/check_release_script_values.py on real files, read through file URLs."""

import hashlib
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_release_script_values import calls, expected_values  # noqa: E402

WORKFLOWS = ROOT / ".github/workflows"
COMMIT = "a" * 40
LEAF = ".github/workflows/leaf-release-sif.yml"
RELEASE = ".github/workflows/pypi-publish-and-github-release-on-tag.yml"
IDENTITY = ".github/ci/release-identity.py"
LEAF_PACKAGES = ["writer", "io", "scholar", "browser", "stats"]
MATRIX_PACKAGES = ["dev", "agent-container"]


def _call(workflow, ref=COMMIT):
    return (
        "jobs:\n  build:\n"
        f"    uses: scitex-ai/.github/.github/workflows/{workflow}@{ref} # shared\n"
    )


@pytest.fixture
def package(tmp_path):
    """A writer checkout whose scripts equal the table of a shared commit.

    The shared file is this repository's own, with each value replaced by the
    value of a small script written here.
    """
    checkout, shared = tmp_path / "checkout", tmp_path / "shared"
    text = (ROOT / LEAF).read_text()
    for path, value in expected_values(text, "scitex-ai/scitex-writer")[1].items():
        script = checkout / path
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(f"# {path}\n")
        text = text.replace(value, hashlib.sha256(script.read_bytes()).hexdigest())
    workflows = shared / COMMIT / ".github/workflows"
    workflows.mkdir(parents=True)
    (workflows / "leaf-release-sif.yml").write_text(text)
    for name in ("writer-release-sif.yml", "runner-admission.yml"):
        (workflows / name).write_bytes((WORKFLOWS / name).read_bytes())
    release = checkout / RELEASE
    release.parent.mkdir(parents=True)
    release.write_text(_call("writer-release-sif.yml"))
    return checkout, shared


def _run(package, repository="scitex-ai/scitex-writer"):
    checkout, shared = package
    return subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts/check_release_script_values.py"),
            str(checkout),
            "--repository",
            repository,
            "--source",
            shared.as_uri(),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _edit_table(package, old, new):
    path = package[1] / COMMIT / LEAF
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def test_equal_scripts_pass(package):
    # Arrange
    summary = "7 of 7 scripts equal"
    # Act
    result = _run(package)
    # Assert
    assert (result.returncode, summary in result.stdout) == (0, True), result.stdout


def test_one_changed_script_is_named_with_both_values(package):
    # Arrange
    script = package[0] / IDENTITY
    expected = hashlib.sha256(script.read_bytes()).hexdigest()
    script.write_text("# changed\n")
    found = hashlib.sha256(script.read_bytes()).hexdigest()
    # Act
    result = _run(package)
    # Assert
    assert (
        result.returncode,
        re.findall(r"DIFFERENT (\S+): found (\w+), expected (\w+)", result.stdout),
    ) == (1, [(IDENTITY, found, expected)])


def test_missing_script_is_a_difference(package):
    # Arrange
    (package[0] / IDENTITY).unlink()
    # Act
    result = _run(package)
    # Assert
    assert (
        result.returncode,
        f"DIFFERENT {IDENTITY}: found none (the file is missing)" in result.stdout,
    ) == (1, True)


def test_link_with_equal_content_is_a_difference(package):
    # Arrange: the release refuses links, so equal content is not enough.
    script = package[0] / IDENTITY
    script.rename(script.with_name("real.py"))
    script.symlink_to("real.py")
    # Act
    result = _run(package)
    # Assert
    assert (result.returncode, "it is a link" in result.stdout) == (1, True)


def test_unregistered_package_passes_with_a_clear_line(package):
    # Arrange
    repository = "scitex-ai/scitex-other"
    # Act
    result = _run(package, repository)
    # Assert
    assert (
        result.returncode,
        f"{repository} is not registered in {LEAF}" in result.stdout,
    ) == (0, True)


def test_release_without_a_shared_table_passes_with_a_clear_line(package):
    # Arrange
    (package[0] / RELEASE).write_text(_call("runner-admission.yml"))
    # Act
    result = _run(package)
    # Assert
    assert (result.returncode, "nothing to compare" in result.stdout) == (0, True)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("const LEAF_SOURCES = Object.freeze({", "const LEAF_SOURCES = ({"),
        (f'"{IDENTITY}": "', f'"{IDENTITY}": f() + "'),
        ("return writerPlan(repository, ...args)", "return other(repository)"),
        ("// BEGIN WRITER_RELEASE_CONTRACT", "// BEGIN SOMETHING_ELSE"),
    ],
    ids=["constant", "expression", "dispatch", "marker"],
)
def test_unreadable_table_is_not_a_pass(package, old, new):
    # Arrange
    _edit_table(package, old, new)
    # Act
    result = _run(package)
    # Assert
    assert (result.returncode, "COULD NOT CHECK: " in result.stdout) == (2, True)


def test_unknown_commit_is_not_a_pass(package):
    # Arrange
    missing = "b" * 40
    (package[0] / RELEASE).write_text(_call("leaf-release-sif.yml", missing))
    # Act
    result = _run(package)
    # Assert
    assert (
        result.returncode,
        f"{LEAF} at {missing} was not found" in result.stdout,
    ) == (2, True)


def test_missing_release_workflow_is_not_a_pass(package):
    # Arrange
    (package[0] / RELEASE).unlink()
    # Act
    result = _run(package)
    # Assert
    assert (result.returncode, "COULD NOT CHECK: " in result.stdout) == (2, True)


def test_call_in_an_unknown_form_is_not_a_pass(package):
    # Arrange
    call = "{uses: scitex-ai/.github/.github/workflows/leaf-release-sif.yml@main}"
    (package[0] / RELEASE).write_text(f"jobs:\n  build: {call}\n")
    # Act
    result = _run(package)
    # Assert
    assert (result.returncode, "was not understood" in result.stdout) == (2, True)


def test_a_call_named_only_in_script_text_is_not_a_call(package):
    # Arrange: pytest-matrix.yml prints such a line in an error message.
    text = '      - run: echo "uses: scitex-ai/.github/.github/workflows/x.yml@main"\n'
    release = package[0] / RELEASE
    release.write_text(release.read_text() + text)
    # Act
    result = _run(package)
    # Assert
    assert (result.returncode, "7 of 7 scripts equal" in result.stdout) == (0, True)


def test_calls_in_every_shared_workflow_are_understood():
    # Arrange
    files = sorted(WORKFLOWS.glob("*.yml"))
    # Act
    found = {
        p.name: {
            f"scitex-ai/.github/{path}@{ref}" if ref else f"./{path}"
            for path, ref in calls(p.read_text(), p.name)
        }
        for p in files
    }
    # Assert
    assert found == {
        p.name: {
            job["uses"]
            for job in yaml.safe_load(p.read_text())["jobs"].values()
            if "uses" in job
        }
        for p in files
    }


@pytest.mark.parametrize("package_id", LEAF_PACKAGES)
def test_real_leaf_tables_are_read_completely(package_id):
    # Arrange: the names the plan step itself requires for this package.
    text = (ROOT / LEAF).read_text()
    names = text.split("const sourceNames = profile === 'writer'", 1)[1]
    names = names.split("requireContract(", 1)[0]
    lists = re.findall(r"(?:profile === '(\w+)' )?[?:] \[(.*?)\]", names, re.DOTALL)
    required = {
        key or default: set(re.findall(r"""['"](\.github/[^'"]+)['"]""", body))
        for (key, body), default in zip(
            lists, ["writer", "", "", "", "scholar"], strict=True
        )
    }
    # Act
    _, table = expected_values(text, f"scitex-ai/scitex-{package_id}")
    # Assert
    assert set(table) == required[package_id]


@pytest.mark.parametrize(
    ("package_id", "count"), list(zip(MATRIX_PACKAGES, [7, 4], strict=True))
)
def test_real_matrix_tables_are_read_completely(package_id, count):
    # Arrange
    text = (WORKFLOWS / "ci-sif-matrix.yml").read_text()
    # Act
    _, table = expected_values(text, f"scitex-ai/scitex-{package_id}")
    # Assert
    assert len(table) == count


def test_only_the_known_workflows_hold_a_table():
    # Arrange: a new or unreadable table raises, or changes this list.
    files = sorted(WORKFLOWS.glob("*.yml"))
    # Act
    found = [p.name for p in files if expected_values(p.read_text(), "a/b")[0]]
    # Assert
    assert found == ["ci-sif-matrix.yml", "leaf-release-sif.yml"]


def test_every_registered_package_is_covered_here():
    # Arrange
    leaf = (ROOT / LEAF).read_text()
    matrix = (WORKFLOWS / "ci-sif-matrix.yml").read_text()
    # Act
    registered = re.findall(r"if \(repository === 'scitex-ai/scitex-([^']+)'", leaf)
    registered += re.findall(r"^ *'scitex-ai/scitex-([^']+)': \{", matrix, re.M)
    # Assert
    assert registered == LEAF_PACKAGES + MATRIX_PACKAGES


def test_workflow_is_hosted_by_default_and_reads_only():
    # Arrange
    workflow = yaml.safe_load((WORKFLOWS / "release-script-values.yml").read_text())
    # Act
    default = workflow[True]["workflow_call"]["inputs"]["runs_on"]["default"]
    # Assert
    assert (default, workflow["permissions"], "secrets" in str(workflow)) == (
        '["ubuntu-latest"]',
        {"contents": "read"},
        False,
    )


def test_action_command_runs_the_script(package):
    # Arrange: run the action's own command as the runner would.
    action = ROOT / ".github/actions/release-script-values/action.yml"
    command = yaml.safe_load(action.read_text())["runs"]["steps"][0]["run"]
    command = command.replace("${{ github.action_path }}", str(action.parent))
    (package[0] / RELEASE).write_text("jobs: {}\n")
    environment = {
        "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin",
        "GITHUB_WORKSPACE": str(package[0]),
        "GITHUB_REPOSITORY": "scitex-ai/scitex-writer",
    }
    # Act
    result = subprocess.run(
        ["/bin/bash", "-e", "-c", command],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    # Assert
    assert (result.returncode, "nothing to compare" in result.stdout) == (0, True)

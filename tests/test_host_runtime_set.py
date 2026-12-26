"""Dev and Writer run on a qualified host set: each host keeps its own runtime.

compute-01 runs Apptainer 1.5.5 and compute-04 runs Apptainer 1.5.3. Each
host's entry must be the binary its committed receipt measured, the routing
label must reach only that host set, and the native job must bind the entry
for the host it landed on (or refuse) before the unchanged file gate runs.
"""

import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

from _commit_pins_successor import revert_commit_pins
import _host_set_successor as successor
import pytest
import test_leaf_release_contract as leaf
import yaml

ROOT = Path(__file__).resolve().parents[1]
QUALIFICATIONS = ROOT / "docs/qualifications"
RECEIPTS = {
    "dev": {
        "scitex-compute-01": QUALIFICATIONS
        / "dev-apptainer-1.5.5-compute-01-20261203.json",
        "scitex-compute-04": QUALIFICATIONS
        / "dev-apptainer-1.5.3-compute-04-20261203.json",
    },
    "writer": {
        "scitex-compute-01": QUALIFICATIONS
        / "writer-apptainer-1.5.5-compute-01-20261203.json",
        "scitex-compute-04": QUALIFICATIONS
        / "writer-apptainer-1.5.3-compute-04-20261203.json",
    },
}
LABEL = "scitex-sif-dev-writer"
SPEC = importlib.util.spec_from_file_location(
    "sif_host_set_contract", ROOT / "tests/test_sif_matrix_contract.py"
)
SIF = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SIF)


def _plan(profile):
    if profile == "dev":
        return SIF.contract("plan", suite="dev-release", event="workflow_dispatch")[
            "value"
        ]
    return leaf.dispatch(repository="scitex-ai/scitex-writer", tag="v2.49.0")["plan"]


def _select_blocks():
    found = []
    for name in ("leaf-release-sif.yml", "ci-sif-matrix.yml"):
        active = None
        for line in (ROOT / ".github/workflows" / name).read_text().splitlines():
            if line.strip() == "// BEGIN HOST_RUNTIME_SELECT":
                active = []
            elif line.strip() == "// END HOST_RUNTIME_SELECT":
                found.append("\n".join(active))
                active = None
            elif active is not None:
                active.append(line[12:])
    return found


def _host_plan(plan, host):
    code = (
        _select_blocks()[0]
        + """
const x = JSON.parse(process.argv[1]);
try { console.log(JSON.stringify({ok: true, plan: hostPlan(x.plan, x.host)})); }
catch (e) { console.log(JSON.stringify({ok: false, reason: e.message})); }
"""
    )
    result = subprocess.run(
        ["node", "-e", code, json.dumps({"plan": plan, "host": host})],
        capture_output=True,
        text=True,
        check=True,
        timeout=5,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin"},
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize("profile", ["dev", "writer"])
def test_host_set_is_exactly_the_receipted_hosts(profile):
    # Arrange
    receipts = RECEIPTS[profile]
    # Act
    runtimes = _plan(profile)["runtimes"]
    # Assert
    assert (
        sorted(runtimes)
        == sorted(receipts)
        == sorted(json.loads(path.read_text())["host"] for path in receipts.values())
    )


@pytest.mark.parametrize("profile", ["dev", "writer"])
@pytest.mark.parametrize("host", ["scitex-compute-01", "scitex-compute-04"])
def test_each_host_runtime_is_the_binary_its_receipt_measured(profile, host):
    # Arrange
    path = RECEIPTS[profile][host]
    receipt = json.loads(path.read_text())
    # Act
    runtime = _plan(profile)["runtimes"][host]
    # Assert
    assert (
        runtime["path"],
        runtime["sha256"],
        runtime["bytes"],
        runtime["qualification_sha256"],
    ) == (
        receipt["runtime"]["path"],
        receipt["runtime"]["sha256"],
        receipt["runtime"]["bytes"],
        hashlib.sha256(path.read_bytes()).hexdigest(),
    )


@pytest.mark.parametrize("profile", ["dev", "writer"])
def test_compute_04_receipt_records_passing_suites_and_build_on_the_registered_inputs(
    profile,
):
    # Arrange
    receipt = json.loads(RECEIPTS[profile]["scitex-compute-04"].read_text())
    plan = _plan(profile)
    # Act
    outcomes = [
        (row["python"], row["returncode"]) for row in receipt["test"]["versions"]
    ]
    # Four scripts changed after the measurement; only these exact pairs may differ.
    measured = {row["new"]: row["measured"] for row in successor.WRITER_SCRIPTS}
    registered = {
        name: measured.get(plan["leafSources"][name], plan["leafSources"][name])
        for name in receipt["leaf_sources"]
    }
    # Assert
    assert (
        outcomes,
        receipt["build"]["returncode"],
        receipt["build"]["wheel_import_check_passed"],
        receipt["image"]["sha256"],
        receipt["leaf_sources"],
    ) == (
        [("3.11", 0), ("3.12", 0), ("3.13", 0)],
        0,
        True,
        plan["image"]["sha256"],
        registered,
    )


def test_dev_compute_04_receipt_verified_postgres_on_every_version():
    # Arrange
    receipt = json.loads(RECEIPTS["dev"]["scitex-compute-04"].read_text())
    # Act
    readiness = [row["postgres_readiness"] for row in receipt["test"]["versions"]]
    # Assert
    assert readiness == [True, True, True]


def test_registration_runtime_stays_the_compute_01_entry():
    # Arrange
    plans = {profile: _plan(profile) for profile in ("dev", "writer")}
    # Act
    pairs = [
        (plan["runtime"], plan["runtimes"]["scitex-compute-01"])
        for plan in plans.values()
    ]
    # Assert
    assert all(first == second for first, second in pairs)


def test_writer_routes_only_to_the_host_set_label():
    # Arrange
    # Act
    runner = _plan("writer")["runner"]
    # Assert
    assert runner == {
        "group": "Organization",
        "labels": ["self-hosted", "Linux", "X64", "scitex-org-cpu", LABEL],
    }


def test_admission_knows_the_host_set_label():
    # Arrange
    source = (ROOT / ".github/workflows/runner-admission.yml").read_text()
    # Act
    known = source.split("const known = new Set([", 1)[1].split("]);", 1)[0]
    # Assert
    assert f"'{LABEL}'" in known


def test_sac_plan_has_no_host_set():
    # Arrange
    # Act
    plan = SIF.contract("plan", repository=SIF.SAC, event="push")["value"]
    # Assert
    assert "runtimes" not in plan


def test_select_step_is_one_shared_function_in_every_native_job():
    # Arrange
    # Act
    found = _select_blocks()
    # Assert
    assert len(found) == 3 and len(set(found)) == 1


@pytest.mark.parametrize("host", ["scitex-compute-01", "scitex-compute-04"])
def test_select_binds_the_landing_hosts_runtime(host):
    # Arrange
    plan = _plan("writer")
    # Act
    result = _host_plan(plan, host)
    # Assert
    assert (result["ok"], result["plan"]["runtime"]) == (True, plan["runtimes"][host])


@pytest.mark.parametrize(
    "host", ["scitex-compute-02", "scitex-compute-03", "unknown-host"]
)
def test_select_refuses_a_host_outside_the_set(host):
    # Arrange
    plan = _plan("dev")
    # Act
    result = _host_plan(plan, host)
    # Assert
    assert (result["ok"], result["reason"]) == (
        False,
        "runtime-host-unqualified: " + host,
    )


def test_select_passes_single_host_plans_through_unchanged():
    # Arrange
    plan = leaf.dispatch()["plan"]
    # Act
    result = _host_plan(plan, "scitex-compute-03")
    # Assert
    assert result == {"ok": True, "plan": plan}


DRIVERS = {
    "native": [
        "Run the registered complete leaf suite",
        "Build and verify the retained whole wheel and sdist",
    ],
    "test-dev": ["Run the genuine full leaf SIF suite"],
    "build-dev-release": ["Build the complete wheel and sdist in the qualified SIF"],
}


@pytest.mark.parametrize(
    "workflow,jobs",
    [
        ("leaf-release-sif.yml", ["native"]),
        ("ci-sif-matrix.yml", ["test-dev", "build-dev-release"]),
    ],
)
def test_file_gate_and_drivers_consume_the_host_selected_plan(workflow, jobs):
    # Arrange
    data = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())
    # Act
    rows = []
    for job in jobs:
        steps = data["jobs"][job]["steps"]
        names = [step.get("name") for step in steps]
        select = names.index("Select this host's qualified runtime")
        gate = next(i for i, step in enumerate(steps) if step.get("id") == "inputs")
        shas = [
            steps[names.index(name)]["env"]["SCITEX_CI_APPTAINER_SHA256"]
            for name in DRIVERS[job]
        ]
        rows.append((select < gate, steps[gate]["env"]["PLAN"], set(shas)))
    # Assert
    assert rows == [
        (
            True,
            "${{ steps.host.outputs.plan }}",
            {"${{ fromJSON(steps.host.outputs.plan).runtime.sha256 }}"},
        )
    ] * len(jobs)


@pytest.mark.parametrize(
    "profile,bad",
    [
        ("writer", {}),
        ("writer", {"compute-04": None}),
    ],
)
def test_writer_refuses_an_invalid_host_set(profile, bad):
    # Arrange
    code = (
        leaf.writer.blocks("WRITER_RELEASE_CONTRACT")[0]
        + """
const bad = JSON.parse(process.argv[1]);
try { writerPlan('scitex-ai/scitex-writer', 'workflow_dispatch', true, 'test', 'a'.repeat(40), 'v2.49.0', REGISTRATION, bad); console.log('accepted'); }
catch (e) { console.log(e.message); }
"""
    )
    # Act
    result = subprocess.run(
        ["node", "-e", code, json.dumps(bad)],
        capture_output=True,
        text=True,
        check=True,
        timeout=5,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin"},
    )
    # Assert
    assert result.stdout.strip() == profile + "-host-set-unqualified"


@pytest.mark.parametrize("name,revert", [
    ("ci-sif-matrix.yml", successor.revert_ci_sif_matrix),
    ("leaf-release-sif.yml", successor.revert_leaf_release_sif),
    ("runner-admission.yml", successor.revert_runner_admission),
])
def test_successor_reverts_to_the_exact_pre_host_set_workflow(name, revert):
    # Arrange
    current = revert_commit_pins((ROOT / ".github/workflows" / name).read_text())
    # Act
    original = revert(current)
    # Assert
    assert hashlib.sha256(original.encode()).hexdigest() == successor.BEFORE_SHA256[name]

"""Exact reversal of the Dev/Writer host-set successor (compute-01 + compute-04).

Byte-pinned tests in this suite recover reviewed workflow bytes by undoing each
registered successor. This module undoes this one: removing the host-set
registration, the plan's `runtimes`, the "Select this host's qualified runtime"
step and its two consumers restores the pre-successor workflow bytes exactly
(asserted in test_host_runtime_set.py).
"""

LABEL = "scitex-sif-dev-writer"
BEFORE_SHA256 = {
    "ci-sif-matrix.yml": "e90582c44c5743bab0d9f84c5e7a5c8aceddac5ca3fde2c90718a25a89f30998",
    "leaf-release-sif.yml": "b37cee3692441ecdf5c526b8eeabeefc05ed7d100337fdcbce490920417ff083",
    "runner-admission.yml": "2d40786087ceda056cfd264b4f7b3342a02262b308a9fc7536bc4b935615d707",
}

SELECT_STEP = """      - name: Select this host's qualified runtime
        # A host-set registration (plan.runtimes) pins one measured runtime per
        # host. Bind the entry for the host this job landed on, or refuse; the
        # unchanged file gate below then verifies that exact binary. Plans
        # without runtimes pass through unchanged.
        uses: actions/github-script@f28e40c7f34bde8b3046d885e986cb6290c5673b # v7
        id: host
        env:
          PLAN: ${{ needs.profile.outputs.plan }}
        with:
          script: |
            // BEGIN HOST_RUNTIME_SELECT
            function hostPlan(plan, host) {
              if (!Object.hasOwn(plan, 'runtimes')) return plan;
              if (!plan.runtimes || typeof plan.runtimes !== 'object' || !Object.hasOwn(plan.runtimes, host)) {
                throw new Error('runtime-host-unqualified: ' + host);
              }
              return {...plan, runtime: plan.runtimes[host]};
            }
            // END HOST_RUNTIME_SELECT
            core.setOutput('plan', JSON.stringify(hostPlan(JSON.parse(process.env.PLAN), require('os').hostname())));
"""
GATE_PLAN = (
    "          PLAN: ${{ steps.host.outputs.plan }}\n",
    "          PLAN: ${{ needs.profile.outputs.plan }}\n",
)
DRIVER_SHA = (
    "SCITEX_CI_APPTAINER_SHA256: ${{ fromJSON(steps.host.outputs.plan).runtime.sha256 }}",
    "SCITEX_CI_APPTAINER_SHA256: ${{ fromJSON(needs.profile.outputs.plan).runtime.sha256 }}",
)

DEV_HOST_SET = """                // Host set: compute-04 runs Apptainer 1.5.3 and is qualified with it
                // (docs/qualifications/dev-apptainer-1.5.3-compute-04-20261203.json).
                // The native job binds the entry for its own host before the file
                // gate; the caller scopes runners to label scitex-sif-dev-writer.
                nativeHostRuntimes: {
                  'scitex-compute-01': {
                    path: '/usr/bin/apptainer',
                    sha256: '5dc04ef6490f8349a3b5db2a07a3447ac492320078e14b11eace14caa3230aba',
                    bytes: 47822320,
                    qualification_sha256: '87c7493cbc97c8c4f44d1483e4433983026dfa865631aa17d9846338dee63e30',
                    user_namespace: true, sif_mount: true, hosted_delivery_sha256: null,
                  },
                  'scitex-compute-04': {
                    path: '/usr/bin/apptainer',
                    sha256: '7bdb501fdddbb7264b4e4d6038e0ec27201f63e217519e5f7f0db950c9285ddd',
                    bytes: 48096048,
                    qualification_sha256: '24809fa157873531343c16e867f7fa388a0b107c125c9ae459f33b1ab3a55257',
                    user_namespace: true, sif_mount: true, hosted_delivery_sha256: null,
                  },
                },
"""
DEV_PLAN = (
    """              const hostSet = native && Object.hasOwn(value, 'nativeHostRuntimes') ? value.nativeHostRuntimes : null;
              let runtimes = null;
              if (hostSet !== null) {
                requireContract(hostSet && typeof hostSet === 'object' && !Array.isArray(hostSet)
                  && Object.keys(hostSet).length > 0
                  && Object.keys(hostSet).every(host => /^scitex-compute-0[0-9]$/.test(host)), 'host-set-unqualified');
                runtimes = {};
                for (const host of Object.keys(hostSet).sort()) runtimes[host] = qualifyRuntime(hostSet[host], false);
              }
              return {profile: selected.profile, suite: selected.suite, versions: selected.versions, image, pgImage, runtime,
                leafSources, pgBin: value.pgBin,
                pgVersion: pgImage ? pgImage.capabilities.postgres : value.pgVersion, native,
                ...(runtimes ? {runtimes} : {})};
""",
    """              return {profile: selected.profile, suite: selected.suite, versions: selected.versions, image, pgImage, runtime,
                leafSources, pgBin: value.pgBin,
                pgVersion: pgImage ? pgImage.capabilities.postgres : value.pgVersion, native};
""",
)

# Reviewed change of one release script, scitex-writer 2.60 (a7d29daa): the wheel
# also carries the workspace template, and the script checks its files and links.
# The receipts of 2026-12-03 keep the value they were measured with.
WRITER_RELEASE_IDENTITY = {
    "new": "0ea7127fadb9b21d3833b7dfcf3a210df9ca4be0b5461469a96583295804cc2f",
    "measured": "78356b2d918a8973c3492e2097212f0736c2da521cfb57bf458f29512ce0af05",
}

# Reviewed change of one number in run-, build- and publish-in-sif.sh: removing the
# job's own temporary folder may take 120 s instead of 10 s. Same rule for the receipts.
WRITER_CLEANUP_TIME = (
    {
        "new": "690d69178d2aa78ad693ed15e82999ed953526a23a710571cf9b30d9e271faaf",
        "measured": "94dece623dc6a4c90b22413ff2b9806ca7e72b6e29752c18a74bc0ab3fc0cabf",
    },
    {
        "new": "455a0a06266eaad2f86fec38674b2064b30da5daa07556c9854b28f20bc18bd5",
        "measured": "5c094b4280b4caeb3172449d3a45a440937ed42023add24e4de4f9b9ec97ba89",
    },
    {
        "new": "92ab3621d3f30212d459d918b4c9cb71e17e82975d5e307e5c210836090cf3a7",
        "measured": "d7fd488c417a58c01b736072d2ec4da7c00c5475cbb6e5a2759992b3e13794a6",
    },
)

WRITER_SCRIPTS = (WRITER_RELEASE_IDENTITY, *WRITER_CLEANUP_TIME)

WRITER_TEXT = [
    (
        """            // sha256). Writer is also qualified on compute-04, which runs Apptainer
            // 1.5.3 (APPTAINER_7BDB): writer-apptainer-1.5.3-compute-04-20261203.json.
            // Each host keeps its own measured runtime and receipt (WRITER_HOST_RUNTIMES);
            // the native job selects the entry for the host it landed on and the file
            // gate then verifies that binary. Only runners labelled
            // scitex-sif-dev-writer (compute-01 and compute-04) receive the job.
            const WRITER_RUNNER = Object.freeze({group: 'Organization', labels: Object.freeze([
              'self-hosted', 'Linux', 'X64', 'scitex-org-cpu', 'scitex-sif-dev-writer'
""",
        """            // sha256). Other hosts are not admitted.
            const WRITER_RUNNER = Object.freeze({group: 'Organization', labels: Object.freeze([
              'self-hosted', 'Linux', 'X64', 'scitex-org-cpu', 'scitex-compute-01'
""",
    ),
    (
        """            const WRITER_HOST_RUNTIMES = Object.freeze({
              "scitex-compute-01": REGISTRATION.runtime,
              "scitex-compute-04": {...APPTAINER_7BDB, qualification_sha256: "93dc45aca573be9ee0f153248a5a469e59c19999271cdb5d633269c4be1c51ec"}
            });
""",
        "",
    ),
    (
        """            function qualifyHostRuntimes(value, profile) {
              requireContract(value && typeof value === 'object' && !Array.isArray(value)
                && Object.keys(value).length > 0
                && Object.keys(value).every(host => /^scitex-compute-0[0-9]$/.test(host)), profile + '-host-set-unqualified');
              const runtimes = {};
              for (const host of Object.keys(value).sort()) runtimes[host] = qualifyRuntime(value[host], false);
              return runtimes;
            }
            function writerPlan(repository, eventName, native, operation, sourceCommit, releaseTag, registration = REGISTRATION, hostRuntimes = WRITER_HOST_RUNTIMES) {
              const plan = registeredReleasePlan('writer', repository, eventName, native, operation,
                sourceCommit, releaseTag, registration, LEAF_SOURCES);
              return {...plan, runtimes: qualifyHostRuntimes(hostRuntimes, 'writer'), runner: WRITER_RUNNER};
""",
        """            function writerPlan(repository, eventName, native, operation, sourceCommit, releaseTag, registration = REGISTRATION) {
              const plan = registeredReleasePlan('writer', repository, eventName, native, operation,
                sourceCommit, releaseTag, registration, LEAF_SOURCES);
              return {...plan, runner: WRITER_RUNNER};
""",
    ),
]


def _swap(text, new, old, count):
    if text.count(new) != count:
        raise ValueError("host-set successor text not found exactly %d time(s)" % count)
    return text.replace(new, old)


def _steps(text, count, drivers):
    text = _swap(text, SELECT_STEP, "", count)
    text = _swap(text, GATE_PLAN[0], GATE_PLAN[1], count)
    return _swap(text, DRIVER_SHA[0], DRIVER_SHA[1], drivers)


def revert_ci_sif_matrix(text):
    """Undo the successor in ci-sif-matrix.yml (dev profile, test-dev, build-dev-release)."""
    text = _swap(text, DEV_HOST_SET, "", 1)
    text = _swap(text, DEV_PLAN[0], DEV_PLAN[1], 1)
    return _steps(text, 2, 2)


def revert_leaf_release_sif(text):
    """Undo the successor in leaf-release-sif.yml (Writer registration and native job)."""
    for script in WRITER_SCRIPTS:
        text = _swap(text, script["new"], script["measured"], 1)
    for new, old in WRITER_TEXT:
        text = _swap(text, new, old, 1)
    return _steps(text, 1, 2)


def revert_runner_admission(text):
    """Undo the one known-label addition in runner-admission.yml."""
    return _swap(text, " '%s'," % LABEL, "", 1)

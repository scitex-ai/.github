# Stats native test profile

Stats admits the complete test matrix and the 3.12 build (see "Build
admission" below) on compute-03 with the qualified E846 image and Apptainer
bytes. In the original test qualification, the three Python versions each passed 3,217
tests with 19 skips using all/dev, 32 workers and coverage inside the original
1,800-second, 64-GiB qualification scopes. The workflow keeps a 30-minute job
limit. The owning leaf driver chooses its original host CPU worker count;
the shared transport does not replace its dependency or test policies.

The ten pinned leaf helpers match immutable public source at
2a1c6c1f5d0ace60679ff02d03f59ba26b72d113. Only `probe-statistics.py` changed
from the originally qualified source 9eb22bd3a7a785bf561ab0b6add148d613415d29:
it now checks the MCP tool `describe_data`, the name 1.1.0 introduced. With the
old name, the `v1.1.0` tree failed its own fresh-wheel gate. The profile stages the qualified Dev
owned-context resource at 4e14fe28571617ccf7b6fffd9cff0e15a7bfc38c. The resource
stager is verified before execution. Leaf cleanup owns its application root;
the shared caller removes only its separately recorded bootstrap files.

The qualification receipt records aggregate native results. Individual audit
controls were checked in original source and post-merge CI separately. Selected
early installer and later MCP cancellation timings passed; this does not cover
every possible interruption point.

## Build admission

Stats also admits the Python 3.12 build on the same compute-03 image, runtime,
helper closure and shared resource. After `build-in-sif.sh`, one step runs the
registered `release-identity.py write-proof` with the host's `/usr/bin/python3
-I` under `env -i`, then the registered fresh-wheel probe
(`probe-wheel-in-sif.sh 3.12 --dist dist --expected-version <tag version>`)
inside the image, then `verify-proof` over the same bytes. Any failure stops
the job before `stats-dist-<source_commit>` is uploaded. The proof checks the
checkout commit, the `pyproject.toml` version against the tag, exactly one
versioned wheel and sdist, and every archive member against Git through the
fixed central core.

Publication is not an executor operation: `publish` and every other operation
stay refused. The leaf's own hosted job publishes, in the workflow file and
`pypi` environment PyPI already trusts. It resolves the tag to a commit on
protected main, refuses a version already on PyPI, re-verifies the downloaded
bytes and the tag, and uploads only the wheel and sdist. The private 1.0.0
archives are never inputs: the build makes new bytes from the resolved tag.

The gates this route depends on, and where each is evidenced, are listed in the
admission pull request. A registration change alone still establishes no
successful Actions invocation; the qualification runs are recorded there.

Writer, IO, Scholar and Browser retain their prior plans, operations, workers
and limits. Existing fixed-path Browser selection is extended to Stats without
changing other profiles' repository-variable locators.

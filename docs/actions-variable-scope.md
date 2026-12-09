# Shared GitHub Actions configuration

Store common, non-secret CI configuration in the SciTeX organization’s
Actions Variables so the calling workflows can read it through `vars`.
Keep credentials such as the CLA signature ledger token in Actions Secrets.
GitHub resolves a same-name repository variable before an organization
variable. The variables of a reusable workflow's caller determine the
effective configuration.

## Inventory and migration

Run the read-only audit with an authenticated GitHub CLI. Pass repository
names for a pilot or omit them to audit the active repositories you can read.

```bash
python3 scripts/audit-actions-variable-scopes.py scitex-audio scitex-sdk
```

The CSV reports variable names and scope comparisons. The tool never prints
values or writes settings. When the organization-wide inventory or a selected
repository list is inaccessible, the audit checks the organization variables
visible to each repository through its repository API. This establishes the
effective scope for the repositories in the audit. If an individual lookup
fails and leaves a repository's effective scope unknown, the audit labels the
error and exits with status 2.

1. Compare the organization configuration and repository overrides. Start
   with shared routing defaults such as `CI_LIGHT_RUNS_ON`.
2. Keep release routing and its qualified runner profile together. Apptainer
   paths and digests can differ across hosts. Reuse the measured host-set
   profiles in [Runner readiness](runner-readiness.md) before sharing a
   setting across native jobs.
3. Add or confirm the organization variable and its repository access. Verify
   the setting with a CI run in one pilot. Then remove a redundant repository
   override and run the same check again.
4. Apply that sequence to additional repositories. Keep differing overrides
   until the workflow has a tested equivalent profile.

[GitHub configuration-variable precedence](https://docs.github.com/en/actions/reference/workflows-and-actions/variables#configuration-variable-precedence)

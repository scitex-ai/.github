#!/usr/bin/env python3
"""Report where shared GitHub Actions variables are defined without showing values."""

import argparse
import csv
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

SHARED_NAMES = (
    "CI_LIGHT_RUNS_ON",
    "CI_RUNS_ON",
    "CI_XDIST_WORKERS",
    "SCITEX_CI_APPTAINER",
    "SCITEX_CI_APPTAINER_SHA256",
    "SCITEX_CI_PG_SIF",
    "SCITEX_CI_RUNS_ON",
    "SCITEX_CI_SIF",
    "SCITEX_CI_SIF_SHA256",
)


def read_collection(endpoint, key=None):
    """Read a paginated GitHub collection. Retain an explicit access error."""
    result = subprocess.run(
        ["gh", "api", "--paginate", "--slurp", endpoint],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        match = re.search(r"\bHTTP (\d{3})\b", result.stderr)
        return None, f"HTTP {match.group(1)}" if match else "lookup failed"
    pages = json.loads(result.stdout)
    return [item for page in pages for item in (page[key] if key else page)], None


def is_visible(variable, repo, selected_repositories):
    if variable is None:
        return False
    if variable["visibility"] == "all":
        return True
    if variable["visibility"] == "private":
        return repo["private"]
    if variable["visibility"] == "selected" and selected_repositories is not None:
        return repo["id"] in selected_repositories
    return None


def compare_scope(repository, organization, visible):
    """Describe effective scope without returning either configured value."""
    if visible is None:
        return "repository; organization unknown" if repository else "organization unknown"
    if repository:
        if not visible:
            return "repository only"
        if repository["value"] == organization["value"]:
            return "redundant repository override"
        return "different repository override"
    if visible:
        return "organization"
    return "unset"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repositories", nargs="*", help="Names within the organization")
    parser.add_argument("--org", default="scitex-ai")
    args = parser.parse_args(argv)

    org = args.org
    repositories, error = read_collection(f"orgs/{org}/repos?per_page=100")
    if error:
        parser.exit(2, f"Repository lookup: {error}\n")
    requested = set(args.repositories)
    available = {repo["name"] for repo in repositories}
    if requested - available:
        unknown = ", ".join(sorted(requested - available))
        parser.error(f"unknown or inaccessible repositories: {unknown}")
    repositories = [
        repo
        for repo in repositories
        if (repo["name"] in requested if requested else not repo["archived"])
    ]

    variables, org_error = read_collection(
        f"orgs/{org}/actions/variables?per_page=100", "variables"
    )
    organization = {item["name"]: item for item in variables or []}
    selected_repositories = {}
    selected_errors = {}
    for name in SHARED_NAMES:
        if organization.get(name, {}).get("visibility") == "selected":
            entries, error = read_collection(
                f"orgs/{org}/actions/variables/{name}/repositories?per_page=100",
                "repositories",
            )
            selected_repositories[name] = (
                None if error else {repo["id"] for repo in entries}
            )
            if error:
                selected_errors[name] = error

    def inspect(repo):
        actions = f'repos/{repo["full_name"]}/actions'
        entries, local_error = read_collection(
            f"{actions}/variables?per_page=100", "variables"
        )
        local = {item["name"]: item for item in entries or []}
        visible_vars = None
        visibility_error = None
        if not local_error and (org_error or selected_errors):
            entries, visibility_error = read_collection(
                f"{actions}/organization-variables?per_page=100", "variables"
            )
            if not visibility_error:
                visible_vars = {item["name"]: item for item in entries}
        return repo, local, local_error, visible_vars, visibility_error

    output = csv.writer(sys.stdout)
    output.writerow(("repository", "variable", "status"))
    if org_error:
        print(
            f"Organization-wide lookup: {org_error}; checking each repository's view",
            file=sys.stderr,
        )
    for name, error in selected_errors.items():
        print(
            f"Organization visibility for {name}: {error}; checking each repository's view",
            file=sys.stderr,
        )
    incomplete = False
    repositories.sort(key=lambda item: item["name"])
    with ThreadPoolExecutor(max_workers=6) as workers:
        for result in workers.map(inspect, repositories):
            repo, local, local_error, visible_vars, visibility_error = result
            if local_error:
                output.writerow(
                    (repo["full_name"], "", f"repository lookup: {local_error}")
                )
                incomplete = True
                continue
            if visibility_error:
                output.writerow(
                    (repo["full_name"], "", f"repository organization lookup: {visibility_error}")
                )
                incomplete = True
            for name in SHARED_NAMES:
                if visible_vars is None:
                    shared = organization.get(name)
                    visible = None if org_error else is_visible(
                        shared, repo, selected_repositories.get(name)
                    )
                else:
                    shared = visible_vars.get(name)
                    visible = shared is not None
                if name in local or shared or name in organization:
                    status = compare_scope(local.get(name), shared, visible)
                    output.writerow((repo["full_name"], name, status))
    return 2 if incomplete else 0


if __name__ == "__main__":
    sys.exit(main())

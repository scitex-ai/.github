"""Compare a package's release scripts with the values its release workflow expects.

The shared release workflows hold, per package, the sha256 of each release
script and stop the release when a file differs. This check finds the same
difference in a pull request. It starts at the package's release workflow,
follows the shared workflows it calls, and reads each at the ref the package
names. Downloaded text is only parsed, never run.

Exit 0: equal, or there is no table for this package. 1: a difference.
2: could not check; the reason is printed.
"""

import argparse
import ast
import hashlib
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RELEASE_WORKFLOW = ".github/workflows/pypi-publish-and-github-release-on-tag.yml"
SOURCE = "https://raw.githubusercontent.com/scitex-ai/.github"
# A call written in another YAML form than CALL; text inside a script is neither.
OTHER_CALL = re.compile(
    r"(?:(?:^|[{,])\s*(?:-\s+)?['\"]?uses['\"]?\s*:.*|^\s*['\"]?)"
    r"scitex-ai/\.github/\.github/workflows/"
)
CALL = re.compile(
    r"^\s*(?:-\s+)?uses:\s*(['\"]?)"
    r"(?:\./(?P<local>\.github/workflows/[\w.-]+)"
    r"|scitex-ai/\.github/(?P<shared>\.github/workflows/[\w.-]+)@(?P<ref>[\w./-]+))"
    r"\1\s*$"
)
PAIR = re.compile(r"""['"]([\w./-]+)['"]\s*:\s*['"]([a-f0-9]{64})['"]""")
DIGEST = re.compile(r"[a-f0-9]{64}")
SCRIPT_PATH = re.compile(r"\.github/(?:[\w-][\w.-]*/)*[\w-][\w.-]*")


class CannotCheck(Exception):
    """The comparison could not be made; never report this as a pass."""


def fetch(source, ref, path):
    url = f"{source}/{ref}/{path}"
    for attempt in range(3):
        if attempt:
            time.sleep(2 * attempt)
        try:
            with urllib.request.urlopen(url, timeout=20) as answer:
                return answer.read().decode("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            reason = error
            missing = getattr(error, "code", None) == 404 or isinstance(
                getattr(error, "reason", None), FileNotFoundError
            )
            if missing:
                raise CannotCheck(
                    f"{path} at {ref} was not found: the commit or the file does "
                    f"not exist in scitex-ai/.github ({url})"
                ) from error
    raise CannotCheck(f"could not read {url}: {reason}")


def calls(text, name):
    """(path, ref) of each called workflow; ref is None for a call by ./path."""
    found = []
    for line in text.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", line)
        match = CALL.match(line)
        if match:
            found.append((match["local"] or match["shared"], match["ref"]))
        elif OTHER_CALL.search(line):
            raise CannotCheck(f"{name}: this call was not understood: {line.strip()}")
    return found


def only(pattern, text, what):
    matches = re.findall(pattern, text, re.DOTALL | re.MULTILINE)
    if len(matches) != 1:
        raise CannotCheck(
            f"the form of the table was not recognised: {what} found "
            f"{len(matches)} times, expected once"
        )
    return matches[0]


def literal(text, what):
    """Read one flat {path: sha256} object; anything else is refused."""
    try:
        tree = ast.parse(text, mode="eval").body
        pairs = [
            (ast.literal_eval(key), ast.literal_eval(value))
            for key, value in zip(tree.keys, tree.values, strict=True)
        ]
    except (SyntaxError, ValueError, TypeError, AttributeError) as error:
        raise CannotCheck(f"{what} is not a plain table: {error}") from error
    valid = all(
        isinstance(path, str)
        and SCRIPT_PATH.fullmatch(path)
        and isinstance(value, str)
        and DIGEST.fullmatch(value)
        for path, value in pairs
    )
    if not pairs or not valid or len(dict(pairs)) != len(pairs):
        raise CannotCheck(f"{what} is empty, or has an invalid or repeated entry")
    return dict(pairs)


def leaf_table(contract, repository):
    """leaf-release-sif.yml: repository -> plan function -> table constant."""
    plans = dict(
        re.findall(
            r"^\s*if \(repository === '([^']+)'\) return (\w+)\(repository, \.\.\.args\);",
            contract,
            re.MULTILINE,
        )
    )
    if not plans:
        raise CannotCheck("the form of the table was not recognised: no package list")
    if repository not in plans:
        return None
    plan = plans[repository]
    body = only(rf"^( *)function {plan}\((.*?)^\1\}}$", contract, f"function {plan}")[1]
    name = only(r"registration, (\w+)\);", body, f"table name in {plan}")
    table = only(
        rf"^ *const {name} = Object\.freeze\((\{{[^{{}}]*\}})\);$", contract, name
    )
    return literal(table, name)


def matrix_table(contract, repository):
    """ci-sif-matrix.yml: one block per repository with one or two tables."""
    names = re.findall(r"^ *'(scitex-ai/[\w.-]+)': \{$", contract, re.MULTILINE)
    if not names:
        raise CannotCheck("the form of the table was not recognised: no package list")
    if repository not in names:
        return None
    block = only(
        rf"^( *)'{re.escape(repository)}': \{{\n(.*?)^\1\}},$", contract, repository
    )[1]
    table = {}
    for name, text in re.findall(
        r"^ *(leafSources|releaseSources): (\{[^{}]*\}),$", block, re.MULTILINE
    ):
        table.update(literal(text, name))
    if table != dict(PAIR.findall(block)) or not table:
        raise CannotCheck(f"the tables of {repository} were not read completely")
    return table


def expected_values(text, repository):
    """(has a table, this package's values or None)."""
    for marker, read in (
        ("WRITER_RELEASE_CONTRACT", leaf_table),
        ("SIF_CONTRACT", matrix_table),
    ):
        if f"// BEGIN {marker}\n" in text:
            contract = only(rf"// BEGIN {marker}\n(.*?)// END {marker}$", text, marker)
            table = read(contract, repository)
            if table is None and f"'{repository}'" in contract.replace('"', "'"):
                # Named somewhere, but not where this reader looks.
                raise CannotCheck(
                    f"{repository} is named, but its table was not recognised"
                )
            return True, table
    if "leafSources" in text or PAIR.search(text):
        raise CannotCheck("it holds a table in a form that was not recognised")
    return False, None


def found_value(root, relative):
    """The file's sha256, or why the release would refuse the file."""
    current = root
    for part in relative.split("/"):
        current = current / part
        if current.is_symlink():
            return "none (it is a link, not a file)"
    if not current.is_file():
        return "none (the file is missing)"
    return hashlib.sha256(current.read_bytes()).hexdigest()


def check(root, repository, source):
    """Print the result and return the exit status."""
    release = root / RELEASE_WORKFLOW
    if not release.is_file():
        raise CannotCheck(f"{RELEASE_WORKFLOW} is missing in {root}")
    queue = [(RELEASE_WORKFLOW, None)]
    seen, registered, tables, different = set(queue), 0, 0, 0
    while queue:
        path, ref = queue.pop(0)
        where = f"{path} at {ref}" if ref else path
        if ref:
            text = fetch(source, ref, path)
            try:
                has_table, table = expected_values(text, repository)
            except CannotCheck as error:
                raise CannotCheck(f"{where}: {error}") from error
            tables += has_table
            if table is not None:
                registered += 1
                if not re.fullmatch(r"[a-f0-9]{40}", ref):
                    print(
                        f"note: {ref} is not a full commit, so the expected values "
                        "can change without a change in this package"
                    )
                wrong = 0
                for script, expected in table.items():
                    found = found_value(root, script)
                    if found != expected:
                        wrong += 1
                        print(
                            f"DIFFERENT {script}: found {found}, expected {expected} "
                            f"({where}). The scripts and the table change together: "
                            "undo the change, or ask the owner of scitex-ai/.github "
                            "to update the table and then name that commit in "
                            f"{RELEASE_WORKFLOW}."
                        )
                different += wrong
                print(f"{len(table) - wrong} of {len(table)} scripts equal: {where}")
            elif has_table:
                print(
                    f"{repository} is not registered in {where}; "
                    "nothing to compare there"
                )
        else:
            local = root / path
            if not local.is_file():
                raise CannotCheck(f"{path} is called, but missing in {root}")
            text = local.read_text(encoding="utf-8")
        for called, called_ref in calls(text, where):
            item = (called, called_ref or ref)
            if item not in seen:
                seen.add(item)
                queue.append(item)
    if different:
        return 1
    if not tables:
        print(
            f"{repository}: {RELEASE_WORKFLOW} calls no shared workflow with a "
            "table of release scripts; nothing to compare"
        )
    elif registered:
        print(f"{repository}: the release scripts have the expected values")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("checkout", type=Path, help="folder of the package checkout")
    parser.add_argument(
        "--repository",
        default=os.environ.get("GITHUB_REPOSITORY"),
        help="owner/name of the package (default: $GITHUB_REPOSITORY)",
    )
    parser.add_argument(
        "--source",
        default=SOURCE,
        help="base URL; files are read from <base>/<commit>/<path>",
    )
    arguments = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", arguments.repository or ""):
        parser.error("--repository must be owner/name")
    try:
        return check(arguments.checkout, arguments.repository, arguments.source)
    except (CannotCheck, OSError, UnicodeDecodeError) as error:
        print(f"COULD NOT CHECK: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

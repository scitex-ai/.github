"""Execute the production shell with real local Git and an owned GH boundary."""

import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / '.github/workflows/promote-develop-to-main-on-tag.yml'


def git(root, *args):
    return subprocess.check_output(
        ['/usr/bin/git', '-C', str(root), *args], text=True,
        stderr=subprocess.PIPE, timeout=20,
    ).strip()


@pytest.fixture
def promotion(tmp_path, monkeypatch):
    """All refs, Git configuration, GH argv and resulting merges are owned."""
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', '/dev/null')
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM', '1')
    origin = tmp_path / 'origin.git'
    seed = tmp_path / 'seed'
    seed.mkdir()
    git(tmp_path, 'init', '--bare', str(origin))
    git(seed, 'init', '-b', 'main')
    git(seed, 'config', 'user.name', 'Owned Fixture')
    git(seed, 'config', 'user.email', 'fixture@example.invalid')
    (seed / 'base.txt').write_text('base\n')
    git(seed, 'add', '.')
    git(seed, 'commit', '-m', 'Base')
    base = git(seed, 'rev-parse', 'HEAD')
    git(seed, 'checkout', '-b', 'develop')
    (seed / 'release.txt').write_text('qualified release\n')
    git(seed, 'add', '.')
    git(seed, 'commit', '-m', 'Qualified tag')
    tag = git(seed, 'rev-parse', 'HEAD')
    git(seed, 'tag', 'v1.2.3')
    (seed / 'future.txt').write_text('unqualified future\n')
    git(seed, 'add', '.')
    git(seed, 'commit', '-m', 'Future develop')
    future = git(seed, 'rev-parse', 'HEAD')
    git(seed, 'remote', 'add', 'origin', str(origin))
    git(seed, 'push', 'origin', 'main', 'develop', '--tags')
    git(origin, 'update-ref', 'refs/heads/develop', tag)
    checkout = tmp_path / 'checkout'
    git(tmp_path, 'clone', str(origin), str(checkout))
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    driver = (REPO / 'tests/_promotion_gh_boundary.py').read_text()
    boundary = bindir / 'gh'
    boundary.write_text(f'#!{sys.executable}\n' + driver)
    boundary.chmod(0o700)
    shell = next(
        step['run'] for step in yaml.safe_load(WORKFLOW.read_text())['jobs']['promote']['steps']
        if step.get('name') == 'Wait for checks + auto-merge develop -> main (MERGE commit, never squash)'
    ).replace('${{ github.actor }}', 'owned-fixture')
    env = {
        'PATH': f'{bindir}:/usr/bin:/bin', 'HOME': str(tmp_path),
        'LANG': 'C.UTF-8', 'GIT_CONFIG_GLOBAL': '/dev/null',
        'GIT_CONFIG_NOSYSTEM': '1', 'GITHUB_STEP_SUMMARY': str(tmp_path / 'summary'),
        'REPO': 'owned/fixture', 'DEV': 'develop', 'MAIN': 'main', 'TAG': 'v1.2.3',
        'CHECKS_REGISTER_TRIES': '5', 'CHECKS_PAUSE_SECONDS': '0.1',
        'CHECKS_LIMIT_SECONDS': '3',
        'PROMOTION_FIXTURE': str(tmp_path), 'TAG_SHA': tag, 'FUTURE_SHA': future,
    }

    def run(mode='safe'):
        return subprocess.run(
            ['/bin/bash', '-c', shell], cwd=checkout,
            env={**env, 'PROMOTION_MODE': mode}, capture_output=True,
            text=True, timeout=30,
        )

    return tmp_path, origin, base, tag, future, run


def calls(root):
    path = root / 'calls.jsonl'
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_contained_tag_skips_advanced_develop_without_gh(promotion):
    # Arrange: tag is already in main, but newer develop must not be promoted.
    root, origin, _, tag, future, run = promotion
    git(origin, 'update-ref', 'refs/heads/main', tag)
    git(origin, 'update-ref', 'refs/heads/develop', future)
    # Act
    result = run()
    # Assert
    assert (result.returncode, calls(root), git(origin, 'rev-parse', 'main')) == (0, [], tag)


def test_unqualified_advanced_develop_refuses_before_gh(promotion):
    # Arrange
    root, origin, base, _, future, run = promotion
    git(origin, 'update-ref', 'refs/heads/develop', future)
    # Act
    result = run()
    # Assert
    assert (result.returncode != 0, calls(root), git(origin, 'rev-parse', 'main')) == (True, [], base)


def test_racing_head_is_refused_by_normal_expected_head_boundary(promotion):
    # Arrange
    root, origin, base, tag, _, run = promotion
    # Act: owned GH boundary advances develop after preflight.
    result = run('race')
    merge = calls(root)[-1]
    # Assert
    assert (
        result.returncode != 0, git(origin, 'rev-parse', 'main'),
        '--admin' not in merge, merge[merge.index('--match-head-commit') + 1],
        'Head changed' in result.stderr,
    ) == (True, base, True, tag, True)


def test_normal_merge_preserves_qualified_tag_ancestor(promotion):
    # Arrange
    root, origin, base, tag, _, run = promotion
    # Act
    result = run()
    parents = git(origin, 'show', '-s', '--format=%P', 'main').split()
    # Assert: a real local merge, not a synthetic success response.
    assert (result.returncode, parents, calls(root)[-1][-3:]) == (
        0, [base, tag], ['--merge', '--match-head-commit', tag],
    )


def test_unresolvable_tag_refuses_before_gh(promotion):
    # Arrange
    root, origin, base, _, _, run = promotion
    git(root / 'checkout', 'tag', '-d', 'v1.2.3')
    # Act
    result = run()
    # Assert
    assert (result.returncode != 0, calls(root), git(origin, 'rev-parse', 'main')) == (True, [], base)


def test_missing_pull_request_stops_with_steps_and_is_not_created(promotion):
    # Arrange: a pull request opened by the workflow token gets no CLA check.
    root, origin, base, _, _, run = promotion
    # Act
    result = run('no-pr')
    # Assert
    assert (
        result.returncode, [call[1] for call in calls(root)], git(origin, 'rev-parse', 'main'),
        'from a member account' in result.stdout,
    ) == (1, ['list'], base, True)


def test_merge_comes_after_the_wait_for_required_checks(promotion):
    # Arrange
    root, _, _, _, _, run = promotion
    # Act
    run()
    # Assert: the first look finds a pending check, the second one is green.
    assert [call[1] for call in calls(root)] == ['list', 'checks', 'checks', 'view', 'merge']


@pytest.mark.parametrize('mode, message', [
    ('red', 'a required check of PR #1 failed: fail pytest;'),
    ('red', 'make a new version and a new tag'),
    ('stuck', 'was not ready after 3 seconds'),
    ('unregistered', 'no required check started on PR #1'),
    ('forbidden', 'GitHub API error'),
    ('conflict', 'GitHub cannot merge PR #1 (merge state: DIRTY)'),
])
def test_checks_that_are_not_green_stop_the_promotion(promotion, mode, message):
    # Arrange
    root, origin, base, _, _, run = promotion
    # Act
    result = run(mode)
    # Assert
    assert (
        result.returncode, 'merge' in [call[1] for call in calls(root)],
        git(origin, 'rev-parse', 'main'), message in result.stdout,
    ) == (1, False, base, True)


def test_pull_request_of_a_fork_is_not_accepted(promotion):
    # Arrange: the fork's branch is also named develop.
    root, _, _, _, _, run = promotion
    # Act
    result = run('fork-only')
    # Assert
    assert (result.returncode, [call[1] for call in calls(root)]) == (1, ['list'])


def test_own_pull_request_is_used_when_a_fork_has_one_too(promotion):
    # Arrange: the boundary lists the fork's number 7 before our number 1.
    root, _, _, _, _, run = promotion
    # Act
    run()
    # Assert
    assert {call[2] for call in calls(root)[1:]} == {'1'}


def test_only_one_promotion_runs_at_a_time_and_none_is_cancelled():
    # Arrange
    job = yaml.safe_load(WORKFLOW.read_text())['jobs']['promote']
    # Act
    concurrency = job.get('concurrency')
    # Assert
    assert concurrency == {
        'group': 'promote-develop-to-main-${{ github.repository }}', 'cancel-in-progress': False,
    }


def test_github_is_asked_at_most_once_a_minute():
    # Arrange
    steps = yaml.safe_load(WORKFLOW.read_text())['jobs']['promote']['steps']
    # Act
    pause = next(s['env']['CHECKS_PAUSE_SECONDS'] for s in steps if 'CHECKS_PAUSE_SECONDS' in s.get('env', {}))
    # Assert
    assert int(pause) >= 60


@pytest.mark.parametrize('mode', [
    'late-check',  # a required check that appears after the others are green
    'blip',  # one failed API call during the wait
    'late-state',  # no required checks, and GitHub is late with the merge state
    'unprotected',  # no required checks
])
def test_promotion_goes_on_when_the_wait_is_over(promotion, mode):
    # Arrange
    root, _, _, _, _, run = promotion
    # Act
    result = run(mode)
    # Assert
    assert (result.returncode, calls(root)[-1][1]) == (0, 'merge')


def test_template_caller_grants_every_permission_the_promotion_needs():
    # Arrange: a missing grant makes GitHub refuse the caller at startup.
    template = REPO / 'workflow-templates/release.yml'
    needed = yaml.safe_load(WORKFLOW.read_text())['jobs']['promote']['permissions']
    # Act
    granted = yaml.safe_load(template.read_text())['jobs']['promote'].get('permissions')
    # Assert
    assert granted == needed == {
        'contents': 'write', 'pull-requests': 'write', 'checks': 'read', 'statuses': 'read',
    }

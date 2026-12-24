"""Owned local-Git command boundary; never contacts GitHub or the network."""

import json
import os
import subprocess
import sys
from pathlib import Path


def git(root, *args):
    return subprocess.check_output(
        ['/usr/bin/git', '-C', str(root), *args], text=True, timeout=20
    ).strip()


def count(root, verb):
    lines = (root / 'calls.jsonl').read_text().splitlines()
    return sum(json.loads(line)[1] == verb for line in lines)


def answer(args, data):
    """Run the caller's own --jq filter, as gh does."""
    query = args[args.index('--jq') + 1]
    return subprocess.run(
        ['jq', '-r', query], input=json.dumps(data), text=True, timeout=20
    ).returncode


def merge_state(root, mode):
    if mode in ('unregistered', 'conflict'):
        return {'unregistered': 'BLOCKED', 'conflict': 'DIRTY'}[mode]
    if mode == 'late-check' and count(root, 'checks') < 3:
        return 'BLOCKED'
    if mode == 'late-state' and count(root, 'view') < 3:
        return 'UNKNOWN'
    return 'CLEAN'


def main():
    root = Path(os.environ['PROMOTION_FIXTURE'])
    args = sys.argv[1:]
    with (root / 'calls.jsonl').open('a') as stream:
        stream.write(json.dumps(args) + '\n')
    origin = root / 'origin.git'
    seed = root / 'seed'
    mode = os.environ['PROMOTION_MODE']
    if args[:2] == ['pr', 'list']:
        if mode == 'race':
            git(origin, 'update-ref', 'refs/heads/develop', os.environ['FUTURE_SHA'])
        fork = {'number': 7, 'isCrossRepository': True}
        own = {'number': 1, 'isCrossRepository': False}
        return answer(args, {'no-pr': [], 'fork-only': [fork]}.get(mode, [fork, own]))
    if args[:2] == ['pr', 'checks']:
        assert '--required' in args
        nth = count(root, 'checks')
        if mode == 'forbidden' or (mode == 'blip' and nth == 1):
            print('HTTP 403: Resource not accessible by integration', file=sys.stderr)
            return 1
        if mode in ('unregistered', 'unprotected', 'late-state'):
            print("no required checks reported on the 'develop' branch", file=sys.stderr)
            return 1
        cla = {'name': 'call / CLAssistant', 'bucket': 'pass'}
        test = {'name': 'pytest', 'bucket': {'red': 'fail', 'stuck': 'pending'}.get(
            mode, 'pending' if nth == 1 else 'pass')}
        # `late-check`: pytest is required but appears only from the third look.
        return answer(args, [cla] if mode == 'late-check' and nth < 3 else [cla, test])
    if args[:2] == ['pr', 'view']:
        return answer(args, {'mergeStateStatus': merge_state(root, mode)})
    if args[:2] != ['pr', 'merge']:
        raise RuntimeError(f'Unexpected boundary command: {args!r}')
    expected = os.environ['TAG_SHA']
    if '--admin' in args or '--merge' not in args:
        print('Non-normal merge refused by owned boundary', file=sys.stderr)
        return 41
    if merge_state(root, mode) != 'CLEAN':
        print('The base branch policy prohibits the merge', file=sys.stderr)
        return 44
    if '--match-head-commit' not in args:
        print('Missing expected-head protection', file=sys.stderr)
        return 42
    provided = args[args.index('--match-head-commit') + 1]
    if provided != expected or git(origin, 'rev-parse', 'refs/heads/develop') != provided:
        print('Head changed: expected-head merge refused', file=sys.stderr)
        return 43
    git(seed, 'checkout', 'main')
    git(seed, 'merge', '--no-ff', expected, '-m', 'Owned normal promotion fixture')
    git(seed, 'push', 'origin', 'main')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

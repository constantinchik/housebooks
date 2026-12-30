"""Run the Python tests against the throwaway Postgres, in parallel worker processes.

Each test gets its own databases (cloned from the schema template in milliseconds) and drops
them when it ends, so workers never share state and the tmpfs stays small.

Usage (via scripts/test.sh): run.py [-j N] [-k PATTERN] [-p FILE_PATTERN] [-v]
"""
import argparse
import multiprocessing
import os
import sys
import time
import unittest
from pathlib import Path

import psycopg

os.environ["FINANCE_TIMEZONE"] = "America/Toronto"  # receipts in the fixtures print local times

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent))
sys.path.insert(0, str(TESTS))
from finance.ledger import pg  # noqa: E402

# Long tests first so the pool finishes evenly.
SLOW_FIRST = ('test_statement_batch', 'test_database', 'test_multi_import_review_fixes', 'test_ownership_controls', 'test_overrides')


def drop_created():
    if not pg.TEST_CREATED:
        return
    with psycopg.connect(os.environ[pg.ENV_TEST_URL], autocommit=True) as admin:
        while pg.TEST_CREATED:
            admin.execute(f'DROP DATABASE IF EXISTS {pg.TEST_CREATED.pop()} WITH (FORCE)')


class DroppingResult(unittest.TextTestResult):
    def stopTest(self, test):
        super().stopTest(test)
        drop_created()


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def discover(pattern):
    return list(flatten(unittest.defaultTestLoader.discover(str(TESTS), pattern=pattern, top_level_dir=str(TESTS))))


def run_one(test_id):
    """Worker: run one test by id; return (id, outcome, report text)."""
    import io
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromName(test_id)
    result = DroppingResult(unittest.runner._WritelnDecorator(stream), descriptions=True, verbosity=0)
    started = time.time()
    suite.run(result)
    problems = [('ERROR', t, tb) for t, tb in result.errors] + [('FAIL', t, tb) for t, tb in result.failures]
    report = ''.join(f"{'=' * 70}\n{kind}: {t}\n{'-' * 70}\n{tb}\n" for kind, t, tb in problems)
    if not result.testsRun:  # an import or load error surfaces as a failed pseudo-test
        report = report or stream.getvalue()
    outcome = 'error' if result.errors else 'fail' if result.failures else 'skip' if result.skipped else 'ok'
    return test_id, outcome, report, time.time() - started


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('-j', '--jobs', type=int, default=min(8, os.cpu_count() or 2))
    parser.add_argument('-k', dest='keyword', help='only tests whose id contains this text')
    parser.add_argument('-p', '--pattern', default='test*.py')
    parser.add_argument('-v', '--verbose', action='store_true')
    args = parser.parse_args()
    ids = [t.id() for t in discover(args.pattern)]
    if args.keyword:
        ids = [i for i in ids if args.keyword in i]
    ids.sort(key=lambda i: (next((n for n, m in enumerate(SLOW_FIRST) if i.startswith(m + '.')), len(SLOW_FIRST)), i))
    started = time.time()
    counts, reports = {}, []
    with multiprocessing.get_context('spawn').Pool(args.jobs) as pool:
        for test_id, outcome, report, seconds in pool.imap_unordered(run_one, ids):
            counts[outcome] = counts.get(outcome, 0) + 1
            if report:
                reports.append(report)
            if args.verbose:
                print(f'{outcome:5s} {seconds:6.2f}s {test_id}', flush=True)
    for report in reports:
        print(report)
    print('-' * 70)
    print(f'Ran {len(ids)} tests in {time.time() - started:.1f}s with {args.jobs} workers')
    failed = counts.get('error', 0) + counts.get('fail', 0)
    print(('FAILED ' if failed else 'OK ') + ', '.join(f'{k}={v}' for k, v in sorted(counts.items())))
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()

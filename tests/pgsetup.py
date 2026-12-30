"""Prepare the throwaway test server: drop leftover test databases, build the schema template once.

Every test ledger is then `CREATE DATABASE … TEMPLATE ledger_template` (milliseconds), so no test
pays for building the schema. Run by scripts/test.sh; needs FINANCE_TEST_DATABASE_URL.
"""
import os
import sys
import time
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finance.ledger import pg  # noqa: E402
from finance.ledger.database import LedgerDB  # noqa: E402


def main():
    base = os.environ[pg.ENV_TEST_URL]
    for attempt in range(100):
        try:
            admin = psycopg.connect(base, autocommit=True)
            break
        except psycopg.OperationalError:
            if attempt == 99:
                raise
            time.sleep(0.2)
    with admin:
        names = [r[0] for r in admin.execute("SELECT datname FROM pg_database WHERE datname LIKE 't\\_%%' OR datname=%s", (pg.TEST_TEMPLATE,))]
        for name in names:
            admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
        admin.execute(f'CREATE DATABASE {pg.TEST_TEMPLATE}')
        # A role that is not the table owner, so row-level security applies (tests/test_isolation.py).
        if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname='rls_reader'").fetchone():
            admin.execute('CREATE ROLE rls_reader NOLOGIN')
    with LedgerDB(psycopg.conninfo.make_conninfo(base, dbname=pg.TEST_TEMPLATE)):
        pass


if __name__ == '__main__':
    main()

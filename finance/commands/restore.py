"""Restore a ledger backup in a ready-made install (install/compose.yaml).

  docker compose run --rm restore ledger-….zip             test it: load a copy, check it, delete the copy
  docker compose run --rm restore ledger-….zip --replace   the same, then make it the live ledger

The backup is a name in data/files/Backups, or a path under data/files. The copy is loaded and upgraded beside the live
ledger, so a bad backup changes nothing. --replace keeps the previous ledger as its own database (finance_before_...).
An install built from the repository uses scripts/restore-ledger.sh, which does the same.
"""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import sys

import psycopg
from psycopg import sql

from finance.ledger.database import LedgerDB, restore_backup

LIVE = 'finance'


def _connect(owner, database):
    return psycopg.connect(owner, dbname=database, autocommit=True)


def _run(connection, text, **names):
    connection.execute(sql.SQL(text).format(**{k: sql.Identifier(v) for k, v in names.items()}))


def load(owner, api, copy, backup):
    """The backup as a database of its own, with the same rights as the first one (deploy/postgres-init.sql), upgraded and checked."""
    with _connect(owner, 'postgres') as admin:
        _run(admin, 'CREATE DATABASE {copy} OWNER finance_api TEMPLATE template0', copy=copy)
    with _connect(owner, copy) as admin:
        _run(admin, 'REVOKE ALL ON DATABASE {copy} FROM PUBLIC', copy=copy)
        _run(admin, 'GRANT CONNECT ON DATABASE {copy} TO finance_api, finance_web', copy=copy)
        for statement in ('ALTER SCHEMA public OWNER TO finance_api', 'REVOKE ALL ON SCHEMA public FROM PUBLIC', 'GRANT USAGE ON SCHEMA public TO finance_web',
                          'ALTER DEFAULT PRIVILEGES FOR ROLE finance_api IN SCHEMA public GRANT SELECT ON TABLES TO finance_web'):
            admin.execute(statement)
    url = psycopg.conninfo.make_conninfo(api, dbname=copy)
    restore_backup(backup, url)  # checks every checksum and row count
    with LedgerDB(url, create=False) as db:  # a backup from an older version must still upgrade
        version = db.schema_version()
    with _connect(owner, copy) as admin:
        if admin.execute("SELECT count(*) FROM pg_constraint WHERE connamespace='public'::regnamespace AND NOT convalidated").fetchone()[0]:
            raise ValueError('The restored ledger has broken constraints')
        accounts, transactions, latest = admin.execute("SELECT (SELECT count(*) FROM accounts), count(*), COALESCE(max(date), '-') FROM transactions").fetchone()
        admin.execute('SET ROLE finance_web')  # the web app must be able to read it (row security then decides what)
        admin.execute('SELECT count(*) FROM transactions')
    return f'schema {version}, {accounts} accounts, {transactions} transactions, latest {latest}'


def swap(owner, copy, previous):
    with _connect(owner, 'postgres') as admin:
        _run(admin, 'ALTER DATABASE {live} WITH ALLOW_CONNECTIONS false', live=LIVE)  # so that nobody reconnects in between
        try:
            admin.execute('SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity WHERE datname IN (%s, %s)', (LIVE, copy))
            with admin.transaction():  # either both names change or neither does
                _run(admin, 'ALTER DATABASE {live} RENAME TO {previous}', live=LIVE, previous=previous)
                _run(admin, 'ALTER DATABASE {copy} RENAME TO {live}', live=LIVE, copy=copy)
        finally:
            kept = admin.execute('SELECT 1 FROM pg_database WHERE datname=%s', (previous,)).fetchone()
            _run(admin, 'ALTER DATABASE {name} WITH ALLOW_CONNECTIONS true', name=previous if kept else LIVE)


def main():
    parser = argparse.ArgumentParser(prog='restore', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('backup')
    parser.add_argument('--replace', action='store_true')
    args = parser.parse_args()
    given = args.backup.removeprefix('./').removeprefix('data/files/')
    root = Path(os.environ['FINANCE_PRIVATE_DIR'])
    backup = next((p for p in (root / 'Backups' / given, root / given) if p.is_file()), None)
    if not backup:
        sys.exit(f'No such backup in data/files: {args.backup}')
    api = psycopg.conninfo.make_conninfo(os.environ['FINANCE_DATABASE_URL'], password=Path(os.environ['FINANCE_DATABASE_PASSWORD_FILE']).read_text().strip())
    owner = psycopg.conninfo.make_conninfo(api, user='finance_owner', password=Path(os.environ['FINANCE_OWNER_PASSWORD_FILE']).read_text().strip())
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dt%H%M%S')
    copy, previous = f'finance_restore_{stamp}', f'finance_before_{stamp}'
    print(f'Loading {backup.name}', flush=True)
    try:
        print(f'Backup is good: {load(owner, api, copy, backup)}', flush=True)
        if not args.replace:
            print('Nothing was changed. Add --replace to make it the live ledger.')
            return
        swap(owner, copy, previous)
    except (ValueError, OSError, psycopg.Error) as error:
        sys.exit(f'Stopped, the live ledger is as it was: {error}')
    finally:
        with _connect(owner, 'postgres') as admin:  # after a swap the copy has become the live one, so this finds nothing
            _run(admin, 'DROP DATABASE IF EXISTS {copy} WITH (FORCE)', copy=copy)
    print(f"""Done. Everyone has to sign in again. The previous ledger is kept as database {previous}.
Check the app, then remove it:
  docker compose exec finance-db psql -U finance_owner -d postgres -c 'DROP DATABASE {previous}'""")


if __name__ == '__main__':
    main()

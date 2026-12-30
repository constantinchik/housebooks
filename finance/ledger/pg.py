"""Postgres connection for the ledger, shaped like the sqlite3 API the code was written against.

The ledger code keeps writing plain SQL with `?` placeholders and explicit BEGIN/SAVEPOINT/COMMIT
(the connection is in autocommit mode, like sqlite3 with isolation_level=None). This module only
bridges the driver: placeholders, rows that work as tuples and mappings, whole-number NUMERIC
results (SUM over BIGINT) as int, and the database address. Dialect differences are fixed in
the SQL itself, never rewritten here.
"""
from decimal import Decimal
import functools
import hashlib
import os
from pathlib import Path

import psycopg
from psycopg import pq
from psycopg.types.numeric import NumericLoader

DatabaseError = psycopg.Error
IntegrityError = psycopg.errors.IntegrityError

ENV_URL = 'FINANCE_DATABASE_URL'
ENV_PASSWORD_FILE = 'FINANCE_DATABASE_PASSWORD_FILE'
# Tests only: a server where each ledger "path" maps to its own database, cloned from a template.
ENV_TEST_URL = 'FINANCE_TEST_DATABASE_URL'
TEST_TEMPLATE = 'ledger_template'
TEST_CREATED = []  # test databases created by this process; tests/run.py drops them after each test


class Row(tuple):
    """A result row: index it like a tuple or by column name; dict(row) gives column → value."""
    __slots__ = ()
    _names = ()

    def __getitem__(self, key):
        if isinstance(key, str):
            try:
                return tuple.__getitem__(self, self._names.index(key))
            except ValueError:
                raise IndexError(f'No column named {key}') from None
        return tuple.__getitem__(self, key)

    def keys(self):
        return list(self._names)


@functools.lru_cache(maxsize=1024)
def _row_class(names):
    return type('Row', (Row,), {'__slots__': (), '_names': names})


def _row_factory(cursor):
    cls = _row_class(tuple(c.name for c in cursor.description or ()))
    return cls


class _WholeNumeric(NumericLoader):
    """SUM/AVG over integer columns come back as NUMERIC; whole values load as int, like SQLite."""

    def load(self, data):
        value = super().load(data)
        return int(value) if isinstance(value, Decimal) and value == value.to_integral_value() else value


@functools.lru_cache(maxsize=4096)
def translate(sql):
    """`?` placeholders → `%s`; literal `%` doubled, since the driver parses every query with parameters."""
    out, quote = [], None
    for ch in sql:
        if quote:
            out.append('%%' if ch == '%' else ch)
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == '?':
            out.append('%s')
        elif ch == '%':
            out.append('%%')
        else:
            out.append(ch)
    return ''.join(out)


class Cursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def fetchone(self):
        return self._cursor.fetchone() if self._cursor.description else None

    def fetchall(self):
        return self._cursor.fetchall() if self._cursor.description else []

    def __iter__(self):
        return iter(self.fetchall())

    @property
    def rowcount(self):
        return self._cursor.rowcount

    @property
    def description(self):
        return self._cursor.description


class Connection:
    def __init__(self, url):
        self._conn = psycopg.connect(url, autocommit=True, row_factory=_row_factory)
        self._conn.adapters.register_loader('numeric', _WholeNumeric)
        self.url = url

    def execute(self, sql, params=()):
        cursor = self._conn.cursor()
        if params:
            cursor.execute(translate(sql), tuple(params))
        else:
            cursor.execute(sql)  # without parameters the driver doesn't parse placeholders or %
        return Cursor(cursor)

    def executemany(self, sql, rows):
        cursor = self._conn.cursor()
        cursor.executemany(translate(sql), [tuple(r) for r in rows])
        return Cursor(cursor)

    @property
    def in_transaction(self):
        return self._conn.info.transaction_status != pq.TransactionStatus.IDLE

    def commit(self):
        if self.in_transaction:
            self._conn.execute('COMMIT')

    def rollback(self):
        if self.in_transaction:
            self._conn.execute('ROLLBACK')

    def close(self):
        self._conn.close()

    @property
    def raw(self):
        """The psycopg connection, for COPY and other driver features."""
        return self._conn


def _with_password(url):
    """Production keeps the password in a Docker secret file, never in the URL or environment."""
    file = os.environ.get(ENV_PASSWORD_FILE, '').strip()
    if not file:
        return url
    password = Path(file).read_text(encoding='utf-8').strip()
    return psycopg.conninfo.make_conninfo(url, password=password)


def default_url():
    url = os.environ.get(ENV_URL, '').strip()
    return _with_password(url) if url else None


def is_url(value):
    """A postgresql:// URL or a libpq connection string (key=value pairs)."""
    return isinstance(value, str) and (value.startswith(('postgresql://', 'postgres://')) or 'dbname=' in value)


def connect(url):
    return Connection(url)


def test_database_name(path):
    return 't_' + hashlib.sha256(str(Path(path).absolute()).encode()).hexdigest()[:24]


def test_database(path, *, create, empty=False):
    """Map a test's ledger path to its own database on the test server (created from the template)."""
    base = os.environ.get(ENV_TEST_URL, '').strip()
    if not base:
        raise ValueError(f'Ledger paths are not databases; set {ENV_URL} (or {ENV_TEST_URL} in tests)')
    name = test_database_name(path)
    admin = psycopg.connect(base, autocommit=True)
    try:
        exists = admin.execute('SELECT 1 FROM pg_database WHERE datname=%s', (name,)).fetchone()
        if not exists:
            if not create:
                raise ValueError('Database does not exist; initialize or migrate first')
            admin.execute(f'CREATE DATABASE {name} TEMPLATE {"template0" if empty else TEST_TEMPLATE} STRATEGY FILE_COPY')
            TEST_CREATED.append(name)
    finally:
        admin.close()
    return psycopg.conninfo.make_conninfo(base, dbname=name)


def resolve(target=None, *, create=True, empty=False):
    """The database URL for a ledger target: a postgresql:// URL, None (FINANCE_DATABASE_URL), or a test path."""
    if target == 'default':  # `--db` given without a value
        target = None
    if target is None or target == ':memory:':
        url = default_url()
        if url and target is None:
            return url
        if os.environ.get(ENV_TEST_URL):
            # An anonymous fresh ledger (formerly in-memory SQLite): a unique test database.
            return test_database(Path('/memory') / os.urandom(8).hex(), create=True)
        raise ValueError(f'No ledger database configured; set {ENV_URL}')
    if is_url(str(target)):
        return _with_password(str(target))
    return test_database(target, create=create, empty=empty)

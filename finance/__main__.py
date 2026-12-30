"""The `finance` command: python -m finance AREA ... (on the server: scripts/finance AREA ...)."""
from importlib import import_module
import os
import sys

AREAS = {
    'ledger': ('ledger', 'Health, monthly totals, corrections, sorting, rules, names, groups, backups'),
    'networth': ('networth', 'People, accounts, contribution room, balances, holdings, next actions, prices'),
    'import': ('import_statements', 'Plan and apply a batch of statement files'),
    'uploads': ('uploads', 'Statements uploaded in the app that wait for a reader'),
    'workbook': ('workbook', 'Export the ledger to Excel or Numbers'),
    'login': ('login', 'Password sign-in: a one-time code for the first setup or a forgotten password'),
    'api': ('api', 'Any action of the web app, with the same checks (--list shows them)'),
}


def _household_settings():
    """The admin's choices, such as the time zone, count for commands too."""
    if not os.environ.get('FINANCE_DATABASE_URL'):
        return
    from finance.household import settings
    from finance.ledger.database import LedgerDB
    from finance.ledger.pg import DatabaseError
    try:
        with LedgerDB(None, create=False, upgrade=False) as db:
            settings.load(db)
    except (ValueError, OSError, DatabaseError):
        pass  # no ledger yet, or one that still has to be upgraded: the command itself says what is wrong


def main():
    area = sys.argv[1] if len(sys.argv) > 1 else ''
    if area not in AREAS:
        listing = '\n'.join(f'  {name:<10}{text}' for name, (_, text) in AREAS.items())
        text = f'usage: finance AREA ...\n\n{listing}\n\nfinance AREA --help explains one.'
        if area in ('', '-h', '--help'):
            print(text)
            return
        sys.exit(f'Unknown area {area!r}\n{text}')
    _household_settings()
    sys.argv = [f'finance {area}', *sys.argv[2:]]
    import_module(f'finance.commands.{AREAS[area][0]}').main()


if __name__ == '__main__':
    main()

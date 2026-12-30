"""Password sign-in (FINANCE_AUTH=password).

  finance login code [PERSON]   A one-time code to choose a password: for the first setup, or when the admin forgot
                                theirs. Without PERSON it is for P0001. Open /join in the app and enter it.
  finance login list            Who can sign in with a password
"""
import argparse
import json

from finance.household import logins
from finance.household.owners import OWNER
from finance.ledger.database import LedgerDB
from finance.ledger.pg import DatabaseError


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('code').add_argument('person', nargs='?', default=OWNER)
    commands.add_parser('list')
    args = parser.parse_args()
    try:
        with LedgerDB(args.db, create=False, upgrade=False) as db:
            if args.command == 'code':
                result = {'person': args.person, **logins.new_code(db, args.person), 'use': 'Open /join in the app and enter the code'}
            else:
                result = [dict(r) for r in db.connection.execute(
                    'SELECT p.id, p.display_name, l.username, p.is_admin, p.active FROM logins l JOIN people p ON p.id=l.person_id ORDER BY p.id')]
    except (ValueError, DatabaseError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))

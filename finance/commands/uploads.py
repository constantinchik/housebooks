"""Uploaded statements: the AI job's queue of files no built-in parser can read, and files imported before uploads existed.

  finance uploads waiting                 PDFs to read (only for people with AI parsing on)
  finance uploads propose ID rows.json    {"start","end","opening","closing","rows":[{"date","description","amount"}]}
                                     amounts are text; positive = money out (or charged). Must reconcile; the person confirms in the app.
  finance uploads backfill [--apply]      Show statements imported another way on the Uploads page. Each file is read again and left
                                     out if its dates and amounts differ from the ledger; transactions never change. Dry run without --apply.
"""
import argparse
import json
from pathlib import Path

from finance.statements import uploads
from finance.ledger.database import LedgerDB
from finance.ledger.pg import DatabaseError


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('waiting')
    propose = commands.add_parser('propose')
    propose.add_argument('id', type=int)
    propose.add_argument('rows', type=Path)
    fill = commands.add_parser('backfill')
    fill.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        with LedgerDB(args.db, create=False, upgrade=False) as db:
            result = uploads.waiting_for_ai(db) if args.command == 'waiting' else uploads.backfill(db, apply=args.apply) if args.command == 'backfill' else uploads.propose(db, args.id, json.loads(args.rows.read_text(encoding='utf-8')))
    except (ValueError, OSError, KeyError, TypeError, DatabaseError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))

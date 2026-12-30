"""Plan/apply explicit native statements and Amex CSVs without network/model calls."""
import argparse
import json
from pathlib import Path
from finance.ledger.database import LedgerDB
from finance.ledger.pg import DatabaseError
from finance.statements.batch import plan_batch, apply_batch
from finance.ledger.storage import read_json, write_new_bytes, private_file


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',help='Ledger database URL (default: FINANCE_DATABASE_URL)')
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--plan',type=Path,help='Explicit manifest JSON; produce a read-only dry-run report')
    mode.add_argument('--apply',type=Path,help='Previously produced plan; revalidate originals and apply per document')
    parser.add_argument('--config',type=Path,help='Explicit private movement/category rules and approved control policy')
    parser.add_argument('--rules',type=Path,help='A known-transactions JSON file to use instead of each account owner\'s rules in the ledger')
    parser.add_argument('--output',required=True,type=Path,help='New private report; existing files refused')
    args=parser.parse_args()
    try:
        args.output=private_file(args.output)
        if args.output.exists() or args.output.is_symlink():raise ValueError('Report destination already exists')
        with LedgerDB(args.db,create=False,upgrade=False) as db:
            config=read_json(args.config) if args.config else {}
            if args.rules:config={**config,'known_rules':db.categories.rules(read_json(args.rules.expanduser()))}
            elif 'known_rules' not in config:
                # Each account owner's rules from the ledger (schema 16); part of the hashed plan config.
                from finance.sorting.rules import documents_for_accounts
                manifest=read_json(args.plan) if args.plan else [e['document'] for e in read_json(args.apply)['documents']]
                docs=manifest.get('documents',[]) if isinstance(manifest,dict) else manifest
                config={**config,'known_rules_by_account':documents_for_accounts(db,[d['account'] for d in docs])}
            result=plan_batch(db,read_json(args.plan),config) if args.plan else apply_batch(db,read_json(args.apply),config)
            write_new_bytes(args.output,(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode())
    except (ValueError,KeyError,TypeError,OSError,DatabaseError) as exc:parser.error(str(exc))
    print(json.dumps({'output':str(args.output),'counts':result['counts'],'complete':result.get('complete',not result['counts'].get('rejected'))}))
    if result['counts'].get('rejected'):raise SystemExit(1)

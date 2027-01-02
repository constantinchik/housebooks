"""Read and repair the ledger. No network or AI calls unless --live."""
import argparse
import json
import os
from pathlib import Path

from finance.ledger.database import LedgerDB, restore_backup
from finance.ledger.pg import DatabaseError
from finance.sorting.categorize import apply_categories, plan_categories
from .jev_options import evaluation_flags, evaluation_options
from finance.ledger.workflows import attach_statement, propose_links
from finance.sorting.merchants import validate_rules
from finance.ledger.repair import apply_description_repairs, description_repairs
from finance.ledger.sources import migrate_file, register_source
from finance.ledger.storage import prompt, read_json, write_new_bytes as write_new


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',help='Ledger database URL (default: FINANCE_DATABASE_URL)')
    commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('init')
    commands.add_parser('upgrade-schema')
    add=commands.add_parser('account-add')
    add.add_argument('account'); add.add_argument('--institution',required=True)
    add.add_argument('--namespace',required=True); add.add_argument('--name'); add.add_argument('--currency',help="Default: the household's main currency")
    commands.add_parser('accounts'); commands.add_parser('status'); commands.add_parser('sources')
    migrate=commands.add_parser('migrate-json',help='Preserve reviewed JSON; never reparse email')
    migrate.add_argument('ledger',type=Path); migrate.add_argument('--account',required=True)
    migrate.add_argument('--migration-key',default='reviewed-ledger')
    source=commands.add_parser('source-register')
    source.add_argument('file',type=Path); source.add_argument('--account',required=True)
    source.add_argument('--period',required=True); source.add_argument('--kind',choices=('Statements','Evidence'),default='Statements')
    attach=commands.add_parser('attach-statement',help='Attach archived CSV rows to existing transactions, never add purchases')
    attach.add_argument('--source-id',type=int,required=True); attach.add_argument('--account',required=True)
    attach.add_argument('--date-format',default='%m/%d/%Y'); attach.add_argument('--currency',help='Default: the account\'s')
    record=commands.add_parser('attach-record-source')
    record.add_argument('--source-id',type=int,required=True); record.add_argument('--record-id',required=True)
    backup=commands.add_parser('backup',help='Logical backup (zip) into --directory or FINANCE_BACKUP_DIR'); backup.add_argument('--directory',type=Path)
    restore=commands.add_parser('restore',help='Load a backup zip into an empty ledger database (--db or FINANCE_DATABASE_URL)')
    restore.add_argument('backup',type=Path)
    out=commands.add_parser('export-json'); out.add_argument('--output',type=Path,required=True)
    commands.add_parser('monthly')
    commands.add_parser('link',help='Reconcile automatic link status/evidence and add missing proposals without reparsing')
    correction=commands.add_parser('correct')
    correction.add_argument('entity',choices=('transactions','records','items','links'))
    correction.add_argument('id'); correction.add_argument('field'); correction.add_argument('--value-json',required=True)
    correction.add_argument('--reason',required=True)
    photo=commands.add_parser('inventory-photo',help='Attach a manually verified local product photo')
    photo.add_argument('id'); photo.add_argument('--image',type=Path,required=True)
    photo.add_argument('--root',type=Path,required=True)
    photo_source=photo.add_mutually_exclusive_group(required=True)
    photo_source.add_argument('--source-url')
    photo_source.add_argument('--owner-upload',action='store_true',help='Use an image provided by the owner')
    photo.add_argument('--replace',action='store_true',help='Use this photo in place of the current photo')
    photo.add_argument('--reason',required=True)
    grouped=commands.add_parser('groups',help='List a person\'s open groups with their dates and photo'); grouped.add_argument('--person',default='P0001')
    group_photo=commands.add_parser('group-photo',help='Show a local picture for a group')
    group_photo.add_argument('id'); group_photo.add_argument('--image',type=Path,required=True)
    group_photo.add_argument('--root',type=Path,required=True,help='Private finance folder')
    group_photo.add_argument('--source-url',help='Page the picture came from'); group_photo.add_argument('--actor',default='cli')
    order_links=commands.add_parser('inventory-order-links',help='Read order buttons from archived purchase mail (dry run unless --apply)')
    order_links.add_argument('--apply',action='store_true')
    payments=commands.add_parser('receipt-payments',help='Read the charges in archived receipts not understood at import and match them (dry run unless --apply)')
    payments.add_argument('--apply',action='store_true')
    trips=commands.add_parser('reconcile-trip-groups',help='Match statement spending to booked trips (dry run unless --apply)')
    trips.add_argument('--apply',action='store_true')
    repair=commands.add_parser('repair-descriptions',help='Reparse archived native statements; fix descriptions only (dry run unless --apply)')
    repair.add_argument('--apply',action='store_true')
    categorize=commands.add_parser('categorize',help='Known rules, one decision per merchant, refunds, then Jev once per merchant (dry run unless --apply)')
    categorize.add_argument('--rules',type=Path,help='A known-transactions JSON file for every account (default: each person\'s rules in the ledger, applied to their own accounts)')
    categorize.add_argument('--person',default='P0001',help='Whose rules and accounts (without --rules)')
    rules_import=commands.add_parser('rules-import',help='Replace a person\'s categorization rules with a known-transactions JSON file')
    rules_import.add_argument('file',type=Path); rules_import.add_argument('--person',default='P0001')
    accounts_import=commands.add_parser('accounts-import-config',help='Load the old accounts.json (names, types, images, colours, statement schedule) into the ledger once')
    accounts_import.add_argument('file',type=Path)
    rules_export=commands.add_parser('rules-export',help='Print a person\'s categorization rules (known-transactions JSON)')
    rules_export.add_argument('--person',default='P0001')
    categorize.add_argument('--apply',action='store_true')
    auto=commands.add_parser('auto-names',help='Automatic merchant names: list them, correct some (--set) or have the AI make them again (--redo)')
    auto.add_argument('--person',default='P0001')
    change=auto.add_mutually_exclusive_group()
    change.add_argument('--set',dest='fixes',help='JSON object {merchant: name, or null for the statement text}; - reads stdin')
    change.add_argument('--redo',nargs='*',metavar='MERCHANT',help='Forget the AI\'s names (all without a list); the app makes them again. Corrected names stay')
    auto.add_argument('--reason',default='Corrected automatic name')
    categorize.add_argument('--threshold',type=float,default=0.85)
    categorize.add_argument('--report',type=Path,help='Write the full plan (changes, unknown merchants, Jev answers) to a new file')
    categorize.add_argument('--show',type=int,default=25,help='Unknown merchant groups to print')
    evaluation_flags(categorize)
    numbers=commands.add_parser('learn-account-numbers',help='Read the last four digits off every account\'s PDF statements, with when each was last seen (dry run unless --apply)')
    numbers.add_argument('--apply',action='store_true')
    export=commands.add_parser('import-shakepay-export',help='Add Shakepay full-history CSV rows that no statement covers (dry run unless --apply)')
    export.add_argument('--cash',type=Path,required=True,help='cash_transactions_summary.csv')
    export.add_argument('--crypto',type=Path,required=True,help='crypto_transactions_summary.csv')
    export.add_argument('--archive-root',type=Path,required=True,help='Private finance folder (archives go under Sources/Exports)')
    export.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    try:
        if args.command=='restore':
            print(json.dumps(restore_backup(args.backup,args.db),indent=2)); return
        with LedgerDB(args.db,create=args.command in ('init','account-add','migrate-json'),upgrade=args.command not in ('backup','upgrade-schema')) as db:
            if args.command in ('init','status'): result=db.status()
            elif args.command=='upgrade-schema': result={'upgraded':db.upgrade_schema(),**db.status()}
            elif args.command=='account-add': result=db.add_account(args.account,args.institution,args.namespace,args.name,args.currency)
            elif args.command=='accounts': result=[dict(r) for r in db.connection.execute('SELECT * FROM accounts ORDER BY id')]
            elif args.command=='sources':
                result=[dict(r) for r in db.connection.execute('SELECT s.*, (SELECT COUNT(*) FROM imports i WHERE i.source_id=s.id) AS import_receipts, (SELECT COUNT(*) FROM transaction_sources t WHERE t.source_id=s.id) AS transaction_rows, (SELECT COUNT(*) FROM record_sources r WHERE r.source_id=s.id) AS record_references FROM sources s ORDER BY s.id')]
            elif args.command=='migrate-json': result=migrate_file(db,args.ledger,account=args.account,migration_key=args.migration_key)
            elif args.command=='source-register': result=register_source(db,args.file,account=args.account,period=args.period,kind=args.kind,
                                                                               root=os.environ.get('FINANCE_PRIVATE_DIR') or None)
            elif args.command=='attach-statement': result={'attached':attach_statement(db,args.source_id,account=args.account,date_format=args.date_format,currency=args.currency)}
            elif args.command=='attach-record-source':
                with db.atomic(): db.connection.execute('INSERT INTO record_sources VALUES(?,?) ON CONFLICT DO NOTHING',(args.record_id,args.source_id))
                result={'attached':True}
            elif args.command=='rules-import':
                from finance.sorting.rules import import_file
                result=import_file(db,args.person,args.file)
            elif args.command=='accounts-import-config':
                from finance.household.account_settings import import_config
                result=import_config(db,args.file)
            elif args.command=='rules-export':
                from finance.sorting.rules import DbRules
                result=db.categories.rules(DbRules(db,args.person).document(),names=True)
            elif args.command=='backup':
                directory=args.directory or (Path(os.environ['FINANCE_BACKUP_DIR']) if os.environ.get('FINANCE_BACKUP_DIR','').strip() else None)
                result={'backup':str(db.backup(directory))}
            elif args.command=='monthly': result=db.monthly()
            elif args.command=='link': result={'inserted_links':propose_links(db)}
            elif args.command=='export-json':
                write_new(args.output,(json.dumps(db.ledger(),ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode())
                result={'output':str(args.output)}
            elif args.command=='repair-descriptions':
                plan=description_repairs(db)
                result={'repairs':plan,'applied':apply_description_repairs(db,plan) if args.apply else 0}
            elif args.command=='categorize':
                from finance.sorting.rules import DbRules, accounts_of
                document=read_json(args.rules.expanduser()) if args.rules else DbRules(db,args.person).document()
                plan=plan_categories(db,validate_rules(db.categories.rules(document)),threshold=args.threshold,accounts=None if args.rules else accounts_of(db,args.person),
                                     questions=db.categories.questions(prompt('transaction_category',args.prompt_dir)) if (args.live or args.responses) else None,
                                     **evaluation_options(args))
                plan.pop('by_id')
                for change in plan['changes']:
                    change.update({side:{**change[side],'category':db.categories.name(change[side]['category'])} for side in ('from','to')})
                if args.report:
                    write_new(args.report,(json.dumps(plan,ensure_ascii=False,indent=2,default=str)+'\n').encode())
                sources={}
                for change in plan['changes']:sources[change['source'] or 'unchanged']=sources.get(change['source'] or 'unchanged',0)+1
                result={'changes':len(plan['changes']),'by_source':sources,'jev_merchants':len(plan['jev']),
                        'unknown_merchants':len(plan['unknown']),'unknown_rows':sum(g['rows'] for g in plan['unknown']),
                        'top_unknown':plan['unknown'][:args.show],'applied':apply_categories(db,plan) if args.apply else 0}
            elif args.command=='auto-names':
                from finance.sorting import autoname
                if args.fixes is not None:
                    import sys
                    fixes=json.loads(sys.stdin.read() if args.fixes=='-' else args.fixes)
                    result={'corrected':autoname.correct(db,args.person,fixes,reason=args.reason)}
                elif args.redo is not None: result={'to_make_again':len(autoname.redo(db,args.person,args.redo or None))}
                else: result=autoname.listed(db,args.person)
            elif args.command=='learn-account-numbers':
                from finance.statements.identify import learn_all
                result=learn_all(db,apply=args.apply)
            elif args.command=='import-shakepay-export':
                from finance.statements.shakepay_export import import_shakepay_export
                result=import_shakepay_export(db,args.cash,args.crypto,apply=args.apply,archive_root=args.archive_root)
            elif args.command=='correct':
                db.correct(args.entity,args.id,args.field,json.loads(args.value_json),args.reason); result={'corrected':args.id,'field':args.field}
            elif args.command=='inventory-photo':
                from finance.mail.purchase_import import attach_verified_photo
                result={'item_id':args.id,'attached':attach_verified_photo(
                    db,args.id,args.root,args.image,args.source_url,args.reason,replace=args.replace)}
            elif args.command=='groups':
                from finance.household.groups import listed
                result=listed(db,args.person)
            elif args.command=='group-photo':
                from finance.household.groups import set_photo
                result={'id':args.id,'photo':set_photo(db,args.id,args.image.read_bytes(),args.root,source=args.source_url,actor=args.actor)}
            elif args.command=='inventory-order-links':
                from finance.mail.purchase_import import backfill_order_links
                result=backfill_order_links(db,apply=args.apply)
            elif args.command=='receipt-payments':
                from finance.mail.purchase_import import backfill_payments
                result=backfill_payments(db,apply=args.apply)
            elif args.command=='reconcile-trip-groups':
                from finance.mail.purchase_import import apply_trip_matches
                result=apply_trip_matches(db,apply=args.apply)
    except (OSError,ValueError,KeyError,TypeError,DatabaseError) as exc:
        parser.error(str(exc))
    print(json.dumps(result,indent=2,ensure_ascii=False))

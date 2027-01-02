"""Run any finance-api route in-process: the same validation, scoping and audit trail as the web app.

Usage (inside finance-api): scripts/finance api ROUTE 'JSON' [--actor NAME]
       scripts/finance api --list
Writes are recorded with actor "cli:<NAME>" (default "cli:agent"). No network.
"""
import argparse
import json
import sys

from finance.server import api
from finance.household.groups import GroupError
from finance.sorting.overrides import OverrideError
from finance.networth.wealth import WealthError

ROUTES = {
    '/transactions/preview': 'What an override would touch: {"id","scope":"transaction|merchant|merchant_rule","kind?","category?"}',
    '/transactions/override': 'Set category/type: {"id"|"ids","scope","category?","kind?","reason","rule?":{"mode":"append|first|replace|skip","sha256"}}',
    '/transactions/clear': 'Undo a human override: {"id","reason"}',
    '/transactions/review': 'Ask the AI for a name, category and reasons again (answered in the background): {"id"}',
    '/transactions/rules': 'Every rule that matches a transaction, in order: {"id"}',
    '/transactions/state': 'Is a row overridden: {"id"}',
    '/groups/create': '{"name","description?","emoji?","color?","start_date?","end_date?","transactions?":[ids]}',
    '/groups/update': '{"id","name?",...}',
    '/groups/archive': '{"id","archived":true|false}',
    '/groups/archive-many': '{"groups":[ids]}',
    '/groups/merge': '{"id","groups":[ids],"name?"}',
    '/groups/add': '{"id","transactions":[ids]}',
    '/groups/remove': '{"id","transactions":[ids]}',
    '/inventory/archive': 'A thing no longer owned: {"id":"I0001","reason":"sold|broken","ended_on","sold_minor?":cents}',
    '/inventory/restore': 'Take a thing out of the archive: {"id"}',
    '/categories/save': 'Change a category, or add one without an id (admin): {"id?","name?","meaning?","icon?","color?":1-13}',
    '/categories/move': 'Put a category at another place in the list, 0 is the top (admin): {"id","to"}',
    '/categories/removal': 'What removing a category would touch (admin): {"id"}',
    '/categories/remove': 'Remove a category; "seen" comes from /categories/removal (admin): {"id","seen","move_to?":"C0003"}',
    '/categories/restore': 'Undo a removal, except what changed since (admin): {"id"}',
    '/brands/save': 'Change or add a brand (admin): {"id","name?","match?":[names],"color?":"#rrggbb","hidden?":bool,"data_base64?","logo?":null}',
    '/brands/reset': 'Undo the changes to a brand, or remove an added one (admin): {"id"}',
    '/uploads/read': 'Read an uploaded statement again, e.g. after a parser fix: {"id"}',
    '/uploads/tell': 'Answer what the AI asked about a statement it could not read, then it is read again: {"id","text"}',
    '/uploads/correct': 'Say what is wrong with an imported statement, or answer the question about it; the AI corrects it: {"id","text"}',
    '/uploads/correct-rows': 'Apply (or discard) the rows a correction wants to add and remove; only when the person decided: {"id","apply":true|false}',
    '/uploads/correct-undo': 'Undo the last correction of a statement: {"id"}',
    '/uploads/import': 'Import an upload that is ready, with its Shakepay pair; only when its person asked: {"id"}',
    '/wealth/room': 'Contribution room for a person: {"person_id"}',
    '/wealth/statement-snooze': 'A month whose statement is not out yet: not overdue before the day ("remove": true ends it): {"person_id","account_id","period","until"}',
    '/wealth/manual': 'Hand-entered value: {"person_id","key":"emergency_target","value":{...cents},"as_of"}',
    '/wealth/room-baseline': 'CRA room: {"person_id","plan":"TFSA|FHSA|RRSP","tax_year","as_of","amount_minor","source?","note?"}',
    '/wealth/balance': 'Dated balance of a cash account without statements: {"person_id","account_id","as_of","amount_minor","currency?":"EUR","note?"}',
    '/wealth/cash-on-hand': 'Cash on hand (creates the person\'s cash account per currency): {"person_id","currency":"EUR","as_of","amount_minor"}',
    '/wealth/holding-set': 'Create (no id) or change a manually entered holding: {"person_id","id?","name","issuer?","held_at?","currency?":"EUR","liquid?":bool,"vested_minor","unvested_gross_minor","tax_rate_bp","as_of","next_event?"}',
    '/wealth/holding-archive': 'Archive (or with "archived":false restore) a holding: {"person_id","id"}',
    '/wealth/person': 'Rename a person: {"person_id","display_name"}',
    '/wealth/settings': 'Per-person settings: {"person_id","settings":{"timezone?","employer_name?","equity_plan_name?","equity_target_bp?","currency?":"EUR"}} ("" clears)',
    '/wealth/holding-name': 'What an account holds: {"person_id","account_id","name"}',
    '/wealth/flow-add': 'Contribution/withdrawal: {"person_id","account_id","date","amount_minor","kind?","payer?","from_account_id?","tax_year?","note?"}',
    '/wealth/flow-remove': '{"person_id","id"}',
    '/wealth/action-create': '{"person_id","title","due_date?","due_label?","state?":"open|done"}',
    '/wealth/action-update': '{"person_id","id","title?","due_date?","due_label?","state?":"open|done|removed"}',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('route', nargs='?')
    parser.add_argument('body', nargs='?', default='{}')
    parser.add_argument('--actor', default='agent')
    parser.add_argument('--list', action='store_true')
    args = parser.parse_args()
    if args.list or not args.route:
        print(json.dumps(ROUTES, indent=2))
        return
    if args.route not in ROUTES:
        parser.error(f'unknown route {args.route}; see --list')
    body = json.loads(args.body)
    if not isinstance(body, dict):
        parser.error('body must be a JSON object')
    body['actor'] = f'cli:{args.actor}'
    try:
        status, result = api.handle(args.route, body)
    except (OverrideError, GroupError, WealthError, ValueError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        sys.exit(1)
    print(json.dumps(result, indent=2, default=str))
    sys.exit(0 if status == 200 else 1)

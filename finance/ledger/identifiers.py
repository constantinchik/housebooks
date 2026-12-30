"""Readable snapshot IDs; original identities remain available for idempotent imports."""
from copy import deepcopy
import re

ENTITIES = {'transactions': 'T', 'records': 'R', 'items': 'I', 'links': 'L'}
REFERENCE_KEYS = {'id', 'transaction_id', 'record_id', 'record_ids', 'superseded_by',
                  'possible_reversals', 'review_queue'}


def _replace(value, mapping, key=None):
    if isinstance(value, dict):
        return {k: deepcopy(v) if k in {"raw", "provenance", "source", "usage_receipt", "category_answer"}
                else _replace(v, mapping, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace(v, mapping, key) for v in value]
    return mapping.get(value, value) if key in REFERENCE_KEYS and isinstance(value, str) else value


def original_ids(ledger):
    result = deepcopy(ledger)
    mapping = {short: old for group in result.pop('id_map', {}).values() for old, short in group.items()}
    return _replace(result, mapping)


def is_prior_review(record):
    kind = re.sub(r'[^a-z0-9]+', '_', record.get('kind', '').casefold()).strip('_')
    return kind in {'prior_item_review', 'prior_items_review', 'prior_items', 'prior_item'}


def readable_ids(ledger):
    result = original_ids(ledger)
    removed = {r['id'] for r in result.get('records', []) if is_prior_review(r)}
    result['records'] = [r for r in result.get('records', []) if r['id'] not in removed]
    result['links'] = [r for r in result.get('links', []) if r['record_id'] not in removed]
    # Keep items supported by a real receipt even if their former primary was a review record.
    items = []
    for row in result.get('items', []):
        references = list(dict.fromkeys([row['record_id']] + row.get('record_ids', [])))
        references = [r for r in references if r not in removed]
        if not references:
            continue
        row['record_id'] = references[0]
        row['record_ids'] = references
        items.append(row)
    result['items'] = items
    for row in result['items']:
        row.setdefault('category', '')
    for row in result['records']:
        if row.get('superseded_by') in removed:
            row.pop('superseded_by')
    result['review_queue'] = [r for r in result.get('review_queue', []) if r not in removed]
    record_dates = {r['id']: r.get('date') or '' for r in result['records']}
    transaction_dates = {r['id']: r.get('date') or '' for r in result.get('transactions', [])}
    maps = {}
    for name, prefix in ENTITIES.items():
        def date(row):
            if name == 'items':
                return record_dates.get(row.get('record_id'), '')
            if name == 'links':
                return transaction_dates.get(row.get('transaction_id'), '')
            return row.get('date') or ''
        rows = sorted(result.get(name, []), key=lambda row: (date(row), row['id']))
        result[name] = rows
        maps[name] = {row['id']: f'{prefix}{i:04d}' for i, row in enumerate(rows, 1)}
    mapping = {old: short for group in maps.values() for old, short in group.items()}
    result = _replace(result, mapping)
    result['id_map'] = maps
    return result

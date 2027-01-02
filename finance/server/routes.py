"""Every write the web app can ask for, and the few reads that need Python. `handle` runs one of them.

HTTP (internal Docker network only, never published):
  GET  /health                       ledger readable, schema ok (no auth; used by the healthcheck), and how old the newest
                                     backup is (the web app warns the admin; an old backup doesn't make the app unhealthy)
  POST /transactions/preview         what an override would touch, and conflicting known rules
  POST /transactions/override        set category/type (one row or the whole merchant), optional rule
  POST /transactions/clear           restore the automatic category/type of one row
  POST /transactions/review          ask the AI for a name, a category and reasons (finance/sorting/transaction_review.py)
  POST /transactions/rules           every rule that matches a transaction, in order (read)
  POST /transactions/rule-plan|rule  a rule for the merchant in one click: what it would do, and doing it
  POST /groups/create|update|archive|add|remove|merge|archive-many|photo|photo-remove   transaction groups
  POST /people/join|answer|update|share   asking to join, the admin's switches, sharing one's own data
  POST /login/sign-in|sign-out|look-up|accept|password|sign-out-others|invite|code|cancel   password sign-in (finance/household/logins.py)
  POST /uploads/add|account|columns|read|tell|import|dismiss|answer|skip-ai|correct|correct-rows|correct-undo   statements people upload (finance/statements/pipeline.py)
  POST /inventory/archive|restore    a thing that was sold or broke, and its undo
  POST /categories/save|move|removal|remove|restore   The shared budget categories (admin); removal previews
  POST /categories/sort             the AI sorts what a removal left unsorted
  POST /category-check/options|start|read|accept|keep|again|close   look through past transactions for one category
  POST /brands/save|reset                 Logos, colours and names of brands (admin)
  POST /google/start|finish|disconnect|run, /services/status|test|save|ai-connect|ai-disconnect   Gmail and ChatGPT setup
  POST /household/settings           time zone, currencies, live prices, AI models and signing out of Authentik, for everyone (admin)
  POST /rules/save|move|test|apply|remove   a person's categorization rules
  POST /wealth/room                  computed contribution room for one person (read)
  POST /wealth/manual|room-baseline|flow-add|flow-remove|action-create|action-update   Net Worth writes
The caller names the person; what they may read or change is checked here.
"""
import os
from finance.ledger.database import LedgerDB, default_db
from finance.sorting import rules as rules_store
from finance.sorting.rules import DbRules
from finance.household import admin, groups, logins, owners, settings
from finance.sorting import names, transaction_review
from finance.networth import quotes, wealth
from finance.household.groups import GroupError
from finance.networth.wealth import WealthError
from finance.sorting.overrides import UNSET, OverrideError, clear, is_overridden, merchant_ids, override, preview_rule, save_rule


def _value(body, name):
    return body[name] if name in body else UNSET


def _reason(body):
    reason = body.get('reason')
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 300:
        raise OverrideError('A reason (up to 300 characters) is required')
    actor = body.get('actor')
    suffix = f' (web: {actor})' if isinstance(actor, str) and actor and len(actor) <= 100 else ' (web)'
    return reason.strip() + suffix


def _targets(db, body):
    scope = body.get('scope', 'transaction')
    if scope == 'selection':
        ids = body.get('ids')
        if not isinstance(ids, list) or not ids or len(ids) > 2000 or not all(isinstance(i, str) for i in ids):
            raise OverrideError('Select between 1 and 2000 transactions')
        return ids[0], ids, None
    identifier = body.get('id')
    if not isinstance(identifier, str):
        raise OverrideError('A transaction id is required')
    if scope == 'transaction':
        return identifier, [identifier], None
    if scope in ('merchant', 'merchant_rule'):
        key, ids = merchant_ids(db, identifier)
        return identifier, ids, key
    raise OverrideError(f'Unknown scope {scope!r}')


def handle(route, body, db_path=None, lock=None):
    """Pure request handling (tests call this directly). Returns (status, payload).
    The caller holds the write lock, except for /login/*: those routes take `lock` themselves, after hashing."""
    path = db_path or default_db()
    with LedgerDB(path, create=False) as db:
        if route.startswith('/login/'):
            return 200, logins.handle(db, route, body, lock)
        if route == '/people/join':  # the one write someone without a person may make
            return 200, admin.ask_to_join(db, body.get('subject'), body.get('actor'), body.get('name'))
        person = owners.acting_person(db, body)
        if route.startswith(('/people/', '/household/', '/services/', '/google/', '/uploads/')):
            result = _household(db, route, body, person)
            if route == '/uploads/import':
                transaction_review.wake.set()  # what is still unsorted is asked about now
            return 200, result
        # Merchant rules belong to the owner of the row they come from (schema 16).
        rules = DbRules(db, owners.transaction_owner(db, body['id'])) if isinstance(body.get('id'), str) else None
        if route.startswith('/transactions/'):
            identifier, ids, key = _targets(db, body) if route != '/transactions/clear' else (body.get('id'), [body.get('id')], None)
            owners.require_transactions(db, person, [identifier] if isinstance(identifier, str) else [])
            ids = owners.editable_transactions(db, person, ids)  # merchant-wide changes stay inside the person's own rows
        if route == '/transactions/preview':
            result = {'id': identifier, 'ids': ids, 'count': len(ids), 'merchant_key': key}
            if body.get('scope') == 'merchant_rule':
                kind = body.get('kind', 'spending')
                result['rule'] = preview_rule(rules, db, identifier, kind=kind, category=body.get('category'))
            return 200, result
        if route == '/transactions/override':
            reason = _reason(body)
            changed = override(db, ids, kind=_value(body, 'kind'), category=_value(body, 'category'), reason=reason)
            result = {'changed': changed, 'count': len(changed)}
            if body.get('scope') == 'merchant_rule':
                rule = body.get('rule') or {}
                if rule.get('mode') != 'skip':
                    kind = body.get('kind', 'spending')
                    result['rule'] = save_rule(rules, db, identifier, kind=kind, category=body.get('category'),
                                               reason=reason, mode=rule.get('mode'), expected_sha=rule.get('sha256'))
            return 200, result
        if route == '/transactions/rename':
            # transaction: this row; merchant: every row from this merchant now; merchant_rule: the
            # merchant's name, so rows imported later get it too.
            reason = _reason(body)
            scope = body.get('scope', 'transaction')
            if scope == 'merchant_rule':
                result = names.rename_merchant(db, identifier, body.get('name'), reason=reason, person=owners.transaction_owner(db, identifier))
                return 200, {**result, 'count': len(ids)}
            changed = names.rename_transactions(db, ids, body.get('name'), reason=reason)
            return 200, {'changed': changed, 'count': len(changed)}
        if route == '/transactions/review':
            return 200, transaction_review.request(db, identifier)
        if route == '/transactions/rules':
            return 200, transaction_review.rules_for(db, rules, identifier)
        if route in ('/transactions/rule-plan', '/transactions/rule'):
            _, siblings = merchant_ids(db, identifier)
            siblings = owners.editable_transactions(db, person, siblings)
            owners.require_person(db, person, owners.transaction_owner(db, identifier))
            what = {'kind': body.get('kind', 'spending'), 'category': body.get('category')}
            if route == '/transactions/rule-plan':
                return 200, transaction_review.plan_rule(db, rules, identifier, siblings, **what)
            return 200, transaction_review.make_rule(db, rules, identifier, siblings, **what, reason=_reason(body), expected_sha=body.get('sha256'))
        if route == '/transactions/clear':
            reason = _reason(body)
            identifier = body.get('id')
            if not isinstance(identifier, str):
                raise OverrideError('A transaction id is required')
            return 200, {'cleared': clear(db, [identifier], reason=reason)}
        if route.startswith('/accounts/'):
            return 200, _accounts(db, route, body, person)
        if route.startswith('/rules/'):
            target = body.get('person_id') or person
            owners.require_person(db, person, target)
            index, sha, actor = body.get('index'), body.get('sha256'), _actor(body)
            if route == '/rules/remove':
                return 200, rules_store.remove_rule(db, target, index, sha, actor=actor)
            if route == '/rules/save':
                return 200, rules_store.save_rule_at(db, target, index, body.get('rule'), sha, actor=actor)
            if route == '/rules/move':
                return 200, rules_store.move_rule(db, target, index, body.get('to'), sha, actor=actor)
            if route == '/rules/test':
                return 200, rules_store.test_rule(db, target, body.get('rule'), index)
            if route == '/rules/apply':
                return 200, rules_store.apply_rules(db, target, apply=body.get('apply') is True)
            raise ValueError('Unknown rule action')
        if route in ('/categories/save', '/categories/move'):
            from finance.sorting import categories
            if route == '/categories/move':
                return 200, categories.move(db, person, body.get('id'), body.get('to'), actor=_actor(body))
            return 200, categories.save(db, person, body.get('id'), {k: body[k] for k in categories.FIELDS if k in body}, actor=_actor(body))
        if route in ('/categories/removal', '/categories/remove', '/categories/restore', '/categories/sort'):
            from finance.sorting import category_removal
            if route == '/categories/removal':
                return 200, category_removal.preview(db, person, body.get('id'))
            if route == '/categories/remove':
                return 200, category_removal.remove(db, person, body.get('id'), body.get('seen'), move_to=body.get('move_to'), actor=_actor(body))
            if route == '/categories/restore':
                return 200, category_removal.restore(db, person, body.get('id'), actor=_actor(body))
            return 200, category_removal.sort_again(db, person)
        if route.startswith('/category-check/'):  # always the person's own transactions
            from finance.sorting import category_check
            step = route.rsplit('/', 1)[1]
            if step == 'start':
                return 200, category_check.start(db, person, body.get('category'), body.get('from'))
            if step == 'accept':
                return 200, category_check.accept(db, person, body.get('keys'), ids=body.get('ids'), actor=_actor(body))
            if step == 'keep':
                return 200, category_check.keep(db, person, body.get('keys'))
            if step in ('options', 'read', 'again', 'close'):
                return 200, getattr(category_check, step)(db, person)
        if route in ('/brands/save', '/brands/reset'):
            from finance.sorting import brands
            if route == '/brands/reset':
                return 200, brands.reset(db, person, body.get('id'), actor=_actor(body))
            root, data = _image(body) if body.get('data_base64') else (None, None)
            fields = {k: body[k] for k in brands.FIELDS if k in body}
            return 200, brands.save(db, person, body.get('id'), fields, logo=data, root=root, actor=_actor(body))
        if route.startswith('/groups/'):
            return 200, _groups(db, route, body, person)
        if route in ('/inventory/archive', '/inventory/restore'):
            from finance.household import inventory
            item = db.connection.execute('SELECT record_id FROM items WHERE id=?', (body.get('id'),)).fetchone()
            if item is None:
                raise ValueError('Unknown inventory item')
            owners.require_record(db, person, item['record_id'])
            if route == '/inventory/restore':
                inventory.restore_item(db, body['id'], actor=_actor(body))
                return 200, {'id': body['id']}
            return 200, inventory.archive_item(db, body['id'], body.get('reason'), ended_on=body.get('ended_on'),
                                               sold_minor=body.get('sold_minor'), actor=_actor(body))
        if route == '/purchase-mail/link':
            from finance.mail.purchase_import import review_link
            link = db.connection.execute('SELECT record_id, transaction_id FROM links WHERE id=?', (body.get('id'),)).fetchone()
            if link:
                owners.require_transactions(db, person, [link['transaction_id']])
            review_link(db, body.get('id'), body.get('decision'), _reason(body))
            return 200, {'id': body['id']}
        if route == '/purchase-mail/attach':
            from finance.mail.purchase_import import attach_receipt
            owners.require_record(db, person, body.get('id'))
            owners.require_transactions(db, person, [body.get('transaction')])
            return 200, {'id': attach_receipt(db, body.get('id'), body.get('transaction'), _reason(body))}
        if route == '/purchase-mail/trip':
            from finance.mail.purchase_import import review_trip
            owners.require_record(db, person, body.get('id'))
            if body.get('group') not in (None, 'new'):
                owners.require_groups(db, person, [body.get('group')])
            return 200, {'id': review_trip(db, body.get('id'), body.get('group'), _actor(body), person=person)}
        if route.startswith('/wealth/'):
            if route == '/wealth/room':  # a read: view access is enough
                if body.get('subject') is not None:
                    owners.require_visible(db, person, body.get('person_id'))
            else:
                owners.require_person(db, person, body.get('person_id'))
            return 200, _wealth(db, route, body)
        if route == '/transactions/state':
            return 200, {f: is_overridden(db, identifier, f) for f in ('accepted_category', 'kind')}
    return 404, {'error': 'not found'}


def _private_root():
    root = os.environ.get('FINANCE_PRIVATE_DIR', '').strip()
    if not root:
        raise ValueError('Uploads are not configured (FINANCE_PRIVATE_DIR)')
    return root


def _household(db, route, body, person):
    """People and what they may use (admin), sharing, uploaded statements and Google connections (each person's own)."""
    from finance.services import ai
    from finance.mail import google_mail
    from finance.statements import corrections, pipeline, uploads
    actor = _actor(body)
    if route == '/people/answer':
        return admin.answer_request(db, person, body.get('request'), body.get('approve') is True, name=body.get('name'), actor=actor)
    if route == '/people/update':
        result = admin.update_person(db, person, body.get('person_id'), body.get('fields') or {}, actor=actor)
        if (body.get('fields') or {}).get('ai_parsing') is True:
            pipeline.switched_on(db, body['person_id'])
        return result
    if route == '/people/share':
        return admin.share(db, person, body.get('viewer_id'), body.get('level'), actor=actor)
    if route == '/household/settings':
        saved = settings.save(db, person, body.get('fields'), actor=actor)
        quotes.wake.set()
        return saved
    if route == '/household/guide-again':
        return settings.guide_again(db, person, actor=actor)
    if route.startswith('/services/'):
        admin.require_admin(db, person)
        if route == '/services/test':
            return google_mail.check_service(db, body)
        if route in ('/services/ai-connect', '/services/ai-disconnect'):
            try:
                return ai.call('POST', '/login' if route.endswith('-connect') else '/logout', timeout=40)
            except ai.AiError as error:
                raise ValueError(str(error)) from None
        if route == '/services/google-disconnect':
            return google_mail.forget_client(db, actor=actor)
        if route == '/services/jev-disconnect':
            return google_mail.forget_screening_key(db, actor=actor)
        return {**google_mail.services(db), 'ai': ai.status(), 'prices': settings.value('prices').lower() == 'on',
                'settings': {key: settings.value(key) for key in settings.DEFAULTS}} if route == '/services/status' else google_mail.save_services(db, body, actor=actor)
    if route == '/google/start':
        return google_mail.start(db, person, body.get('redirect_uri'))
    if route == '/google/finish':
        return google_mail.finish(db, person, body.get('code'), body.get('state'), actor=actor)
    if route == '/google/disconnect':
        return google_mail.disconnect(db, person, actor=actor)
    if route == '/google/run':
        return google_mail.request_run(db, person)
    if route == '/uploads/add':
        import base64
        try:
            data = base64.b64decode(body.get('data_base64') or '', validate=True)
        except ValueError:
            raise ValueError('The file could not be read') from None
        return pipeline.advance(db, uploads.add(db, person, body.get('account_id'), body.get('filename'), data, _private_root(),
                                                    for_person=body.get('person_id'), actor=actor)['id'])
    if route == '/uploads/answer':
        return pipeline.answer(db, person, body.get('id'), body.get('value'), remember=body.get('remember') is True, skip=body.get('skip') is True, actor=actor)
    upload = uploads.owned(db, person, body.get('id'))['id']
    if route == '/uploads/account':
        account = body.get('account_id')
        if isinstance(body.get('new'), dict):  # the statement's account isn't here yet: add it, then use it
            from finance.household import account_settings
            new = body['new']
            if new.get('plan') in (None, 'CASH_ON_HAND'):
                raise ValueError('Choose what kind of account it is')
            owner = uploads._row(db, upload)['person_id']
            with db.atomic():
                account = account_settings.create_account(db, owner, new.get('name'), new.get('institution'), new.get('plan'), account_type=new.get('type') or None, currency=new.get('currency') or None, actor=actor)
                uploads.assign(db, person, upload, account, actor=actor)
        else:
            uploads.assign(db, person, upload, account, actor=actor)
        return pipeline.account_known(db, owners.main_owner(db, account), upload)
    if route == '/uploads/columns':
        uploads.set_columns(db, upload, body.get('columns'), actor=actor)
        return pipeline.advance(db, upload)
    if route == '/uploads/read':
        uploads.read(db, upload)
        return pipeline.advance(db, upload)
    if route == '/uploads/tell':
        return pipeline.tell(db, upload, body.get('text'))
    if route == '/uploads/correct':
        return corrections.ask_for(db, upload, body.get('text'), actor=actor)
    if route == '/uploads/correct-rows':
        return corrections.decide(db, upload, body.get('apply') is True, actor=actor)
    if route == '/uploads/correct-undo':
        return corrections.undo(db, upload, actor=actor)
    if route == '/uploads/skip-ai':
        return pipeline.stop_waiting(db, upload)
    if route == '/uploads/import':
        return uploads.confirm(db, upload, _private_root(), skip_lookalikes=body.get('skip_lookalikes') is not False, actor=actor)
    if route == '/uploads/dismiss':
        result = uploads.dismiss(db, upload, restore=body.get('restore') is True, actor=actor)
        return pipeline.advance(db, upload) if body.get('restore') is True else result
    raise ValueError('Unknown action')


def _accounts(db, route, body, person):
    from finance.household import account_settings
    actor = _actor(body)
    if route == '/accounts/create':
        return {'id': account_settings.create_account(db, person, body.get('name'), body.get('institution'), body.get('plan'),
                                                      account_type=body.get('type') or None, currency=body.get('currency') or None, actor=actor)}
    account = body.get('account_id')
    if not isinstance(account, str) or account not in owners.editable_accounts(db, person):
        raise owners.AccessError("You can't change this account")
    if route == '/accounts/settings':
        fields = {k: body[k] for k in account_settings.FIELDS if k in body}
        changed = account_settings.set_settings(db, person, account, fields, actor=actor)
        if body.get('plan') and account_settings.set_card_kind(db, person, account, body['plan'], actor=actor):
            changed = sorted([*changed, 'plan'])
        if body.get('currency') and account_settings.set_currency(db, person, account, body['currency'], actor=actor):
            changed = sorted([*changed, 'currency'])
        return {'account_id': account, 'changed': changed}
    if route == '/accounts/image':
        root, data = _image(body)
        return {'account_id': account, 'path': account_settings.save_image(db, person, account, body.get('kind'), data, root, actor=actor)}
    if route == '/accounts/image-remove':
        account_settings.remove_image(db, person, account, body.get('kind'), actor=actor)
        return {'account_id': account}
    raise ValueError('Unknown account action')


def _actor(body):
    actor = body.get('actor')
    return actor if isinstance(actor, str) and 0 < len(actor) <= 100 else 'web'


def _image(body):
    """(private folder, bytes) of an uploaded image."""
    import base64
    root = os.environ.get('FINANCE_PRIVATE_DIR', '').strip()
    if not root:
        raise ValueError('Image uploads are not configured (FINANCE_PRIVATE_DIR)')
    try:
        return root, base64.b64decode(body.get('data_base64') or '', validate=True)
    except ValueError:
        raise ValueError('The image could not be read') from None


def _groups(db, route, body, person=owners.OWNER):
    actor = _actor(body)
    group_id = body.get('id')
    fields = {k: body[k] for k in ('name', 'description', 'color', 'emoji', 'start_date', 'end_date') if k in body}
    touched = [g for g in ([group_id] if isinstance(group_id, str) else []) + list(body.get('groups') or []) if isinstance(g, str)]
    owners.require_groups(db, person, touched)
    if isinstance(body.get('transactions'), list):
        owners.require_transactions(db, person, [t for t in body['transactions'] if isinstance(t, str)])
    if route == '/groups/create':
        return {'id': groups.create(db, actor=actor, person_id=person, transaction_ids=body.get('transactions'), **fields)}
    if route == '/groups/archive-many':
        return {'archived': groups.archive_many(db, body.get('groups'), actor=actor)}
    if route == '/groups/merge':
        return groups.merge(db, group_id, body.get('groups'), actor=actor, name=body.get('name', groups.UNSET))
    if not isinstance(group_id, str):
        raise GroupError('A group id is required')
    if route == '/groups/update':
        return {'id': group_id, 'changed': groups.update(db, group_id, actor=actor, **fields)}
    if route == '/groups/photo':
        root, data = _image(body)
        return {'id': group_id, 'photo': groups.set_photo(db, group_id, data, root, actor=actor)}
    if route == '/groups/photo-remove':
        groups.remove_photo(db, group_id, actor=actor)
        return {'id': group_id}
    if route == '/groups/archive':
        groups.set_archived(db, group_id, bool(body.get('archived', True)), actor=actor)
        return {'id': group_id, 'archived': bool(body.get('archived', True))}
    if route == '/groups/add':
        return {'id': group_id, 'added': groups.add(db, group_id, body.get('transactions'), actor=actor)}
    if route == '/groups/remove':
        return {'id': group_id, 'removed': groups.remove(db, group_id, body.get('transactions'), actor=actor)}
    raise GroupError('Unknown group action')


def _int(body, name, optional=False):
    value = body.get(name)
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise WealthError(f'{name} must be a whole number')
    return value


def _wealth(db, route, body):
    actor = _actor(body)
    person = body.get('person_id')
    if route == '/wealth/room':
        today = body.get('today')
        return wealth.room_summary(db, person, wealth.parse_day(today) if today else None)
    if route == '/wealth/person':
        wealth.set_person(db, person, display_name=body.get('display_name'), actor=actor)
        return {'person_id': person}
    if route == '/wealth/settings':
        changed = wealth.set_settings(db, person, body.get('settings'), actor=actor)
        if 'currency' in changed:
            quotes.wake.set()  # a currency nobody looked in before needs its rates
        return {'changed': changed}
    if route == '/wealth/holding-name':
        wealth.set_holding_name(db, person, body.get('account_id'), body.get('name'), actor=actor)
        return {'account_id': body.get('account_id')}
    if route == '/wealth/credit-limit':
        return wealth.set_credit_limit(db, person, body.get('account_id'), body.get('limit_minor'), body.get('effective_from'),
                                       remove=body.get('remove') is True, actor=actor)
    if route == '/wealth/statement-waiver':
        return wealth.set_statement_waiver(db, person, body.get('account_id'), body.get('period'), body.get('reason'), body.get('note'),
                                           remove=body.get('remove') is True, actor=actor)
    if route == '/wealth/statement-snooze':
        return wealth.set_statement_snooze(db, person, body.get('account_id'), body.get('period'), body.get('until'),
                                           remove=body.get('remove') is True, actor=actor)
    if route == '/wealth/manual':
        wealth.set_manual(db, person, body.get('key'), body.get('value'), body.get('as_of'), actor=actor)
        return {'key': body.get('key')}
    if route == '/wealth/balance':
        return wealth.set_balance(db, person, body.get('account_id'), body.get('as_of'), _int(body, 'amount_minor'),
                                  currency=body.get('currency'), note=body.get('note'), actor=actor)
    if route == '/wealth/cash-on-hand':
        return wealth.set_cash_on_hand(db, person, body.get('currency'), body.get('as_of'), _int(body, 'amount_minor'), actor=actor)
    if route == '/wealth/holding-set':
        fields = {k: body[k] for k in wealth.HOLDING_FIELDS if k in body}
        return {'id': wealth.set_holding(db, person, body.get('id'), actor=actor, **fields)}
    if route == '/wealth/holding-archive':
        wealth.archive_holding(db, person, body.get('id'), body.get('archived', True) is not False, actor=actor)
        return {'id': body.get('id')}
    if route == '/wealth/room-baseline':
        return {'id': wealth.add_room_baseline(db, person, body.get('plan'), _int(body, 'tax_year'), body.get('as_of'),
                                               _int(body, 'amount_minor'), source=body.get('source', 'cra_my_account'),
                                               note=body.get('note'), actor=actor)}
    if route == '/wealth/flow-add':
        return {'id': wealth.add_flow(db, person, body.get('account_id'), body.get('date'), _int(body, 'amount_minor'),
                                      kind=body.get('kind', 'contribution'), payer=body.get('payer', 'self'),
                                      from_account_id=body.get('from_account_id') or None, tax_year=_int(body, 'tax_year', True),
                                      note=body.get('note'), actor=actor)}
    if route == '/wealth/flow-remove':
        wealth.remove_flow(db, person, body.get('id'), actor=actor)
        return {'id': body.get('id')}
    if route == '/wealth/action-create':
        return {'id': wealth.create_action(db, person, body.get('title'), due_date=body.get('due_date'),
                                           due_label=body.get('due_label'), state=body.get('state', 'open'), actor=actor)}
    if route == '/wealth/action-update':
        fields = {k: body[k] for k in ('title', 'due_date', 'due_label', 'state') if k in body}
        return {'id': body.get('id'), 'changed': wealth.update_action(db, person, body.get('id'), actor=actor, **fields)}
    raise WealthError('Unknown wealth action')

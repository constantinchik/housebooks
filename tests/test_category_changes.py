"""Removing, moving and restoring categories, and checking past transactions for one."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

from finance.services import ai
from finance.server import api
from finance.sorting import category_check, category_removal, transaction_review
from finance.networth import wealth
from finance.ledger.database import LedgerDB
from finance.sorting.overrides import clear, is_overridden, override, protected_ids
from finance.household.owners import AccessError
from finance.sorting.rules import DbRules, apply_rules
from finance.networth.wealth import WealthError

FOOD, SHOPPING, DIGITAL, FUN = 'C0002', 'C0003', 'C0004', 'C0005'


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name).resolve() / 'ledger'
        self.db = LedgerDB(self.path)
        self.addCleanup(self.db.close)
        self.db.connection.execute("UPDATE people SET is_admin=1, ai_parsing=1 WHERE id='P0001'")
        self.other = wealth.add_person(self.db, 'Sample Person')
        for account in ('mine', 'theirs'):
            self.db.add_account(account, 'Bank', account)
        self.db.connection.execute("UPDATE account_owners SET person_id=? WHERE account_id='theirs'", (self.other,))
        patcher = mock.patch.object(ai, 'configured', return_value=True)
        patcher.start(); self.addCleanup(patcher.stop)
        self.n = 0

    def add(self, text, category=None, amount='10.00', account='mine', kind='spending', reviewed=False):
        self.n += 1
        return self.db.insert('transactions', {'id': f's{self.n}', 'date': f'2030-01-{self.n:02d}', 'description': text, 'amount': amount, 'currency': 'CAD', 'kind': kind,
                                               'accepted_category': category, 'status': 'classified' if category else 'needs_review', 'raw': {}, 'provenance': []}, account=account, reviewed=reviewed)

    def of(self, *ids):
        return [self.db.connection.execute('SELECT accepted_category FROM transactions WHERE id=?', (i,)).fetchone()[0] for i in ids]

    def rules(self, person='P0001'):
        return [(r.get('merchant') or r.get('pattern'), r.get('category')) for r in DbRules(self.db, person).document()['rules']]

    def remove(self, category=DIGITAL, **more):
        return category_removal.remove(self.db, 'P0001', category, category_removal.preview(self.db, 'P0001', category)['seen'], **more)


class RemovalTests(Base):
    def setUp(self):
        super().setUp()
        self.auto, self.auto2 = self.add('SYN CLOUD', DIGITAL), self.add('SYN HOST', DIGITAL, '-2.50')
        self.hand, self.old = self.add('SYN APP', SHOPPING), self.add('SYN OLD', DIGITAL, reviewed=True)
        self.food, self.their = self.add('SYN FOOD', FOOD), self.add('SYN CLOUD', DIGITAL, account='theirs')
        override(self.db, [self.hand], category=DIGITAL, reason='mine')
        DbRules(self.db, 'P0001').write({'rules': [{'merchant': 'SYN FOOD', 'category': FOOD, 'reason': 'a'}, {'merchant': 'SYN CLOUD', 'category': DIGITAL, 'reason': 'b'},
                                                   {'pattern': '^SYN', 'category': FUN, 'reason': 'c'}, {'merchant': 'SYN HOST', 'category': DIGITAL, 'reason': 'd'}]})
        DbRules(self.db, self.other).write({'rules': [{'merchant': 'THEIR SECRET SHOP', 'category': DIGITAL, 'reason': 'e'}]})

    def test_the_preview_says_what_happens_and_nothing_about_others(self):
        found = category_removal.preview(self.db, 'P0001', DIGITAL)
        self.assertEqual((found['transactions'], found['by_hand'], found['totals'], found['others']), (4, 2, {'CAD': 2750}, {'transactions': 1, 'rules': 1}))
        self.assertEqual([r['merchant'] for r in found['rules']], ['SYN CLOUD', 'SYN HOST'])
        self.assertNotIn('SECRET', json.dumps(found))

    def test_only_an_admin_and_only_what_was_shown(self):
        seen = category_removal.preview(self.db, 'P0001', DIGITAL)['seen']
        for call in (lambda: category_removal.preview(self.db, self.other, DIGITAL), lambda: category_removal.remove(self.db, self.other, DIGITAL, seen), lambda: category_removal.restore(self.db, self.other, DIGITAL)):
            with self.assertRaises(AccessError):
                call()
        override(self.db, [self.food], category=DIGITAL, reason='x')
        with self.assertRaisesRegex(WealthError, 'changed since'):
            category_removal.remove(self.db, 'P0001', DIGITAL, seen)
        for bad in (DIGITAL, 'C0099'):
            with self.assertRaises(WealthError):
                self.remove(move_to=bad)
        self.assertIn(DIGITAL, self.db.categories)

    def test_removing_unsorts_and_restoring_brings_back_what_did_not_change(self):
        rules, before = self.rules(), self.db.monthly()
        self.remove()
        self.assertEqual(self.of(self.auto, self.auto2, self.hand, self.old, self.their, self.food), [None] * 5 + [FOOD])
        self.assertEqual((self.rules(), self.rules(self.other)), ([('SYN FOOD', FOOD), ('^SYN', FUN)], []))
        self.assertEqual(self.db.monthly()[0]['spending'], before[0]['spending'])
        self.assertFalse({self.hand, self.old} & protected_ids(self.db))  # let go, or nothing could ever sort them again
        self.assertFalse(is_overridden(self.db, self.hand, 'accepted_category'))
        with self.assertRaises(ValueError):
            self.db.categories.resolve('Digital')
        override(self.db, [self.auto2], category=FUN, reason='sorted since')
        self.assertEqual(category_removal.restore(self.db, 'P0001', DIGITAL), {'id': DIGITAL, 'transactions': 4, 'rules': 3})
        self.assertEqual(self.of(self.auto, self.auto2, self.hand, self.old, self.their), [DIGITAL, FUN, DIGITAL, DIGITAL, DIGITAL])
        self.assertEqual((self.rules(), len(self.rules(self.other))), (rules, 1))
        self.assertLessEqual({self.hand, self.old, self.auto2}, protected_ids(self.db))
        self.assertNotIn(self.auto, protected_ids(self.db))
        clear(self.db, [self.hand], reason='undo')
        self.assertEqual(self.of(self.hand), [SHOPPING])  # what it was before the person's choice
        with self.assertRaises(WealthError):
            category_removal.restore(self.db, 'P0001', DIGITAL)
        self.remove()  # and again
        self.assertEqual(self.of(self.auto, self.old), [None, None])

    def test_moving_takes_rules_and_hand_choices_along_and_can_be_undone(self):
        rules = self.rules()
        self.remove(move_to=SHOPPING)
        self.assertEqual(self.of(self.auto, self.hand, self.old, self.their), [SHOPPING] * 4)
        self.assertEqual(self.rules(), [(m, SHOPPING if c == DIGITAL else c) for m, c in rules])
        self.assertLessEqual({self.hand, self.old}, protected_ids(self.db))
        self.assertEqual(self.db.categories.resolve('Digital'), SHOPPING)  # an answer on its way follows
        override(self.db, [self.auto], category=FUN, reason='since')
        category_removal.restore(self.db, 'P0001', DIGITAL)
        self.assertEqual(self.of(self.auto, self.hand, self.old), [FUN, DIGITAL, DIGITAL])
        self.assertEqual(self.rules(), rules)
        self.assertIn(self.hand, protected_ids(self.db))

    def test_a_taken_name_blocks_restoring_and_one_category_must_stay(self):
        from finance.sorting import categories
        self.remove()
        categories.save(self.db, 'P0001', FUN, {'name': 'Digital'})
        with self.assertRaisesRegex(WealthError, 'already a category called Digital'):
            category_removal.restore(self.db, 'P0001', DIGITAL)
        for c in [c.id for c in self.db.categories.active][:-1]:
            self.remove(c)
        with self.assertRaisesRegex(WealthError, 'at least one'):
            self.remove(self.db.categories.active[0].id)

    def test_the_ai_leaves_them_alone_until_asked(self):
        fresh = self.add('SYN NEW THING')
        self.db.connection.execute("INSERT INTO transaction_reviews(transaction_id,state,requested_at) VALUES(?,'done','2030')", (self.auto,))
        self.remove()
        waiting = lambda: {r['id'] for groups in transaction_review.unsorted(self.db).values() for g in groups for r in g}
        self.assertEqual(waiting(), {fresh})
        self.assertEqual(category_removal.sort_again(self.db, 'P0001'), {'count': 4})
        self.assertEqual(waiting(), {fresh, self.auto, self.auto2, self.hand, self.old})  # not the other person's
        with self.assertRaises(WealthError):
            category_removal.sort_again(self.db, self.other)

    def test_waiting_uploads_lose_or_follow_it(self):
        c = self.db.connection
        c.execute("INSERT INTO statement_uploads(id,person_id,account_id,filename,path,sha256,media,size,status,detail_json,created_at,updated_at) VALUES(1,'P0001','mine','f','p','s','pdf',1,'imported','{}','2030','2030')")
        c.execute("INSERT INTO upload_questions(id,upload_id,merchant_key,question,detail_json,created_at) VALUES(1,1,'M','?',?,'2030')", (json.dumps({'options': [DIGITAL, FUN, SHOPPING]}),))
        options = lambda: json.loads(c.execute('SELECT detail_json FROM upload_questions').fetchone()[0])['options']
        self.assertEqual(category_removal.preview(self.db, 'P0001', DIGITAL)['waiting'], 1)
        self.remove(move_to=SHOPPING)
        self.assertEqual(options(), [SHOPPING, FUN])
        self.remove(FUN)
        self.assertEqual(options(), [SHOPPING])


class CheckTests(Base):
    def setUp(self):
        super().setUp()
        self.toys = [self.add('SYN TOYS', SHOPPING) for _ in range(3)]
        self.toys.append(self.add('SYN TOYS', FUN))
        self.shoes, self.pat = self.add('SYN SHOES', SHOPPING), self.add('E-TRANSFER SENT PAT SAMPLES', SHOPPING)
        self.their = self.add('SYN TOYS', SHOPPING, account='theirs')
        override(self.db, [self.toys[2]], category=FOOD, reason='x')
        override(self.db, [self.toys[2]], category=SHOPPING, reason='mine')
        self.asked = []
        from finance.sorting import categories
        self.kids = categories.save(self.db, 'P0001', None, {'name': 'Kids', 'meaning': 'Toys and daycare', 'icon': 'baby', 'color': 3})['id']

    def ask(self, prompt, schema):
        self.asked.append(prompt)
        return {'answers': [{'id': i, 'belongs': 'TOYS' in line, 'sure': True, 'why': 'Sells toys.'} for i, line in enumerate(l for l in prompt.split('\n') if l.startswith('{'))]}

    def run_check(self, sources=(SHOPPING,), ask=None):
        category_check.start(self.db, 'P0001', self.kids, list(sources))
        open_db = lambda: LedgerDB(self.path, create=False, upgrade=False)
        while category_check.run_next(open_db, threading.Lock(), ask=ask or self.ask):
            pass
        return category_check.read(self.db, 'P0001')['check']

    def test_only_suggestions_and_only_what_was_picked(self):
        found = self.run_check()
        self.assertEqual({i['key']: (i['state'], len(i['rows'])) for i in found['items']}, {'SYN TOYS': ('move', 3), 'SYN SHOES': ('stay', 1), 'E-TRANSFER SENT PAT SAMPLES': ('unasked', 1)})
        self.assertEqual(self.of(*self.toys, self.shoes), [SHOPPING] * 3 + [FUN, SHOPPING])  # nothing changed yet
        self.assertNotIn('PAT', ''.join(self.asked))
        self.assertIn('Kids: Toys and daycare', self.asked[0])
        self.assertEqual([r['by_hand'] for r in next(i for i in found['items'] if i['key'] == 'SYN TOYS')['rows']], [True, False, False])
        self.assertIsNone(category_check.read(self.db, self.other)['check'])

    def test_accepting_moves_the_merchant_and_its_rule_but_not_hand_choices(self):
        DbRules(self.db, 'P0001').write({'rules': [{'pattern': 'SYN', 'category': SHOPPING, 'reason': 'broad'}]})
        self.run_check()
        self.assertEqual(category_check.accept(self.db, 'P0001', ['SYN TOYS']), {'changed': 3})
        self.assertEqual(self.of(*self.toys, self.shoes, self.their), [self.kids, self.kids, SHOPPING, self.kids, SHOPPING, SHOPPING])
        self.assertEqual(self.rules(), [('SYN TOYS', self.kids), ('SYN', SHOPPING)])
        self.assertEqual(apply_rules(self.db, 'P0001')['changes'], 0)
        self.assertNotIn('SYN TOYS', [i['key'] for i in category_check.read(self.db, 'P0001')['check']['items']])

    def test_accepting_some_transactions_leaves_the_rule_alone(self):
        self.run_check()
        with self.assertRaises(WealthError):
            category_check.accept(self.db, 'P0001', ['SYN TOYS'], ids=[self.shoes])
        category_check.accept(self.db, 'P0001', ['SYN TOYS'], ids=[self.toys[0], self.toys[2]])
        self.assertEqual((self.of(*self.toys), self.rules()), ([self.kids, SHOPPING, self.kids, FUN], []))
        self.assertIn(self.toys[0], protected_ids(self.db))

    def test_a_problem_keeps_the_answers_and_goes_on(self):
        def limit(*_):
            raise ai.AiError('limit')
        failed = self.run_check(ask=limit)
        self.assertEqual((failed['state'], failed['waiting']), ('failed', 2))
        category_check.again(self.db, 'P0001')
        category_check.run_next(lambda: LedgerDB(self.path, create=False, upgrade=False), threading.Lock(), ask=self.ask)
        category_check.run_next(lambda: LedgerDB(self.path, create=False, upgrade=False), threading.Lock(), ask=self.ask)
        self.assertEqual(category_check.read(self.db, 'P0001')['check']['state'], 'ready')

    def test_without_ai_everything_is_listed_to_pick_from(self):
        self.db.connection.execute("UPDATE people SET ai_parsing=0")
        found = self.run_check()
        self.assertEqual(({i['state'] for i in found['items']}, self.asked), ({'unasked'}, []))
        for bad in (([], self.kids), ([self.kids], self.kids), ([SHOPPING], 'C0099'), (['C0099'], self.kids)):
            with self.assertRaises(WealthError):
                category_check.start(self.db, 'P0001', bad[1], bad[0])

    def test_removing_the_category_ends_the_check(self):
        self.run_check()
        self.remove(self.kids)
        self.assertIsNone(category_check.read(self.db, 'P0001')['check'])
        self.assertEqual(api.handle('/category-check/options', {}, self.path)[1]['counts'][SHOPPING], {'merchants': 3, 'transactions': 5})


if __name__ == '__main__':
    unittest.main()

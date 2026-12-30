"""Asking the AI about one transaction again, what it may replace, and the one-click rule. Fake AI, invented merchants."""
import json
import threading
import unittest

from finance.services import ai
from finance.sorting import autoname, transaction_review
from finance.household import groups
from finance.ledger import pg
from finance.sorting.merchants import match_rule, validate_rules
from finance.sorting.overrides import new_rule
from finance.household.owners import AccessError
from finance.sorting.rules import DbRules
from test_household import READER
from test_pipeline import FakeAi, Pipeline

CSV = 'Transaction Date,Details,Money Out,Money In,Balance\n2030-01-05,SYN CAFE 12,10.00,,90.00\n2030-01-06,SYN CAFE 14,10.00,,80.00\n2030-02-03,e-Transfer sent Pat Sample AB12CD,5.00,,75.00\n'


class ReviewTests(Pipeline):
    def setUp(self):
        super().setUp()
        self.allow()
        found = self.upload(self.credit_union, 'a.csv', CSV.encode())
        self.call('sub-sam', '/uploads/columns', id=found['id'], columns=found['guess'])
        self.work(FakeAi())
        self.call('sub-sam', '/uploads/import', id=found['id'])
        with self.db() as db:
            rows = db.connection.execute('SELECT id,description FROM transactions ORDER BY date').fetchall()
            self.one, self.two, self.pat = (r['id'] for r in rows)
            autoname._store(db, self.sam, [('SYN CAFE', 'Syn', True, 'SYN CAFE 12')], 'ai')
        self.prompts = []

    def ask(self, **changes):
        answer = {'name': 'Syn Cafe', 'name_sure': True, 'name_why': 'It says so.', 'choice': 'Food & Drink', 'choice_sure': True, 'choice_why': 'Cafes sell food.', **changes}
        self.call('sub-sam', '/transactions/review', id=self.one)

        def ask(prompt, schema):
            self.prompts.append(prompt)
            if isinstance(changes.get('error'), str):
                raise ai.AiError(changes['error'])
            return {'answers': [{'id': 0, **answer}]}
        self.assertTrue(transaction_review.run_next(self.db, threading.Lock(), ask=ask))
        self.assertFalse(transaction_review.run_next(self.db, threading.Lock(), ask=ask))
        with self.db() as db:
            row = db.connection.execute('SELECT * FROM transaction_reviews WHERE transaction_id=?', (self.one,)).fetchone()
            return row['state'], row['error'] or json.loads(row['result_json'])

    def sorted(self):
        with self.db() as db:
            return {r['id']: (r['kind'], r['accepted_category']) for r in db.connection.execute('SELECT * FROM transactions')}

    def auto(self):
        with self.db() as db:
            return tuple(db.connection.execute("SELECT name,source FROM merchant_auto_names WHERE merchant_key='SYN CAFE'").fetchone())

    def test_an_automatic_name_and_category_are_replaced_with_reasons(self):
        state, result = self.ask()
        self.assertEqual((state, self.auto(), self.sorted()[self.one], self.sorted()[self.two]), ('done', ('Syn Cafe', 'ai'), ('spending', 'C0002'), ('spending', None)))
        self.assertEqual(result['name'], {'value': 'Syn Cafe', 'before': 'Syn', 'outcome': 'changed', 'held': None, 'why': 'It says so.'})
        self.assertEqual((result['type']['outcome'], result['type']['before'], result['type']['why']), ('changed', {'kind': 'spending', 'category': None}, 'Cafes sell food.'))
        with self.db() as db:
            self.assertEqual(tuple(db.connection.execute("SELECT origin,reason FROM corrections WHERE public_id=? ORDER BY id DESC LIMIT 1", (self.one,)).fetchone()), ('ai', 'Cafes sell food.'))
        self.assertEqual(self.ask()[1]['type']['outcome'], 'same')

    def test_a_guess_or_an_unusable_name_changes_nothing(self):
        _, result = self.ask(choice_sure=False, name='Unrelated')
        self.assertEqual((result['type']['outcome'], result['name']['outcome'], self.auto()[0], self.sorted()[self.one]), ('suggested', 'none', 'Syn', ('spending', None)))

    def test_what_people_rules_and_hand_checks_decided_stays(self):
        self.call('sub-sam', '/transactions/override', id=self.one, scope='transaction', kind='spending', category='Fun', reason='x')
        with self.db() as db:
            autoname.correct(db, self.sam, {'SYN CAFE': 'The Syn'}, reason='x')
        _, result = self.ask()
        self.assertEqual((result['type']['outcome'], result['type']['held'], result['name']['outcome'], result['name']['held']), ('suggested', 'you', 'suggested', 'checked'))
        self.assertEqual((self.auto()[0], self.sorted()[self.one]), ('The Syn', ('spending', 'C0005')))
        self.assertNotIn('"others"', self.prompts[-1])
        self.call('sub-sam', '/transactions/clear', id=self.one, reason='x')
        self.call('sub-sam', '/transactions/rename', id=self.one, scope='merchant_rule', name='My cafe', reason='x')
        with self.db() as db:
            DbRules(db, self.sam).write({'rules': [{'merchant': 'SYN CAFE', 'category': 'Shopping', 'reason': 'x'}]})
        _, result = self.ask()
        self.assertEqual((result['type']['held'], result['name']['held'], result['name']['before'], self.sorted()[self.one][1]), ('rule', 'you', 'My cafe', None))

    def test_failures_are_told_and_can_be_retried(self):
        self.assertEqual(self.ask(error='limit'), ('failed', transaction_review.MESSAGES['limit']))
        self.assertEqual(self.ask()[0], 'done')

    def test_who_may_ask_and_about_what(self):
        with self.assertRaises(AccessError):
            self.call('sub-alex', '/transactions/review', id=self.one)
        with self.assertRaisesRegex(ValueError, 'never sent'):
            self.call('sub-sam', '/transactions/review', id=self.pat)
        self.call('sub-sam', '/transactions/review', id=self.one)
        self.call('sub-alex', '/people/update', person_id=self.sam, fields={'ai_parsing': False})
        transaction_review.run_next(self.db, threading.Lock(), ask=lambda *a: self.fail('asked'))
        self.assertEqual(self.count('transaction_reviews', "state='failed'"), 1)
        with self.assertRaisesRegex(ValueError, 'not switched on'):
            self.call('sub-sam', '/transactions/review', id=self.one)

    def test_only_those_who_see_the_account_see_the_answer(self):
        self.ask()
        with self.db() as db:
            db.connection.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {READER}')
        for subject, seen in (('sub-sam', 1), ('sub-alex', 0)):
            connection = pg.connect(pg.resolve(self.path, create=False))
            try:
                connection.execute('BEGIN')
                connection.execute(f'SET LOCAL ROLE {READER}')
                connection.execute("SELECT set_config('finance.subject', ?, true)", (subject,))
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM transaction_reviews').fetchone()[0], seen)
            finally:
                connection.rollback()
                connection.close()

    def test_the_ai_gets_what_is_known_around_it_but_no_people_or_balances(self):
        with self.db() as db:
            c = db.connection
            c.execute("UPDATE transactions SET date='2030-01-06' WHERE id=?", (self.one,))
            c.execute("UPDATE transactions SET date='2030-01-06', amount_minor=30 WHERE id=?", (self.two,))
            c.execute("UPDATE transactions SET date='2030-01-07' WHERE id=?", (self.pat,))
            groups.create(db, name='Coast trip', start_date='2030-01-04', end_date='2030-01-08', person_id=self.sam)
        self.ask()
        facts = json.loads(self.prompts[-1].split('<<<MERCHANTS\n')[1].splitlines()[0])
        self.assertEqual(transaction_review._raw({'export_row': {'Date': '2030-01-06 21:15:00', 'Balance': '601.65', 'City': 'QUIET TOWN', 'Account Number': '5000', 'Note': 'card 5000 1234 5678 9010'}, 'evidence': {'x': 1}}),
                         {'Date': '2030-01-06 21:15:00', 'City': 'QUIET TOWN', 'Note': 'card ••••9010'})
        self.assertEqual((facts['count'], facts['visits'][0]['amount']), (1, '10.00 CAD'))  # the 3% fee is left out
        self.assertEqual([t['name'] for t in facts['trips']], ['Coast trip'])
        self.assertNotIn('Pat', self.prompts[-1])

    def unsorted(self, **changes):
        asked = []

        def ask(prompt, schema):
            asked.append(prompt)
            return {'answers': [{'id': 0, 'name': 'Syn Cafe', 'name_sure': True, 'name_why': 'x', 'choice': 'Food & Drink', 'choice_sure': True, 'choice_why': 'y', **changes}]}
        while transaction_review.run_unsorted(self.db, threading.Lock(), ask=ask):
            pass
        return len(asked)

    def test_unsorted_spending_is_asked_about_once_per_merchant(self):
        self.assertEqual(self.count('upload_questions', "status='open'"), 2)
        self.assertEqual(self.unsorted(), 1)
        self.assertEqual([self.sorted()[i][1] for i in (self.one, self.two, self.pat)], ['C0002', 'C0002', None])
        self.assertEqual(self.count('transaction_reviews', "state='done'"), 2)
        self.assertEqual(self.count('upload_questions', "status='open'"), 1)  # only the person's own transfer is still a question
        self.assertEqual(self.unsorted(), 0)
        self.assertEqual(self.auto(), ('Syn', 'ai'))  # it has a name; only a person asking makes that again

    def test_unsorted_spending_without_a_name_gets_one(self):
        with self.db() as db:
            autoname.redo(db, self.sam)
        self.unsorted()
        self.assertEqual(self.auto(), ('Syn Cafe', 'ai'))

    def test_a_guess_about_unsorted_spending_waits_as_a_suggestion(self):
        self.assertEqual(self.unsorted(choice_sure=False), 1)
        self.assertEqual((self.sorted()[self.one][1], self.count('upload_questions', "status='open'"), self.unsorted()), (None, 2, 0))

    def test_unsorted_spending_waits_when_ai_is_off_or_fails(self):
        self.assertEqual(self.unsorted(choice='Nonsense'), 1)
        self.assertEqual(self.count('transaction_reviews', "state='failed'"), 2)
        with self.db() as db:
            db.connection.execute('DELETE FROM transaction_reviews')
        self.call('sub-alex', '/people/update', person_id=self.sam, fields={'ai_parsing': False})
        self.assertEqual(self.unsorted(), 0)

    def test_matching_rules_are_listed_in_order_and_new_ones_are_in_the_history(self):
        with self.db() as db:
            DbRules(db, self.sam).write({'rules': [{'merchant': 'OTHER', 'category': 'Fun', 'reason': 'x'}, {'pattern': '^SYN', 'category': 'Shopping', 'reason': 'x'}]})
        self.rule(self.plan()['sha256'])
        found = self.call('sub-sam', '/transactions/rules', id=self.one)
        self.assertEqual(([(r['index'], r['rule']['category']) for r in found['rules']], found['by_hand']), ([(1, 'C0002'), (2, 'C0003')], False))
        with self.db() as db:
            self.assertEqual(json.loads(db.connection.execute("SELECT value_json FROM corrections WHERE field='rule' AND public_id=?", (self.one,)).fetchone()[0])['category'], 'C0002')

    def plan(self, category='Food & Drink'):
        return self.call('sub-sam', '/transactions/rule-plan', id=self.one, kind='spending', category=category)

    def rule(self, sha, category='Food & Drink'):
        return self.call('sub-sam', '/transactions/rule', id=self.one, kind='spending', category=category, sha256=sha, reason='AI: cafes')

    def test_one_click_makes_replaces_or_finds_the_rule(self):
        self.ask()
        plan = self.plan()
        self.assertEqual((plan['mode'], plan['changes'], plan['count']), ('append', 1, 2))
        self.assertEqual(self.sorted()[self.two][1], None)  # planning writes nothing
        self.assertEqual(self.rule(plan['sha256'])['changed'], 1)
        self.assertEqual({self.sorted()[i][1] for i in (self.one, self.two)}, {'C0002'})
        self.assertEqual(self.plan()['mode'], 'exists')
        with self.assertRaises(ValueError):
            self.rule(plan['sha256'], 'Fun')  # the rules changed since
        self.assertEqual({self.sorted()[i][1] for i in (self.one, self.two)}, {'C0002'})
        self.call('sub-sam', '/transactions/override', id=self.two, scope='transaction', kind='spending', category='Shopping', reason='x')
        plan = self.plan('Fun')
        self.assertEqual((plan['mode'], plan['current']['category'], plan['changes']), ('replace', 'C0002', 1))
        self.rule(plan['sha256'], 'Fun')
        self.assertEqual([self.sorted()[i][1] for i in (self.one, self.two)], ['C0005', 'C0003'])  # chosen by hand stays

    def test_a_rule_from_padded_statement_text_still_matches(self):
        for text in ('SYN CAFE 12', 'SYN DINER      QUIET TOWN 4', 'SYN 24 BAR   QUIET TOWN'):
            with self.subTest(text):
                rules = validate_rules({'rules': [new_rule(text, 'spending', 'Fun', 'x')]})
                self.assertIsNotNone(match_rule(rules, text))

    def test_a_broader_rule_is_kept_below_the_new_one(self):
        with self.db() as db:
            DbRules(db, self.sam).write({'rules': [{'pattern': '^SYN', 'category': 'Shopping', 'reason': 'x'}]})
        plan = self.plan()
        self.assertEqual(plan['mode'], 'first')
        self.rule(plan['sha256'])
        with self.db() as db:
            self.assertEqual([r['category'] for r in DbRules(db, self.sam).document()['rules']], ['C0002', 'C0003'])


if __name__ == '__main__':
    unittest.main()

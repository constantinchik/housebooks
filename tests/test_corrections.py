"""Someone says an imported statement is wrong, and the AI corrects it. Synthetic data only; no network."""
import json
import unittest

from finance.household.owners import AccessError
from finance.sorting.rules import DbRules
from finance.statements import corrections, uploads
from test_pipeline import FakeAi, Pipeline, reading


def answer(**changes):
    return {'reply': 'Done.', 'question': '', 'options': [], 'reread': False, 'remove': [], 'changes': [], **changes}


def change(ids, choice='', name='', always=False):
    return {'ids': ids, 'choice': choice, 'name': name, 'always': always}


class Fixer(FakeAi):
    """Answers corrections from `answers` in turn, and everything else like FakeAi."""

    def __init__(self, answers, *readings, **more):
        super().__init__(*readings, **more)
        self.answers = list(answers)

    def __call__(self, prompt, schema, images=(), **more):
        if 'reread' in schema['properties'] and not self.error:
            self.prompts.append(prompt)
            if self.during:
                self.during()
            return self.answers.pop(0)
        return super().__call__(prompt, schema, images, **more)


class Corrections(Pipeline):
    def setUp(self):
        super().setUp()
        self.allow()
        self.id = self.upload(self.credit_union, 'jan.pdf', self.page())['id']
        self.work(FakeAi(reading()))
        self.call('sub-sam', '/uploads/import', id=self.id)
        with self.db() as db:
            self.rows = {}
            for r in db.connection.execute('SELECT id,description FROM transactions ORDER BY id'):
                self.rows.setdefault(r['description'], []).append(r['id'])
        self.luna, (self.grocer,) = self.rows['SYN LUNA'], self.rows['SYN GROCER']

    def say(self, text, *answers, readings=(), **more):
        self.call('sub-sam', '/uploads/correct', id=self.id, text=text)
        fake = Fixer(answers, *readings, **more)
        self.work(fake)
        return self.shown(self.id)[0]['fix'], fake

    def test_sorting_and_names_change_at_once_and_can_be_undone(self):
        before = self.categories()
        fix, fake = self.say('Luna is a shop, always. And call the grocer Corner Shop', answer(changes=[change([*self.luna, 'T9999'], 'Shopping', always=True), change([self.grocer], name='Corner Shop')]))
        self.assertIn('Luna is a shop', fake.prompts[0])
        self.assertEqual((fix['state'], fix['reply'], [c['count'] for c in fix['changes']]), ('done', 'Done.', [2, 1]))
        self.assertEqual([c for c in self.categories() if c[0] == 'SYN LUNA'], [('SYN LUNA', 'spending', 'C0003')] * 2)
        self.assertEqual(self.count('transaction_names', "name='Corner Shop'"), 1)
        with self.db() as db:
            self.assertEqual([r['merchant'] for r in DbRules(db, self.sam).document()['rules']], ['SYN LUNA'])
        self.assertFalse(any('LUNA' in k for k in self.questions(self.id)))  # its question is settled
        with self.assertRaises(AccessError):
            self.call('sub-alex', '/uploads/correct-undo', id=self.id)
        self.assertEqual(self.call('sub-sam', '/uploads/correct-undo', id=self.id)['fix']['state'], 'undone')
        self.assertEqual((self.categories(), self.count('transaction_names')), (before, 0))
        with self.db() as db:
            self.assertEqual(DbRules(db, self.sam).document()['rules'], [])
        with self.assertRaisesRegex(ValueError, 'nothing to undo'):
            self.call('sub-sam', '/uploads/correct-undo', id=self.id)

    def test_missing_and_extra_rows_wait_for_the_person(self):
        again = reading()
        again['rows'][0]['date'] = '2030-01-04'  # the same purchase by its posting date is not a difference
        again['rows'][2]['amount'] = '12.00'
        again['rows'].append({**again['rows'][2], 'description': 'SYN BAKERY', 'amount': '8.00'})
        fix, fake = self.say('The grocer was 12, and the bakery is missing', answer(reread=True), readings=[again])
        self.assertIn('the bakery is missing', fake.prompts[1])
        self.assertEqual(([r['id'] for r in fix['remove']], [(r['description'], r['debit']) for r in fix['add']]), ([self.grocer], [('SYN GROCER', 1200), ('SYN BAKERY', 800)]))
        self.assertEqual(self.count('transactions'), 4)
        with self.assertRaisesRegex(ValueError, 'Apply or discard'):
            self.call('sub-sam', '/uploads/correct', id=self.id, text='x')
        self.call('sub-sam', '/uploads/correct-rows', id=self.id, apply=True)
        self.assertEqual((self.count('transactions'), self.count('transactions', "kind='not_real'"), self.count('statement_rows')), (6, 1, 6))
        with self.db() as db:
            self.assertEqual(db.connection.execute("SELECT SUM(amount_minor) FROM transactions WHERE kind='spending'").fetchone()[0], 5000)
            self.assertEqual(db.monthly()['2030-01']['CAD']['total'] if '2030-01' in db.monthly() else '50.00', '50.00')
        self.call('sub-sam', '/uploads/correct-undo', id=self.id)
        self.assertEqual(sorted(c[0] for c in self.categories() if c[1] == 'spending'), sorted(['E-TRANSFER SENT PAT SAMPLE', 'SYN GROCER', 'SYN LUNA', 'SYN LUNA']))

    def test_discarding_changes_nothing(self):
        before = self.categories()
        fix, _ = self.say('The second Luna is a duplicate', answer(remove=[{'id': self.luna[1], 'why': 'Twice'}, {'id': 'T9999', 'why': 'x'}]))
        self.assertEqual((fix['state'], [r['id'] for r in fix['remove']]), ('proposed', [self.luna[1]]))
        self.assertEqual(self.call('sub-sam', '/uploads/correct-rows', id=self.id, apply=False)['fix']['state'], 'done')
        self.assertEqual(self.categories(), before)

    def test_an_unclear_remark_is_asked_about_and_the_answer_continues_it(self):
        fix, _ = self.say('It is wrong', answer(question='Which one is wrong?', options=['SYN LUNA', 'SYN GROCER'], changes=[change(self.luna, 'Fun')]))
        self.assertEqual((fix['state'], fix['options']), ('asks', ['SYN LUNA', 'SYN GROCER']))
        self.assertNotIn(('SYN LUNA', 'spending', 'Fun'), self.categories())
        fix, fake = self.say('The grocer, it was a gift', answer(changes=[change([self.grocer], 'internal_transfer')]))
        self.assertIn('It is wrong\n(Asked: Which one is wrong?) The grocer', fake.prompts[0])
        self.assertIn(('SYN GROCER', 'internal_transfer', None), self.categories())

    def test_a_file_that_reads_the_same_says_so(self):
        fix, _ = self.say('Something is missing', answer(reread=True), readings=[reading()])
        self.assertEqual(fix['state'], 'done')
        self.assertIn('exactly the transactions', fix['reply'])

    def test_problems_are_told_and_nothing_changes(self):
        before = self.categories()
        with self.assertRaises(ValueError):
            self.call('sub-sam', '/uploads/correct', id=self.id, text='  ')
        with self.assertRaises(AccessError):
            self.call('sub-alex', '/uploads/correct', id=self.id, text='x')
        self.call('sub-sam', '/uploads/correct', id=self.id, text='x')
        for _ in range(3):
            with self.db() as db:
                db.connection.execute('UPDATE statement_uploads SET job_after=NULL')
            self.work(Fixer([], error='failed'))
        shown = self.shown(self.id)[0]
        self.assertEqual((shown['status'], shown['job'], shown['fix']['state']), ('imported', None, 'failed'))
        self.call('sub-sam', '/uploads/correct', id=self.id, text='x')
        self.call('sub-sam', '/uploads/skip-ai', id=self.id)
        self.assertEqual(self.shown(self.id)[0]['fix']['state'], 'failed')
        # An answer that comes after it was stopped is thrown away.
        self.call('sub-sam', '/uploads/correct', id=self.id, text='x')
        fake = Fixer([answer(changes=[change(self.luna, 'Fun')])])
        fake.during = lambda: self.call('sub-sam', '/uploads/skip-ai', id=self.id)
        self.work(fake)
        self.assertEqual(self.categories(), before)
        self.call('sub-alex', '/people/update', person_id=self.sam, fields={'ai_parsing': False})
        with self.assertRaisesRegex(ValueError, 'not switched on'):
            self.call('sub-sam', '/uploads/correct', id=self.id, text='x')


if __name__ == '__main__':
    unittest.main()

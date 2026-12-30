"""Automatic merchant names: fixed rules, what the AI may answer, and the worker. Fake AI and invented merchants only."""
import json
import threading
import unittest
from unittest.mock import patch

from finance.services import ai
from finance.sorting import autoname
from test_household import CSV
from test_pipeline import FakeAi, Pipeline


class RuleTests(unittest.TestCase):
    def test_people_trades_and_transfers_are_named_without_ai(self):
        for text, name in (('e-Transfer sent Pat Sample AB12CD', 'Pat Sample'), ('e-Transfer sent Pat Sample ABCDEF', 'Pat Sample'), ('E-TRANSFER SENT PAT SAMPLE', 'Pat Sample'),
                           ('E-TRANSFER 012345678901 PAT SAMPLE', 'Pat Sample'), ('e-Transfer - Autodeposit PAT SAMPLE-JONES 0123456789abcdef0123456789abcdef', 'Pat Sample-Jones'),
                           ('E-TRANSFER', 'e-Transfer'), ('@pat', '@pat'), ('pat@example.com', 'pat@example.com'), ('Bought 0.5 BTC @ CA$100.00', 'Bitcoin purchase'),
                           ('Sold 1.5 ETH @ CA$100.00', 'Ethereum sale'), ('Transfer from Shakepay Inc. to Shakepay Financial Inc. for (Refunded) Card purchase', 'Shakepay card refund transfer'),
                           ('SYN CAFE #12', None), ('SYN MARKET @416', None)):
            with self.subTest(text):
                self.assertEqual(autoname.local_name(text), name)

    def test_only_names_that_come_from_the_text_are_used(self):
        for name, text, sure, result in (('Amazon', 'AMZN MKTP CA*', True, 'Amazon'), ('Nestlé', 'NESTLE Z12', True, 'Nestlé'), ('CORNER BAKERY', 'CORNER BAKERY 12', True, 'Corner Bakery'),
                                         ('IKEA', 'IKEA 12', True, 'IKEA'), ('Transfer to card', 'INTERNET TRANSFER', False, 'Transfer to card'), (' "Corner  Cafe" ', 'CORNER CAFE', True, 'Corner Cafe'), ('Free money', 'CORNER CAFE', True, None),
                                         ('World Choice', 'SP SYNWRLDCO', False, None), ('Synwrldco', 'SP SYNWRLDCO', False, 'Synwrldco'), ('', 'X', True, None),
                                         ('Corner ' * 9, 'CORNER', True, None), ('Corner https://x.test', 'CORNER', True, None)):
            with self.subTest(name):
                self.assertEqual(autoname.clean(name, [text], sure), result)

    def test_a_missing_or_unusable_answer_is_asked_once_more(self):
        asked = []

        def ask(prompt, schema):
            asked.append([json.loads(line) for line in prompt.split('<<<MERCHANTS\n')[1].splitlines() if line.startswith('{')])
            return {'merchants': [{'id': 0, 'name': 'Syn Cafe', 'sure': True}, {'id': 1, 'name': 'Unrelated', 'sure': True}, {'id': 7, 'name': 'Syn', 'sure': True}] if len(asked) == 1 else []}
        found = autoname.propose([{'key': k, 'texts': [k], 'kind': 'spending'} for k in ('SYN CAFE', 'SYN GYM 5000 1234 5678 9010', 'SYN BOOKS')], ask=ask)
        self.assertEqual(found, {'SYN CAFE': ('Syn Cafe', True), 'SYN GYM 5000 1234 5678 9010': (None, False), 'SYN BOOKS': (None, False)})
        self.assertEqual([m['text'] for m in asked[1]], ['SYN GYM ••••9010', 'SYN BOOKS'])


class WorkerTests(Pipeline):
    def setUp(self):
        super().setUp()
        self.namer, self.lines, self.error, self.clock = autoname.Namer(), [], None, 0
        found = self.upload(self.credit_union, 'a.csv', CSV.replace('PAYROLL', 'e-Transfer sent Pat Sample AB12CD').encode())
        self.upload_id = self.call('sub-sam', '/uploads/columns', id=found['id'], columns=found['guess'])['id']

    def ask(self, prompt, schema):
        if self.error:
            raise ai.AiError(self.error)
        lines = [json.loads(line) for line in prompt.split('<<<MERCHANTS\n')[1].splitlines() if line.startswith('{')]
        self.lines += lines
        return {'merchants': [{'id': m['id'], 'name': m['text'].title(), 'sure': True} for m in lines]}

    def name(self):
        while self.namer.run(self.db, threading.Lock(), ask=self.ask, now=lambda: self.clock):
            pass
        with self.db() as db:
            return {r['merchant']: (r['name'], r['source']) for r in autoname.listed(db, self.sam)}

    def test_names_are_made_before_import_once_and_people_stay_here(self):
        person = {'E-TRANSFER SENT PAT SAMPLE': ('Pat Sample', 'rule')}
        self.assertEqual(self.name(), person)  # AI parsing is off
        self.assertEqual(self.lines, [])
        self.allow()
        both = {**person, 'SYN CAFE': ('Syn Cafe', 'ai')}
        self.assertEqual(self.name(), both)
        self.assertEqual([(m['text'], m['type']) for m in self.lines], [('SYN CAFE', 'purchase or fee')])
        self.work(FakeAi())
        self.call('sub-sam', '/uploads/import', id=self.upload_id)
        self.assertEqual(self.name(), both)
        self.assertEqual(len(self.lines), 1)
        with self.db() as db:
            self.assertEqual(autoname.listed(db, 'P0001'), [])

    def test_a_failing_ai_waits_and_never_blocks_the_import(self):
        self.allow()
        self.error = 'limit'
        self.assertNotIn('SYN CAFE', self.name())
        self.work(FakeAi())
        self.assertEqual(self.call('sub-sam', '/uploads/import', id=self.upload_id)['status'], 'imported')
        self.error = None
        self.assertNotIn('SYN CAFE', self.name())  # not yet
        self.clock = 1801
        self.assertIn('SYN CAFE', self.name())

    def test_an_answer_is_dropped_when_ai_is_switched_off_meanwhile(self):
        self.allow()
        real = self.ask

        def ask(prompt, schema):
            self.call('sub-alex', '/people/update', person_id=self.sam, fields={'ai_parsing': False})
            return real(prompt, schema)
        self.namer.run(self.db, threading.Lock(), ask=ask)
        self.assertNotIn('SYN CAFE', self.name())

    def test_corrections_are_logged_and_survive_a_redo(self):
        self.allow()
        self.name()
        with self.db() as db:
            self.assertEqual(autoname.correct(db, self.sam, {'SYN CAFE': 'The Syn Cafe'}, reason='x'), 1)
            self.assertEqual(tuple(db.connection.execute('SELECT target_id,old_name,new_name,person_id FROM name_events').fetchone()), ('SYN CAFE', 'Syn Cafe', 'The Syn Cafe', self.sam))
            with self.assertRaises(ValueError):
                autoname.correct(db, self.sam, {'SYN NOBODY': 'X'}, reason='x')
            self.assertEqual(len(autoname.redo(db, self.sam)), 0)
            db.connection.execute("UPDATE merchant_auto_names SET source='ai' WHERE merchant_key='SYN CAFE'")
            self.assertEqual(len(autoname.redo(db, self.sam, ['SYN CAFE'])), 1)
        self.assertEqual(self.name()['SYN CAFE'], ('Syn Cafe', 'ai'))

    def test_one_spelling_per_name(self):
        with self.db() as db:
            autoname._store(db, self.sam, [('A', 'DAVIDsTEA', True, 'A'), ('B', "David's Tea", True, 'B')], 'ai')
            self.assertEqual({r['name'] for r in autoname.listed(db, self.sam)}, {'DAVIDsTEA'})

    def test_nothing_is_looked_through_again_until_something_changes(self):
        self.name()
        with patch.object(autoname, 'merchants', side_effect=AssertionError):
            self.assertFalse(self.namer.run(self.db, threading.Lock(), ask=self.ask))


if __name__ == '__main__':
    unittest.main()

"""The category list in the ledger: ids everywhere, names at the edges, and the upgrade from names (schema 30)."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from finance.sorting import categories
from finance.ledger import database
from finance.sorting.categories import DEFAULTS, STARTING, Categories, Category
from finance.ledger.database import LedgerDB, restore_backup
from finance.sorting.overrides import automatic_value, clear
from finance.sorting.rules import DbRules
from finance.ledger.schema import MIGRATIONS
from finance.ledger.storage import canonical, prompt

BEFORE = [m for m in MIGRATIONS if m[0] < 30]


class CatalogueTests(unittest.TestCase):
    def test_names_and_ids_resolve_and_unknown_ones_are_refused(self):
        self.assertEqual([STARTING.resolve(v) for v in ('Fun', 'C0005', None, '')], ['C0005', 'C0005', None, None])
        for bad in ('fun?', 'C9999', 5, ['Fun']):
            with self.assertRaises((ValueError, TypeError)):
                STARTING.resolve(bad)

    def test_a_renamed_category_keeps_its_past_and_a_removed_one_its_name(self):
        renamed = Categories([Category('C0002', 'Food', 'Meals', 'utensils', 2)], removed=[DEFAULTS[4]])
        self.assertEqual((renamed.resolve('Food'), renamed.past('Food & Drink')), ('C0002', 'C0002'))
        self.assertEqual((renamed.name('C0005'), renamed.past('Fun'), 'C0005' in renamed), ('Fun', None, False))
        with self.assertRaises(ValueError):
            renamed.resolve('C0005')

    def test_jev_is_asked_exactly_what_it_was_before(self):
        template = prompt('transaction_category')
        self.assertEqual(STARTING.questions(template), template)  # also keeps its cached answers usable


class LedgerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()

    def test_a_new_ledger_starts_with_the_default_list(self):
        with LedgerDB(self.folder / 'new') as db:
            self.assertEqual(db.categories.active, DEFAULTS)
            self.assertEqual(db.connection.execute('SELECT category_list_id FROM people').fetchone()[0], 'L0001')

    def test_the_upgrade_turns_every_stored_name_into_its_id(self):
        path = self.folder / 'old'
        # A database that stopped at schema 29. Not the test template, which is already current.
        with mock.patch.object(database, 'MIGRATIONS', BEFORE):
            url = database.pg.resolve(path, create=True, empty=True)
            with LedgerDB(url) as db:
                self.assertEqual(db.schema_version(), 29)
                c = db.connection
                c.execute("INSERT INTO accounts VALUES('card','Bank','card','ns')")  # add_account writes today's columns
                c.execute("INSERT INTO account_owners(account_id,person_id,share_bp) VALUES('card','P0001',10000)")
                for i, category in enumerate(('Food & Drink', 'Fees & Interest', None, ''), 1):
                    c.execute("INSERT INTO entity_ids VALUES(?,'transactions')", (f'T{i:04d}',))
                    c.execute("INSERT INTO transactions(id,account_id,position,date,description,amount_minor,amount_text,currency,kind,accepted_category,status,raw_json,extra_json,present_json,input_hash,reviewed) "
                              "VALUES(?,'card',?,'2030-01-02','Food & Drink',?,'1.00','CAD','spending',?,'classified','{}','{}','[]','x',0)", (f'T{i:04d}', i, i * 100, category))
                c.execute("INSERT INTO corrections(public_id,field,old_json,value_json,reason,origin,created_at) VALUES('T0002','accepted_category',?,?,'x','human','2030')",
                          (canonical('Fun'), canonical('Fees & Interest')))
                tricky = {'merchant': 'M', 'category': 'Food & Drink', 'reason': 'said "category": "Food & Drink" once'}
                c.execute("INSERT INTO rule_sets VALUES('P0001',?,'2030')", (json.dumps({'about': 'a', 'rules': [tricky, {'pattern': 'Cash', 'kind': 'income', 'reason': 'Cash'}]}, indent=2) + '\n',))
                c.execute("INSERT INTO statement_uploads(id,person_id,account_id,filename,path,sha256,media,size,status,detail_json,created_at,updated_at) VALUES(1,'P0001','card','f','p','s','pdf',1,'ready',?,'2030','2030')",
                          (canonical({'suggestions': {'M': {'choice': 'Food & Drink', 'by': 'ai'}, 'N': {'choice': 'income', 'by': 'ai'}}, 'rows': [{'category': 'Cash', 'description': 'Cash'}]}),))
                c.execute("INSERT INTO upload_questions(id,upload_id,merchant_key,question,detail_json,status,answer,created_at) VALUES(1,1,'Fun','Fun?',?,'answered','Fun','2030')",
                          (canonical({'description': 'Fun', 'options': ['Fun', 'internal_transfer', 'Travel']}),))
                c.execute("INSERT INTO transaction_reviews(transaction_id,state,requested_at,result_json) VALUES('T0001','done','2030',?)",
                          (canonical({'type': {'kind': 'spending', 'category': 'Food & Drink', 'before': {'kind': 'spending', 'category': None}, 'why': 'Fun'}}),))
        with LedgerDB(url) as db:
            c = db.connection
            self.assertEqual([r[0] for r in c.execute('SELECT accepted_category FROM transactions ORDER BY id')], ['C0002', 'C0011', None, None])
            month = db.monthly()[0]
            self.assertEqual((month['categories']['Food & Drink'], month['categories']['Fees & Interest'], month['unclassified'], month['spending']), ('1.00', '2.00', '7.00', '10.00'))
            document = DbRules(db, 'P0001').document()
            self.assertEqual(document['rules'], [{'merchant': 'M', 'category': 'C0002', 'reason': 'said "category": "Food & Drink" once'}, {'pattern': 'Cash', 'kind': 'income', 'reason': 'Cash'}])
            self.assertEqual(db.categories.rules(document, names=True)['rules'][0]['category'], 'Food & Drink')
            detail = json.loads(c.execute('SELECT detail_json FROM statement_uploads').fetchone()[0])
            self.assertEqual(detail, {'suggestions': {'M': {'choice': 'C0002', 'by': 'ai'}, 'N': {'choice': 'income', 'by': 'ai'}}, 'rows': [{'category': 'C0013', 'description': 'Cash'}]})
            answer, asked = c.execute('SELECT answer, detail_json FROM upload_questions').fetchone()
            self.assertEqual((answer, json.loads(asked)), ('C0005', {'description': 'Fun', 'options': ['C0005', 'internal_transfer', 'C0006']}))
            review = json.loads(c.execute('SELECT result_json FROM transaction_reviews').fetchone()[0])['type']
            self.assertEqual((review['category'], review['before']['category'], review['why']), ('C0002', None, 'Fun'))
            # The history is as written, and undoing a change from before still finds its category.
            self.assertEqual(json.loads(c.execute('SELECT old_json FROM corrections').fetchone()[0]), 'Fun')
            self.assertEqual(automatic_value(db, 'T0002', 'accepted_category'), 'C0005')
            clear(db, ['T0002'], reason='undo')
            self.assertEqual(c.execute("SELECT accepted_category FROM transactions WHERE id='T0002'").fetchone()[0], 'C0005')

    def test_a_backup_brings_its_own_categories(self):
        with LedgerDB(self.folder / 'a') as db:
            db.connection.execute("UPDATE categories SET name='Eating' WHERE id='C0002'")
            backup = db.backup(self.folder)
        restore_backup(backup, self.folder / 'b')
        with LedgerDB(self.folder / 'b', create=False) as db:
            self.assertEqual((db.categories.name('C0002'), len(db.categories.active)), ('Eating', 13))
            self.assertEqual(db.categories.resolve('Eating'), 'C0002')

    def test_an_admin_renames_adds_and_reorders(self):
        from finance.household.owners import AccessError
        from finance.server import api
        from finance.networth import wealth
        from finance.networth.wealth import WealthError
        path = self.folder / 'edit'
        full = {'name': ' Kids &  School ', 'meaning': 'Toys, daycare and school trips', 'icon': 'baby', 'color': 3}
        with LedgerDB(path) as db:
            db.connection.execute("UPDATE people SET is_admin=1 WHERE id='P0001'")
            other = wealth.add_person(db, 'Sample Person')
            DbRules(db, 'P0001').write({'rules': [{'merchant': 'SYN CAFE', 'category': 'Food & Drink', 'reason': 'x'}]})
            for call in (lambda: categories.save(db, other, None, full), lambda: categories.move(db, other, 'C0001', 2)):
                with self.assertRaises(AccessError):
                    call()
            for identifier, fields in ((None, {'name': 'Only a name'}), ('C0099', {'name': 'X'}), ('C0001', {}), *((None, {**full, **bad}) for bad in (
                    {'name': 'FUN'}, {'name': 'Food and'[:0]}, {'name': 'x' * 41}, {'name': 'food -- drink'}, {'name': 'Income'}, {'name': 'Needs review'}, {'name': 'C0002'},
                    {'name': '!!!'}, {'meaning': ' '}, {'meaning': 'x' * 301}, {'icon': 'A b'}, {'color': 14}, {'color': True}, {'color': '3'}))):
                with self.assertRaises(WealthError, msg=(identifier, fields)):
                    categories.save(db, 'P0001', identifier, fields)
            self.assertEqual(categories.save(db, 'P0001', None, full), {'id': 'C0014'})
            categories.save(db, 'P0001', 'C0002', {'name': 'Eating'})
            categories.save(db, 'P0001', 'C0002', {'name': 'eating'})  # its own name is not taken
        self.assertEqual(api.handle('/categories/move', {'id': 'C0014', 'to': 0}, path), (200, {'id': 'C0014'}))
        with LedgerDB(path) as db:
            self.assertEqual(db.categories.names[:3], ('Kids & School', 'Housing & Utilities', 'eating'))
            self.assertEqual(db.categories.resolve('Kids & School'), 'C0014')
            self.assertIn('Kids & School', db.categories.questions(prompt('transaction_category'))['category']['criteria'])
            document = db.categories.rules(DbRules(db, 'P0001').document(), names=True)
            self.assertEqual(document['rules'][0]['category'], 'eating')
            DbRules(db, 'P0001').write(document)  # an exported file with new names can be put back
            self.assertEqual(DbRules(db, 'P0001').document()['rules'][0]['category'], 'C0002')
            self.assertEqual([r[0] for r in db.connection.execute("SELECT action FROM wealth_events WHERE entity='category' ORDER BY id")], ['add', 'save', 'save', 'move'])

    def test_the_ledger_refuses_a_category_that_is_not_in_it(self):
        with LedgerDB(self.folder / 'c') as db:
            for bad in ({'merchant': 'X', 'category': 'C0999', 'reason': 'x'}, {'merchant': 'X', 'category': 'Nope', 'reason': 'x'}):
                with self.assertRaises(ValueError):
                    DbRules(db, 'P0001').write({'rules': [bad]})


if __name__ == '__main__':
    unittest.main()

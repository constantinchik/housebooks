"""An upload finds its account by itself, or asks (Slice 10). Invented banks, numbers and amounts only."""
import json
import unittest
from unittest.mock import patch

from finance.statements import identify, uploads
from finance.household.owners import AccessError
from statement_fixtures import Pages, bank, card, wallet
from test_household import CSV, READER
from test_pipeline import FakeAi, Pipeline, reading


def with_header(pages, text, y=10):
    p = Pages()
    p.pages = pages
    page = p.pages[0]
    p.pages = [page]
    p.text(50, y, text)
    p.pages = pages
    return pages


class ReadingTheHeader(unittest.TestCase):
    def test_endings_come_from_labels_and_card_numbers_but_not_from_rows(self):
        p = Pages().page().text(50, 20, 'Account number: 12-34567').text(400, 20, '3 of 4').text(50, 40, 'Card number XXXX XXXX XXXX 4321')
        p.text(50, 60, 'Jan 3 PAYMENT 5000 1234 5678 9010 25.00').text(50, 80, 'Dec 1 2029 to Dec 31 2029').text(50, 100, 'Visa **** 8765')
        self.assertEqual(identify.endings(p.pages), ['4567', '4321', '8765'])

    def test_banks_are_the_same_however_they_are_written(self):
        for a, b in (('RBC-Royal-Bank', 'Royal Bank of Canada'), ('CIBC', 'Canadian Imperial Bank of Commerce'), ('TD', 'TD Canada Trust'), ('Syn Credit Union', 'Syn-Credit-Union')):
            self.assertTrue(identify.same_bank(a, b), (a, b))
        for a, b in (('Simplii Financial, a division of CIBC', 'CIBC'), ('', 'CIBC'), ('Limited', 'TD')):
            self.assertFalse(identify.same_bank(a, b), (a, b))

    def test_the_letterhead_wins_over_a_shop_in_the_rows(self):
        pages = with_header(with_header(bank('cibc-chequing'), 'CIBC Account Statement'), 'WALMART STORE', y=700)
        facts, readable = identify.inspect_pdf(pages)
        self.assertEqual((facts['bank'], facts['plan'], readable), ('CIBC', 'CASH', True))


    def test_a_number_under_its_heading_counts_and_a_payment_to_a_card_does_not(self):
        p = Pages().page().text(400, 20, 'Account number').text(400, 32, '12-34567').text(100, 60, 'TO CARD 4500********8765')
        self.assertEqual(identify.endings(p.pages), ['4567'])


class Finding(Pipeline):
    def add(self, name, content, subject='sub-sam', **more):
        import base64
        return self.call(subject, '/uploads/add', filename=name, data_base64=base64.b64encode(content).decode(), **more)

    def cibc(self, number='', opening='CIBC Account Statement'):
        return self.pdf(with_header(bank('cibc-chequing'), f'{opening} {number}'))

    def test_the_only_account_at_the_bank_is_used_and_its_number_remembered(self):
        chequing, visa = self.account(), self.account('Visa', 'CIBC', 'CARD')
        found = self.add('dec.pdf', self.cibc('Account number 12-34567'))
        self.assertEqual((found['status'], found['account_id'], found['matched']), ('ready', chequing, 'your only CIBC bank account'))
        self.assertEqual(self.shown(found['id'])[1]['account'], ('done', 'Your only CIBC bank account'))
        self.assertEqual(self.count('account_numbers'), 0)  # only what the person confirms is remembered
        self.call('sub-sam', '/uploads/import', id=found['id'])
        self.assertEqual(self.count('account_numbers', f"account_id='{chequing}' AND ending='4567'"), 1)
        self.account('Second', 'CIBC')
        again = self.add('copy.pdf', self.cibc('Account number 12-34567', 'CIBC Statement'))
        self.assertEqual((again['account_id'], again['matched']), (chequing, 'number ending 4567'))
        self.assertNotEqual(again['account_id'], visa)

    def test_another_number_at_the_same_bank_offers_a_new_account(self):
        first = self.account()
        self.call('sub-sam', '/uploads/import', id=self.add('a.pdf', self.cibc('Account number 12-34567'))['id'])
        found = self.add('b.pdf', self.cibc('Account number 12-99999'))
        self.assertEqual((found['status'], found['account_id'], found['likely']), ('needs_account', None, [first]))
        self.assertEqual(found['suggested'], {'institution': 'CIBC', 'plan': 'CASH', 'name': 'CIBC Chequing', 'type': None, 'currency': 'CAD'})
        self.assertEqual(self.shown(found['id'])[1]['account'][0], 'waiting')
        waiting = self.add('c.pdf', self.cibc('Account number 12-99999', 'CIBC Everyday'))
        with self.assertRaises(AccessError):
            self.call('sub-alex', '/uploads/account', id=found['id'], new=found['suggested'])
        with self.assertRaises(ValueError):
            self.call('sub-sam', '/uploads/import', id=found['id'])
        done = self.call('sub-sam', '/uploads/account', id=found['id'], new={**found['suggested'], 'name': 'Bills'})
        self.assertEqual((done['status'], done['matched']), ('ready', 'chosen by you'))
        self.assertEqual(self.count('account_owners', f"account_id='{done['account_id']}' AND person_id='{self.sam}'"), 1)
        other = self.shown(waiting['id'])[0]  # the answer settles the other file too
        self.assertEqual((other['status'], other['account_id'], other['matched']), ('ready', done['account_id'], 'number ending 9999'))

    def test_a_refused_new_account_leaves_nothing_behind(self):
        found = self.add('b.pdf', self.cibc())
        before = self.count('accounts')
        with patch.object(uploads, 'assign', side_effect=ValueError('no')), self.assertRaises(ValueError):
            self.call('sub-sam', '/uploads/account', id=found['id'], new=found['suggested'])
        self.assertEqual(self.count('accounts'), before)

    def test_balances_that_run_on_tell_two_accounts_apart_and_a_contradiction_asks(self):
        a, b = self.account('A'), self.account('B')
        self.assertEqual(self.add('x.pdf', self.cibc())['status'], 'needs_account')
        with self.db() as db:
            for n, (account, closing) in enumerate(((a, 10000), (b, 5000)), start=900):
                db.connection.execute("INSERT INTO sources(id,account_id,kind,period,filename,sha256,archive_path,metadata_json) VALUES(?,?,'Statements','2025-11','n.csv',?,'x','{}')", (n, account, str(n)))
                db.connection.execute("INSERT INTO statement_documents VALUES(?,?,'reviewed-rows','2025-11-01','2025-11-30',?,?,'v')",
                                      (n, account, str(n), json.dumps({'balances': [{'symbol': 'CAD', 'opening': 1, 'closing': closing}]})))
        found = self.add('y.pdf', self.cibc(opening='CIBC Statement'))
        self.assertEqual((found['account_id'], found['matched']), (a, 'balance follows its last statement'))
        self.call('sub-sam', '/accounts/settings', account_id=a, archived=True)
        asked = self.add('z.pdf', self.cibc(opening='CIBC Papers'))
        self.assertEqual((asked['status'], asked['likely']), ('needs_account', [b]))

    def test_the_account_can_be_changed_until_import_and_the_number_moves_along(self):
        a, b = self.account('A'), self.account('B')
        content = self.cibc('Account number 12-34567')
        found = self.add('x.pdf', content)
        self.assertEqual(found['likely'], [a, b])
        self.call('sub-sam', '/uploads/account', id=found['id'], account_id=a)
        moved = self.call('sub-sam', '/uploads/account', id=found['id'], account_id=b)
        self.assertEqual((moved['account_id'], moved['status']), (b, 'ready'))
        self.call('sub-sam', '/uploads/import', id=found['id'])
        with self.db() as db:
            self.assertEqual([tuple(r) for r in db.connection.execute('SELECT account_id, ending FROM account_numbers')], [(b, '4567')])
            self.assertEqual({r[0] for r in db.connection.execute('SELECT DISTINCT account_id FROM transactions')}, {b})
        with self.assertRaisesRegex(ValueError, 'stays'):
            self.call('sub-sam', '/uploads/account', id=found['id'], account_id=a)
        with self.assertRaisesRegex(ValueError, 'already imported to B'):
            self.add('again.pdf', content)

    def test_a_wrong_pick_teaches_nothing(self):
        rbc = self.account('Other', 'RBC')
        found = self.add('x.pdf', self.cibc('Account number 12-34567'))
        self.assertEqual((found['status'], found['likely']), ('needs_account', []))
        wrong = self.call('sub-sam', '/uploads/account', id=found['id'], account_id=rbc)
        self.assertEqual(wrong['status'], 'problem')
        self.assertIn('Choose the right account', wrong['reason'])
        self.assertEqual(self.count('account_numbers'), 0)

    def test_older_imports_teach_the_number_once(self):
        a = self.account('A')
        self.account('B')
        first = self.upload(a, 'x.pdf', self.cibc('Account number 12-34567'))
        self.call('sub-sam', '/uploads/import', id=first['id'])
        with self.db() as db:
            db.connection.execute('DELETE FROM account_numbers')
            month = db.connection.execute('SELECT MAX(period) FROM sources WHERE account_id=?', (a,)).fetchone()[0][:7]
            self.assertEqual(identify.learn_all(db), {'accounts': {a: [['4567', month]]}, 'applied': False})
            self.assertEqual(self.count('account_numbers'), 0)  # a dry run keeps nothing
            self.assertEqual(identify.learn_all(db, apply=True)['accounts'], {a: [['4567', month]]})
            self.assertEqual(self.count('account_numbers'), 1)
            identify.learn(db, a, ['4567'], '2001-01')  # an older statement imported later doesn't move it back
            identify.learn(db, a, ['8888'], '2001-01')
            self.assertEqual(identify.learn_all(db)['accounts'][a], [['4567', month], ['8888', '2001-01']])
            db.connection.execute('DELETE FROM account_numbers')
        found = self.add('y.pdf', self.cibc('Account number 12-34567', 'CIBC Statement'))
        self.assertEqual((found['account_id'], found['matched']), (a, 'number ending 4567'))

    def test_csv_files_are_known_by_their_columns(self):
        a, b = self.account('A', 'Syn Credit Union'), self.account('B', 'Other Union')
        asked = self.add('export.csv', CSV.encode())
        self.assertEqual((asked['status'], asked['suggested']), ('needs_account', None))
        self.assertEqual(set(asked['likely']), {self.credit_union, a, b})
        columns = self.call('sub-sam', '/uploads/account', id=asked['id'], account_id=a)
        self.assertEqual(columns['status'], 'needs_columns')
        self.call('sub-sam', '/uploads/columns', id=asked['id'], columns=columns['guess'])
        self.call('sub-sam', '/uploads/import', id=asked['id'])
        more = self.add('export2.csv', (CSV + '2030-02-09,SYN BOOKS,20.00,,560.00\n').encode())
        self.assertEqual((more['status'], more['account_id'], more['matched']), ('ready', a, 'same columns as before'))
        with self.db() as db:  # two accounts with the same bank's columns: the one that already has these rows
            db.connection.execute('INSERT INTO csv_columns SELECT ?, columns_json, updated_at FROM csv_columns', (b,))
        both = self.add('export3.csv', (CSV + '2030-02-10,SYN BOOKS,20.00,,560.00\n').encode())
        self.assertEqual(both['account_id'], a)

    def test_shakepay_card_and_wallet_find_their_accounts_and_each_other(self):
        card_account, wallet_account = self.account('Card', 'Shakepay', 'PREPAID_CARD'), self.account('Wallet', 'Shakepay', 'CRYPTO')
        first = self.add('card.pdf', self.pdf(card()))
        second = self.add('wallet.pdf', self.pdf(wallet()))
        self.assertEqual((first['account_id'], second['account_id']), (card_account, wallet_account))
        self.assertEqual((first['status'], second['status']), ('problem', 'ready'))
        self.assertEqual(self.shown(first['id'])[0]['status'], 'ready')  # it was only waiting for the other one

    def test_a_statement_the_ai_read_is_read_by_its_parser_once_that_can(self):
        self.allow()
        card_account, wallet_account = self.account('Card', 'Shakepay', 'PREPAID_CARD'), self.account('Wallet', 'Shakepay', 'CRYPTO')
        card_upload = self.add('card.pdf', self.pdf(card()))
        with patch('finance.statements.identify.inspect_pdf', return_value=({'bank': 'Shakepay', 'endings': []}, False)):  # a layout nobody knows yet
            found = self.add('wallet.pdf', self.pdf(wallet()))
            self.work(FakeAi(reading(bank='Shakepay', account_kind='investment', account_ending='')))
            self.assertEqual(self.shown(found['id'])[0]['status'], 'needs_account')
            self.assertIn('proposal', self.shown(found['id'])[0])
        again = self.call('sub-sam', '/uploads/read', id=found['id'])
        self.assertEqual((again['status'], again['account_id'], again['format'], again['with_upload']), ('ready', wallet_account, 'Shakepay wallet', card_upload['id']))
        self.assertNotIn('proposal', again)
        self.assertEqual(self.shown(card_upload['id'])[0]['status'], 'ready')

    def test_a_card_waiting_for_a_wallet_the_ai_read_is_read_by_the_ai_too(self):
        self.allow()
        self.account('Card', 'Shakepay', 'PREPAID_CARD')
        self.account('Wallet', 'Shakepay', 'CRYPTO')
        first = self.add('card.pdf', self.pdf(card()))
        self.assertEqual((first['status'], first['job']), ('problem', None))  # the wallet may still come
        with patch('finance.statements.identify.inspect_pdf', return_value=({'bank': 'Shakepay', 'endings': []}, False)), patch('finance.statements.uploads.FORMATS', ('shakepay-card',)):
            second = self.add('wallet.pdf', self.pdf(wallet()))
            rows = [{'date': '2030-01-03', 'description': 'SYN SHOP', 'amount': '10.00', 'direction': 'out', 'movement': 'purchase'},
                    {'date': '2030-01-03', 'description': 'Transfer from Shakepay', 'amount': '10.00', 'direction': 'in', 'movement': 'own_transfer'}]
            self.work(FakeAi(reading(bank='Shakepay', account_kind='crypto', account_ending=''), *[reading(bank='Shakepay', account_kind='prepaid_card', account_ending='', opening='', closing='', rows=rows)] * 2))
            shown = [self.shown(u['id'])[0] for u in (first, second)]
            self.assertEqual([(s['status'], s['ai']) for s in shown], [('ready', True)] * 2)
            self.assertEqual([r['kind'] for r in shown[0]['rows']], ['spending', 'internal_transfer'])

    def test_a_prepaid_card_set_up_as_a_credit_card_is_still_found(self):
        found = self.add('card.pdf', self.pdf(card())) if self.account('Card', 'Shakepay', 'CARD') else None
        self.assertEqual((found['account_id'], found['matched']), ('shakepay-card', 'your only Shakepay prepaid card'))

    def test_ai_reads_a_statement_whose_account_is_unknown_then_the_person_adds_it(self):
        self.allow()
        self.call('sub-sam', '/accounts/settings', account_id=self.credit_union, archived=True)
        found = self.add('jan.pdf', self.page())
        self.assertEqual((found['status'], found['job'], found['account_id']), ('unreadable', 'queued', None))
        self.work(FakeAi(reading()))
        shown, steps = self.shown(found['id'])
        self.assertEqual((shown['status'], shown['job'], steps['read'][1]), ('needs_account', None, 'Synthetic Credit Union everyday account ending 9010'))
        self.assertEqual(shown['suggested'], {'institution': 'Synthetic Credit Union', 'plan': 'CASH', 'name': 'Synthetic Credit Union Everyday Account', 'type': 'chequing', 'currency': 'CAD'})
        done = self.call('sub-sam', '/uploads/account', id=found['id'], new=shown['suggested'])
        self.assertEqual((done['status'], done['job'], done['new']), ('ready', 'queued', 4))  # not read twice
        self.work(FakeAi())
        self.assertEqual(self.call('sub-sam', '/uploads/import', id=found['id'])['added'], 4)

    def test_ai_finds_the_account_and_a_card_read_as_a_card_is_not_put_on_a_bank_account(self):
        self.allow()
        found = self.add('jan.pdf', self.page())
        self.work(FakeAi(reading()))
        self.assertEqual(self.shown(found['id'])[0]['account_id'], self.credit_union)
        self.call('sub-sam', '/uploads/dismiss', id=found['id'])
        owed = self.add('card.pdf', self.page() + b'\n')
        rows = [{'date': '2030-01-03', 'description': 'SYN GROCER', 'amount': '30.00', 'direction': 'out'}, {'date': '2030-01-05', 'description': 'PAYMENT THANK YOU', 'amount': '80.00', 'direction': 'in'}]
        self.work(FakeAi(reading(rows=rows, account_kind='credit_card', account_ending='1111')))
        self.assertEqual(self.shown(owed['id'])[0]['status'], 'needs_account')
        wrong = self.call('sub-sam', '/uploads/account', id=owed['id'], account_id=self.credit_union)
        self.assertEqual(wrong['status'], 'problem')
        self.assertIn('credit card', wrong['reason'])
        right = self.call('sub-sam', '/uploads/account', id=owed['id'], account_id=self.account('Visa', 'Synthetic Credit Union', 'CARD'))
        self.assertEqual((right['status'], right['closing_minor']), ('ready', 5000))

    def test_when_the_kind_is_unclear_the_person_chooses_and_it_is_read_again(self):
        self.allow()
        found = self.add('jan.pdf', self.page())
        self.work(FakeAi(reading(account_kind='other')))
        shown = self.shown(found['id'])[0]
        self.assertEqual((shown['status'], shown['job']), ('unreadable', None))
        self.assertIn('Choose the account', shown['reason'])
        again = self.call('sub-sam', '/uploads/account', id=found['id'], account_id=self.credit_union)
        self.assertEqual(again['job'], 'queued')
        self.work(FakeAi(reading(account_kind='other')))
        self.assertEqual(self.shown(found['id'])[0]['status'], 'ready')

    def test_uploads_without_an_account_stay_private_and_can_be_dismissed(self):
        found = self.add('x.pdf', self.cibc())
        with self.assertRaises(AccessError):
            self.call('sub-alex', '/uploads/dismiss', id=found['id'])
        with self.assertRaises(AccessError):
            self.add('y.pdf', self.cibc(opening='CIBC Statement'), subject='sub-alex', person_id=self.sam)
        from finance.ledger import pg
        with self.db() as db:
            db.connection.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {READER}')

        def seen(subject, table):
            connection = pg.connect(pg.resolve(self.path, create=False))
            try:
                connection.execute('BEGIN')
                connection.execute(f'SET LOCAL ROLE {READER}')
                connection.execute("SELECT set_config('finance.subject', ?, true)", (subject,))
                return connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
            finally:
                connection.rollback()
                connection.close()
        self.assertEqual((seen('sub-sam', 'statement_uploads'), seen('sub-alex', 'statement_uploads')), (1, 0))
        self.call('sub-sam', '/people/share', viewer_id='P0001', level='edit')
        shared = self.add('z.pdf', self.cibc(opening='CIBC Papers'), subject='sub-alex', person_id=self.sam)
        self.assertEqual(self.count('statement_uploads', f"id={shared['id']} AND person_id='{self.sam}'"), 1)
        self.assertEqual(self.call('sub-sam', '/uploads/dismiss', id=found['id'])['status'], 'dismissed')
        self.assertEqual(self.call('sub-sam', '/uploads/dismiss', id=found['id'], restore=True)['status'], 'needs_account')
        self.call('sub-sam', '/uploads/dismiss', id=found['id'])
        self.add('x.pdf', self.cibc())  # a dismissed file may come back


if __name__ == '__main__':
    unittest.main()

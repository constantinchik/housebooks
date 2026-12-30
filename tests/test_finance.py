import base64
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError, URLError

from finance.ledger.workbook import check_integrity, export
from finance.mail.gmail import GmailReader, decode_message
from finance.services.jev import JevClient, JevError, validate
from finance.mail.linking import link_records
from finance.mail.receipts import parse_message
from finance.mail.screen import screen
from finance.ledger.storage import prompt, read_json
from finance.sorting.transactions import aggregate, import_csv
from seed import month, sorted_rows

ROOT = Path(__file__).resolve().parents[1]


def response(questions, choice=None, noul=0.5):
    answers = {}
    for key, question in questions.items():
        if question['type'] == 'choice':
            selected = choice or next(iter(question['criteria']))
            answers[key] = {'type': 'choice', 'choice': selected, 'confidence': 1.0,
                            'probabilities': {k: float(k == selected) for k in question['criteria']}}
        else:
            answers[key] = {'type': 'noul', 'noul': noul}
    return {'model': 'synthetic-jev', 'answers': answers, 'usage': {'input_tokens': 10, 'output_tokens': 5}}


def message(sender='receipts@uber.com', text=None, **kwargs):
    return dict({'id': 'synthetic-one', 'sender': sender, 'subject': 'Your receipt',
                 'received_at': '2026-10-11T12:00:00+00:00',
                 'text': text or 'Trip ID: trip-123\nDate: 2026-10-10\nTotal: CAD $20.00'}, **kwargs)


class Transactions(unittest.TestCase):
    def setUp(self):
        self.rows = import_csv(ROOT/'fixtures/statement.csv', namespace='test')

    def test_month_signs_settlement_reconciliation(self):
        ledger = sorted_rows(self.rows, {r['id']: 'Shopping' for r in self.rows})
        october, november = ledger['monthly']
        self.assertEqual(october['row_count'], 5)
        self.assertEqual(october['spending'], '24.68')
        self.assertEqual(october['settlement'], '-4001.46')
        self.assertEqual(october['signed_source_total'], '-3976.78')
        self.assertEqual(november['row_count'], 1)
        self.assertTrue(all(r['currency'] == 'CAD' for r in ledger['transactions']))

    def test_invalid_money_rejected(self):
        from finance.sorting.transactions import money
        for value in ('NaN', 'Infinity', '1.001', '$12.00'):
            with self.assertRaises(ValueError):
                money(value)


class Jev(unittest.TestCase):
    def test_retry_cache_and_private_mode(self):
        questions = prompt('email_screen')
        calls, sleeps = [], []
        def transport(payload):
            calls.append(payload)
            if len(calls) == 1:
                raise HTTPError('fake', 429, 'transient', {}, None)
            return response(questions)
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".smoke-") as directory:
            client = JevClient(Path(directory), transport=transport, sleep=sleeps.append)
            first = client.evaluate({'subject': 'synthetic'}, questions)
            second = client.evaluate({'subject': 'synthetic'}, questions)
            self.assertEqual(len(calls), 2)
            self.assertEqual(len(sleeps), 1)
            self.assertEqual(first.receipt['attempts'], 2)
            self.assertTrue(second.receipt['cache_hit'])
            self.assertEqual(next(Path(directory).iterdir()).stat().st_mode & 0o777, 0o600)
            client.evaluate({'subject': 'changed'}, questions)
            self.assertEqual(len(calls), 3)

    def test_strict_coverage_probability_and_no_retry_validation(self):
        questions = prompt('transaction_category')
        bad = response(questions)
        del bad['answers']['category']['probabilities']['Travel']
        with self.assertRaises(JevError):
            validate(bad, questions)
        bad = response(questions)
        bad['answers']['extra'] = {'type': 'noul', 'noul': 1}
        with self.assertRaises(JevError):
            validate(bad, questions)
        bad = response(questions)
        bad['answers']['category']['confidence'] = float('nan')
        with self.assertRaises(JevError):
            validate(bad, questions)
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".smoke-") as directory:
            calls = []
            def invalid(payload):
                calls.append(payload)
                return bad
            with self.assertRaises(JevError):
                JevClient(directory, transport=invalid).evaluate({}, questions)
            self.assertEqual(len(calls), 1)

    def test_permanent_http_not_retried_and_transport_bounded(self):
        questions = prompt('email_screen')
        for error, expected in [(HTTPError('fake', 401, 'secret omitted', {}, None), 1), (URLError('secret omitted'), 3)]:
            calls = []
            def fail(payload):
                calls.append(payload)
                raise error
            with tempfile.TemporaryDirectory(dir=ROOT, prefix=".smoke-") as directory:
                with self.assertRaises(JevError) as caught:
                    JevClient(directory, transport=fail, sleep=lambda _: None).evaluate({}, questions)
                self.assertNotIn('secret omitted', str(caught.exception))
                self.assertEqual(len(calls), expected)


class Screen(unittest.TestCase):
    def test_importance_never_changes_the_route(self):
        questions = prompt('email_screen')
        data = read_json(ROOT/'fixtures/metadata.json')
        responses = {r['id']: response(questions, 'irrelevant', 1) for r in data['messages']}
        for supplied in responses.values():
            supplied['answers']['financial_evidence']['noul'] = 0
        result = screen(data, questions, responses=responses)
        for decision in result['decisions'].values():
            self.assertEqual(decision['route'], 'skip')
            self.assertTrue(decision['attention_review'])

class Receipts(unittest.TestCase):
    def test_amazon_multi_order_repeats_and_inventory(self):
        text = ('Date: 2026-10-10\nCAD\nOrder # 123-1234567-1234567\n'
                '1 x Example Cam 2 4K Webcam Full Listing — CAD $100.00\nTotal: CAD $100.00\n'
                'Order # 123-1234567-1234567\nTrack your order\n'
                'Order # 999-1234567-1234567\n1 x Bananas — CAD $5.00\nTotal: CAD $5.00')
        config = {'durable_items': {'Example Cam 2 4K Webcam Full Listing': {'durable': True, 'name': 'Example Cam 2'}}}
        records = parse_message(message('auto@amazon.ca', text), config)
        self.assertEqual(len(records), 2)
        self.assertEqual([r['amount'] for r in records], ['100.00', '5.00'])
        self.assertEqual(records[0]['items'][0]['name'], 'Example Cam 2')
        self.assertIn('Full Listing', records[0]['items'][0]['description'])
        self.assertEqual(records[1]['items'], [])
        self.assertTrue(all(r['status'] == 'parsed' for r in records))

    def test_skip_suggestions_and_stripe_paid(self):
        skip = parse_message(message('orders@skipthedishes.com', 'Order ID: skip-123\nDate: 2026-10-10\nTotal: CAD $30.00\n2 x Burger — CAD $20.00\nYou might also like: Fries'))[0]
        self.assertEqual(skip['status'], 'parsed')
        self.assertEqual(skip['items'], [])
        stripe = parse_message(message('receipts@stripe.com', 'Merchant: Synthetic Software\nReceipt number: rcpt-123\nDate: 2026-10-10\nAmount paid: USD $12.00'))[0]
        self.assertEqual(stripe['status'], 'parsed')
        self.assertEqual(stripe['currency'], 'USD')

    def test_unsupported_bill_estimate_currency_and_html(self):
        for sender, subject in [('person@example.invalid', 'Your receipt'), ('receipts@uber.com', 'Booking confirmation')]:
            row = parse_message(message(sender, subject=subject))[0]
            if sender.endswith('invalid'):
                self.assertEqual(row['status'], 'needs_review')
                self.assertEqual(row['kind'], 'unsupported')
            else:
                self.assertEqual(row['kind'], 'estimate_booking')
        row = parse_message(message(text='Trip ID: x\nDate: 2026-10-10\nTotal: $20.00'))[0]
        self.assertIsNone(row['currency'])
        self.assertEqual(row['status'], 'needs_review')
        row = parse_message(message(text='', html='<p>Trip ID: x</p><p>Date: 2026-10-10</p><p>Total: CAD $20.00</p>'))[0]
        self.assertEqual(row['amount'], '20.00')

    def test_private_relationships_do_not_infer_gifts(self):
        row = parse_message(message('bank@example.invalid', 'Sender: partner@example.invalid\nMessage: shared groceries', subject='E-transfer'), {'relationships': {'partner@example.invalid': {'role': 'partner'}}})[0]
        self.assertEqual(row['purpose'], 'shared groceries')
        self.assertNotIn('category_override', row)
        row = parse_message(message('bank@example.invalid', 'Sender: landlord@example.invalid', subject='E-transfer'), {'relationships': {'landlord@example.invalid': {'role': 'landlord'}}})[0]
        self.assertEqual(row['purpose'], 'rent')
        self.assertEqual(row['category_override'], 'Housing & Utilities')


class LinkingAndExport(unittest.TestCase):
    def setUp(self):
        self.transaction = {'id': 'txn-one', 'namespace': 'test', 'date': '2026-10-10', 'processed_date': '2026-10-11', 'description': 'UBER trip-123', 'amount': '20.00', 'currency': 'CAD', 'raw': {}, 'provenance': [], 'kind': 'spending', 'status': 'needs_review', 'accepted_category': None}
        self.record = parse_message(message())[0]

    def test_exact_proposed_ambiguous_fx_and_cross_month(self):
        self.assertEqual(link_records([self.transaction], [self.record])[0]['status'], 'matched_reference')
        tx = dict(self.transaction, description='UBER')
        self.assertEqual(link_records([tx], [self.record])[0]['status'], 'proposed')
        tx2 = dict(tx, id='txn-two')
        self.assertTrue(all(l['status'] == 'review_ambiguous' for l in link_records([tx, tx2], [self.record])))
        tx['currency'] = 'USD'
        self.assertEqual(link_records([tx], [self.record])[0]['status'], 'review')
        tx.update(date='2026-11-10', currency='CAD')
        self.assertEqual(link_records([tx], [self.record]), [])
        tx.update(date='2026-10-10', description='UNRELATED')
        self.assertEqual(link_records([tx], [self.record]), [])

    def test_export_readback_and_integrity(self):
        ledger = {'transactions': [self.transaction], 'records': [self.record], 'links': link_records([self.transaction], [self.record]), 'items': [], 'monthly': aggregate([self.transaction])}
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".smoke-") as directory:
            # Untrusted strings must stay text in both formats.
            ledger['transactions'][0]['description'] = '=HYPERLINK("bad")'
            numbers = ROOT/'.venv-numbers/bin/python'
            result = export(ledger, directory, numbers_python=numbers if numbers.exists() else None)
            self.assertTrue(Path(result['xlsx']).is_file())
            if numbers.exists():
                self.assertTrue(Path(result['numbers']).is_file())
            second = export(ledger, directory, existing=result['xlsx'])
            self.assertNotEqual(result['xlsx'], second['xlsx'])
            self.assertTrue(any('backup' in p.name for p in Path(directory).iterdir()))
            from openpyxl import load_workbook
            book = load_workbook(result['xlsx'])
            self.assertEqual(book['Transactions']['D2'].data_type, 's')
            self.assertTrue(book['Links']['B2'].hyperlink.location)
        ledger['links'][0]['record_id'] = 'missing'
        with self.assertRaises(ValueError):
            check_integrity(ledger)


class Gmail(unittest.TestCase):
    def test_read_only_month_pagination_and_mime(self):
        raw = {'id': 'one', 'internalDate': '1790812800000', 'labelIds': ['UNREAD'], 'payload': {'headers': [{'name': 'From', 'value': 'a@example.invalid'}, {'name': 'Subject', 'value': 'test'}], 'parts': [{'mimeType': 'text/plain', 'body': {'data': base64.urlsafe_b64encode(b'synthetic body').decode()}}, {'filename': 'receipt.pdf', 'body': {'attachmentId': 'not-fetched'}}]}}
        calls = []
        def transport(path, parameters):
            calls.append((path, parameters))
            if path == 'messages':
                if 'pageToken' not in parameters:
                    return {'messages': [{'id': 'one'}], 'nextPageToken': 'second'}
                return {'messages': [{'id': 'one'}]}
            return raw
        messages = month(GmailReader('fake', transport), '2026-10', 'UTC')
        self.assertEqual(len(messages), 1)
        self.assertNotIn('text', messages[0])
        decoded = decode_message(raw)
        self.assertEqual(decoded['text'], 'synthetic body')
        self.assertEqual(decoded['attachments_review'][0]['attachment_id'], 'not-fetched')
        self.assertEqual([p for p, _ in calls], ['messages', 'messages', 'messages/one'])


if __name__ == '__main__':
    unittest.main()


class ReviewRegressions(unittest.TestCase):
    def test_amazon_cannot_inherit_another_orders_date(self):
        body = 'Order # 123-1234567-1234567\nDate: 2026-10-01\nTotal: CAD $10.00\nOrder # 999-1234567-1234567\nTotal: CAD $20.00'
        records = parse_message(message('auto@amazon.ca', body))
        self.assertEqual(records[0]['date'], '2026-10-01')
        self.assertIsNone(records[1]['date'])
        self.assertEqual(records[1]['status'], 'needs_review')
        body = 'Date: October 10, 2026\nOrder # 123-1234567-1234567\nTotal: CAD $10.00\nOrder # 999-1234567-1234567\nTotal: CAD $20.00'
        self.assertTrue(all(r['date'] == '2026-10-10' for r in parse_message(message('auto@amazon.ca', body))))

    def test_metadata_types_and_all_item_source_references(self):
        from finance.mail.screen import metadata_rows
        for subject in (None, {}, []):
            with self.assertRaises(ValueError):
                metadata_rows([{'id':'x','sender':'a@example.invalid','subject':subject,'received_at':'2026-10-01'}])
        ledger = {'transactions':[], 'records':[{'id':'r'}], 'items':[{'id':'i','record_id':'r','record_ids':['missing']}]}
        with self.assertRaisesRegex(ValueError, 'Broken item'):
            check_integrity(ledger)


class DateAmbiguityRegression(unittest.TestCase):
    def test_conflicting_or_invalid_order_dates_never_use_preamble(self):
        for dates in ('Date: 2026-10-02\nDate: 2026-10-03', 'Date: not-a-date', 'Date: 2026-10-02\nDate: invalid'):
            body = 'Date: 2026-10-01\nOrder # 123-1234567-1234567\n' + dates + '\nTotal: CAD $20.00'
            record = parse_message(message('auto@amazon.ca', body))[0]
            self.assertIsNone(record['date'])
            self.assertEqual(record['status'], 'needs_review')
            transaction = {'id':'tx','date':'2026-10-01','description':'AMZN 123-1234567-1234567','amount':'20.00','currency':'CAD'}
            self.assertEqual(link_records([transaction], [record])[0]['status'], 'review')
        # Absence alone permits shared evidence; a repeated identical date is not conflicting.
        for dates in ('', 'Date: 2026-10-02\nDate: 2026-10-02'):
            body = 'Date: 2026-10-01\nOrder # 123-1234567-1234567\n' + dates + '\nTotal: CAD $20.00'
            record = parse_message(message('auto@amazon.ca', body))[0]
            self.assertEqual(record['date'], '2026-10-02' if dates else '2026-10-01')
            self.assertEqual(record['status'], 'parsed')

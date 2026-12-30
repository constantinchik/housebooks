"""Offline plumbing and policy regressions; synthetic answers are not live calibration."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from finance.mail.content import evidence_parts, text_body
from finance.mail.gmail import GmailReader
from finance.mail.receipts import parse_message
from finance.mail.screen import metadata_rows, screen
from finance.services.jev import evaluate_many
from finance.ledger.storage import digest, prompt, read_json

ROOT = Path(__file__).resolve().parents[1]


def response(questions, record='irrelevant', financial=0, attention=1, bulk_marketing=0.01):
    values = {'financial_evidence':financial,'attention':attention,'bulk_marketing':bulk_marketing}
    answers = {}
    for key, question in questions.items():
        if question['type']=='choice':
            answers[key]={'type':'choice','choice':record,'confidence':1,
                          'probabilities':{choice:float(choice==record) for choice in question['criteria']}}
        else:
            answers[key]={'type':'noul','noul':values[key]}
    return {'model':'synthetic-only','answers':answers,'usage':{'input_tokens':10,'output_tokens':5}}


class FinancialCalibration(unittest.TestCase):
    def test_synthetic_calibration_examples_and_importance(self):
        fixture=read_json(ROOT/'fixtures/email_screen_calibration.json')
        questions=prompt('email_screen')
        responses={identifier:response(questions, expected['financial_record'], expected['financial_evidence'], expected['attention'], expected['bulk_marketing'])
                   for identifier,expected in fixture['expected_synthetic_answers'].items()}
        result=screen(fixture,questions,responses=responses)
        for identifier,expected in fixture['expected_synthetic_answers'].items():
            decision=result['decisions'][identifier]
            self.assertEqual(decision['route'],expected['route'])
            self.assertEqual(decision['answers']['financial_record']['choice'],expected['financial_record'])
        signin=result['decisions']['synthetic-sign-in']
        self.assertTrue(signin['attention_review'])
        self.assertEqual(signin['route'],'skip')

    def test_title_state_excludes_timestamp_but_metadata_hash_retains_it(self):
        data=[{'id':'x','from':'orders@example.invalid','subject':'Ordered: Synthetic product',
               'internal_ms':1792497600000,'labels':['UNREAD'],'date_header':'ignored'}]
        questions=prompt('email_screen')
        responses={'x':response(questions,'order_confirmation',1)}
        with patch('finance.mail.screen.evaluate_many', wraps=evaluate_many) as evaluate:
            result=screen(data,questions,responses=responses)
        state={'id':'x','sender':'orders@example.invalid','subject':'Ordered: Synthetic product'}
        self.assertEqual(evaluate.call_args.args[0],{'x':state})
        decision=result['decisions']['x']
        self.assertEqual(decision['receipt']['input_hash'],digest(state))
        self.assertEqual(decision['metadata_hash'],digest(metadata_rows(data)['x']))
        changed=deepcopy(data)
        changed[0]['internal_ms']+=1
        second=screen(changed,questions,responses=responses)['decisions']['x']
        self.assertEqual(second['receipt']['input_hash'],decision['receipt']['input_hash'])
        self.assertNotEqual(second['metadata_hash'],decision['metadata_hash'])

    def test_screen_nouls_need_no_criteria_and_validate_complete_answers(self):
        questions=prompt('email_screen')
        for name in ('financial_evidence','attention','bulk_marketing'):
            self.assertEqual(set(questions[name]),{'type','instructions'})
            self.assertEqual(questions[name]['type'],'noul')
        data=[{'id':'x','sender':'a@example.invalid','subject':'Your receipt','received_at':'2026-10-20'}]
        decision=screen(data,questions,responses={'x':response(questions,'paid_receipt',1)})['decisions']['x']
        self.assertEqual(set(decision['answers']),set(questions))
        self.assertEqual(decision['route'],'read_body')

    def test_attention_and_record_type_never_override_financial_routing(self):
        data={'messages':[{'id':'x','sender':'a@example.invalid','subject':'Synthetic','received_at':'2026-10-20T12:00:00Z'}]}
        questions=prompt('email_screen')
        for attention in (0,0.5,1):
            low=screen(data,questions,responses={'x':response(questions,financial=0,attention=attention)})
            high=screen(data,questions,responses={'x':response(questions,'order_confirmation',1,attention)})
            self.assertEqual(low['decisions']['x']['route'],'skip')
            self.assertEqual(high['decisions']['x']['route'],'read_body')
        for record,financial,expected in [('paid_receipt',0,'skip'),('irrelevant',1,'read_body'),('needs_review',0.5,'review')]:
            result=screen(data,questions,responses={'x':response(questions,record,financial)})
            self.assertEqual(result['decisions']['x']['route'],expected)

    def test_legacy_question_snapshot_validates_without_inventing_financial_probability(self):
        questions=prompt('email_screen')
        del questions['financial_evidence']
        for choice in ('order_confirmation','order_update'):
            del questions['financial_record']['criteria'][choice]
        data=[{'id':'x','from':'a@example.invalid','subject':'Your receipt','internal_ms':1792497600000}]
        result=screen(data,questions,responses={'x':response(questions,'paid_receipt',attention=1)})
        decision=result['decisions']['x']
        self.assertEqual(decision['route'],'review')
        self.assertEqual(decision['routing_basis'],'financial_evidence_unavailable')
        self.assertNotIn('financial_evidence',decision['answers'])

    def test_body_fetcher_never_fetches_finance_skip_even_with_include_review(self):
        fixture=read_json(ROOT/'fixtures/email_screen_calibration.json')
        messages=[fixture['messages'][0],fixture['messages'][2]]
        questions=prompt('email_screen')
        decisions=screen(messages,questions,responses={m['id']:response(questions,financial=0,attention=1) for m in messages})
        reader=GmailReader(transport=lambda *args:self.fail('skip must never trigger Gmail GET'))
        self.assertEqual(reader.selected_bodies(messages,decisions,include_review=True),[])


class SuppliedEvidence(unittest.TestCase):
    def setUp(self):
        self.messages=read_json(ROOT/'fixtures/attachment_evidence.json')['messages']

    def test_empty_body_home_depot_supplied_html_attachment(self):
        record=parse_message(self.messages[0])[0]
        self.assertEqual(record['merchant'],'Home Depot')
        self.assertEqual(record['amount'],'22.59')
        self.assertEqual(record['date'],'2026-10-20')
        self.assertEqual(record['status'],'parsed')
        part=record['source']['evidence_part']
        self.assertEqual(part['kind'],'attachment')
        self.assertEqual(part['filename'],'sapwebform.htm')
        self.assertEqual(part['provenance']['source_sha256'],'1'*64)
        self.assertNotEqual(record['source']['content_sha256'],'1'*64)
        self.assertEqual(record['source']['body_sha256'],digest({'text':'','html':''}))

    def test_substantive_html_over_stub_and_script_suppression(self):
        record=parse_message(self.messages[1])[0]
        self.assertEqual(record['amount'],'10.00')
        self.assertEqual(record['source']['evidence_part']['representation'],'html')
        self.assertEqual(record['source']['evidence_part']['selection'],'substantive_html_over_plain_stub')
        selected=text_body(self.messages[1])
        self.assertIn('Total CAD $10.00',selected)
        self.assertNotIn('999.00',selected)
        self.assertNotIn('HTML-capable',selected)

    def test_pdf_text_from_review_entries_provenance_and_body_confirmation(self):
        record=parse_message(self.messages[2])[0]
        self.assertEqual(record['amount'],'17.50')
        self.assertEqual(record['currency'],'USD')
        self.assertEqual(record['source']['evidence_part']['mime_type'],'application/pdf')
        self.assertEqual(record['source']['evidence_part']['provenance']['extraction_method'],'supplied-pdf-text')
        content=text_body(self.messages[2])
        self.assertIn('receipt.pdf',content)
        self.assertIn('Amount paid USD $17.50',content)
        self.assertNotIn('receipt is attached',content)

    def test_eight_supplied_parts_are_independent_idempotent_and_not_downloaded(self):
        attachments=[]
        for index in range(8):
            text=f'Merchant: Synthetic Shop\nReceipt number: R-{index}\nOctober 20, 2026\nAmount paid CAD ${index+1}.00'
            html=index>=5
            attachments.append({'attachment_id':f'a-{index}','filename':f'receipt-{index}.'+('htm' if html else 'pdf'),
                                'mime_type':'text/html' if html else 'application/pdf',
                                'html' if html else 'text':'<p>'+text.replace('\n','</p><p>')+'</p>' if html else text,
                                'path':'/never/open/private-input',
                                'provenance':{'extraction_method':'supplied-html' if html else 'supplied-pdf-text'}})
        message={'id':'eight','sender':'receipts@shop.example.invalid','subject':'Your receipts','received_at':'2026-10-20T15:00:00Z',
                 'text':'Please see attached receipts.','attachments':attachments}
        with patch('pathlib.Path.read_text',side_effect=AssertionError('must not read attachment paths')):
            records=parse_message(message)
        self.assertEqual(len(records),8)
        self.assertEqual(len({r['id'] for r in records}),8)
        self.assertEqual([r['amount'] for r in records],[f'{index+1}.00' for index in range(8)])

    def test_attachment_metadata_enrichment_and_informative_plain_is_retained(self):
        message=deepcopy(self.messages[0])
        message['attachments_review']=[{'attachment_id':'synthetic-hd-html','filename':None,'mime_type':'text/html'}]
        parts,_=evidence_parts(message)
        self.assertEqual(parts[0]['provenance']['filename'],'sapwebform.htm')
        message={'text':'Total: CAD $5.00','html':'<p>Promotional newsletter with much longer text</p>'}
        parts,_=evidence_parts(message)
        self.assertEqual(parts[0]['representation'],'text')
        self.assertEqual(parts[0]['text'],'Total: CAD $5.00')

    def test_missing_text_keeps_attachment_review_metadata_and_invalid_identity_rejects(self):
        message=deepcopy(self.messages[2])
        del message['attachments_review'][0]['text']
        record=parse_message(message)[0]
        self.assertFalse(record['source']['attachments_review'][0]['text_supplied'])
        message['attachments_review'][0].pop('attachment_id')
        message['attachments_review'][0].pop('filename')
        message['attachments_review'][0]['text']='Synthetic receipt'
        with self.assertRaisesRegex(ValueError,'identity|attachment_id'):
            parse_message(message)

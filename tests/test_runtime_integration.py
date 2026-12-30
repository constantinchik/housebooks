"""Integration feedback exercised exclusively with synthetic evidence and fake transport."""
from copy import deepcopy
from datetime import datetime
import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError

from finance.mail.gmail import GmailReader
from finance.mail.linking import link_records
from finance.mail.receipts import parse_message
from finance.mail.screen import metadata_rows, screen
from finance.ledger.storage import digest, prompt, read_json
from seed import month

ROOT = Path(__file__).resolve().parents[1]


def raw_message(identifier='one', labels=None, instant='2026-10-01T04:00:00+00:00'):
    return {'id':identifier, 'internalDate':str(int(datetime.fromisoformat(instant).timestamp()*1000)),
            'labelIds':labels or ['INBOX','UNREAD'], 'payload':{
                'mimeType':'text/plain', 'body':{'data':'c3ludGhldGljIGJvZHk='},
                'headers':[{'name':'From','value':'sender@example.invalid'}, {'name':'Subject','value':'Synthetic receipt'},
                           {'name':'Date','value':'Thu, 1 Oct 2026 00:00:00 -0400'}]}}


def decisions_for(metadata):
    return {'schema_version':1, 'stage':'title_only', 'decisions':{
        identifier:{'id':identifier,'metadata_hash':digest(state),'route':'read_body'}
        for identifier,state in metadata_rows(metadata).items()}}


def http_error(code, reason):
    return HTTPError('synthetic',code,'omitted',{},io.BytesIO(json.dumps({'error':{'errors':[{'reason':reason}]}}).encode()))


class MetadataFirst(unittest.TestCase):
    def test_actual_metadata_alias_and_cli_hash_compatibility(self):
        row = {'id':'one','from':'sender@example.invalid','subject':'Synthetic receipt',
               'internal_ms':1790827200000,'date_header':'header','labels':['INBOX']}
        result = screen({'messages':[row]},prompt('email_screen'))
        state = metadata_rows([row])['one']
        self.assertEqual(state['received_at'],1790827200000)
        self.assertNotIn('labels',state)
        self.assertEqual(result['decisions']['one']['metadata_hash'],digest(state))
        old = dict(id='one',sender='sender@example.invalid',subject='Synthetic receipt',received_at='2026-10-01T04:00:00+00:00')
        self.assertEqual(metadata_rows([old])['one'],old)

    def test_window_bounds_metadata_only_and_exclusions(self):
        calls=[]
        def transport(path,params):
            calls.append((path,params))
            if path=='messages':
                return {'messages':[{'id':'one'},{'id':'sent'},{'id':'too-early'}]}
            if path.endswith('/sent'):
                return raw_message('sent',['SENT'])
            if path.endswith('/too-early'):
                return raw_message('too-early',instant='2026-10-01T03:59:59+00:00')
            return raw_message()
        result=month(GmailReader(transport=transport),'2026-10')
        self.assertEqual([r['id'] for r in result],['one'])
        self.assertTrue(all(p.get('format')=='metadata' for path,p in calls if path!='messages'))
        self.assertIn('-in:sent -in:drafts -in:spam -in:trash',calls[0][1]['q'])
        self.assertNotIn('text',result[0])

    def test_rate_limit_checkpoint_metadata_resume(self):
        calls=[]
        failing=True
        def transport(path,params):
            calls.append((path,params))
            if path=='messages':
                return {'messages':[{'id':'one'},{'id':'two'}]}
            if path.endswith('/two') and failing:
                raise http_error(403,'rateLimitExceeded')
            return raw_message(path.rsplit('/',1)[-1])
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as directory:
            checkpoint=Path(directory)/'metadata-checkpoint.json'
            sleeps=[]
            reader=GmailReader(transport=transport,retries=2,sleep=sleeps.append)
            with self.assertRaisesRegex(RuntimeError,'403'):
                month(reader,'2026-10',checkpoint=checkpoint)
            self.assertEqual(len(sleeps),2)
            self.assertEqual(set(read_json(checkpoint)['messages']),{'one'})
            failing=False
            calls.clear()
            result=month(reader,'2026-10',checkpoint=checkpoint)
            self.assertEqual([path for path,_ in calls],['messages/two'])
            self.assertEqual(len(result),2)
            with self.assertRaisesRegex(ValueError,'scope'):
                month(reader,'2026-11',checkpoint=checkpoint)

    def test_non_rate_403_does_not_retry(self):
        calls=[]
        def transport(path,params):
            calls.append(path)
            raise http_error(403,'domainPolicy')
        with self.assertRaisesRegex(RuntimeError,'403'):
            month(GmailReader(transport=transport,sleep=lambda _:self.fail('unexpected retry')),'2026-10')
        self.assertEqual(len(calls),1)

    def test_only_selected_bodies_recheck_labels_and_resume(self):
        from finance.mail.gmail import decode_metadata
        metadata={'messages':[decode_metadata(raw_message(i)) for i in ('one','two','sent','skip')]}
        decisions=decisions_for(metadata)
        decisions['decisions']['skip']['route']='review'
        calls=[]
        failing=True
        def transport(path,params):
            calls.append((path,params))
            identifier=path.rsplit('/',1)[-1]
            if identifier=='two' and params['format']=='full' and failing:
                raise http_error(403,'userRateLimitExceeded')
            return raw_message(identifier,['SENT'] if identifier=='sent' else None)
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='.smoke-') as directory:
            checkpoint=Path(directory)/'bodies-checkpoint.json'
            reader=GmailReader(transport=transport,retries=0)
            with self.assertRaisesRegex(RuntimeError,'403'):
                reader.selected_bodies(metadata,decisions,checkpoint=checkpoint)
            failing=False
            calls.clear()
            result=reader.selected_bodies(metadata,decisions,checkpoint=checkpoint)
            self.assertEqual([r['id'] for r in result],['one','two'])
            self.assertNotIn(('messages/one',{'format':'full'}),calls)
            self.assertNotIn(('messages/sent',{'format':'full'}),calls)
            self.assertFalse(any(path=='messages/skip' for path,_ in calls))
            self.assertEqual(result[0]['text'],'synthetic body')
            broken=deepcopy(decisions)
            broken['decisions']['one']['metadata_hash']='changed'
            with self.assertRaisesRegex(ValueError,'match'):
                reader.selected_bodies(metadata,broken)

    def test_existing_received_at_decisions_can_select_metadata(self):
        metadata={'messages':[{'id':'one','sender':'sender@example.invalid','subject':'Synthetic receipt','received_at':'2026-10-01T04:00:00+00:00'}]}
        calls=[]
        def transport(path,params):
            calls.append(params['format'])
            return raw_message()
        result=GmailReader(transport=transport).selected_bodies(metadata,decisions_for(metadata))
        self.assertEqual(calls,['metadata','full'])
        self.assertEqual(len(result),1)

class RuntimeReceipts(unittest.TestCase):
    def setUp(self):
        self.messages=read_json(ROOT/'fixtures/runtime_receipts.json')['messages']

    def test_amazon_ordered_multiline_duplicate_blocks_and_inventory(self):
        config={'durable_items':{'Example Cam 2 4K Webcam Full Listing':{'durable':True,'name':'Example Cam 2'},
                                 'USB Cable Full Listing':{'durable':True,'name':'USB Cable'}}}
        records=parse_message(self.messages[0],config)
        self.assertEqual(len(records),2)
        self.assertTrue(all(r['kind']=='order_confirmation' for r in records))
        self.assertEqual([r['amount'] for r in records],['22.59','9.04'])
        self.assertEqual([len(r['items']) for r in records],[1,1])
        self.assertEqual(records[0]['items'][0]['name'],'Example Cam 2')
        self.assertEqual(records[0]['items'][0]['description'],'Example Cam 2 4K Webcam Full Listing')
        self.assertEqual(records[1]['items'][0]['quantity'],2)
        self.assertIsNone(records[0]['date'])
        self.assertEqual(records[0]['approximate_date'],'2026-11-18')
        tx={'id':'tx','date':'2026-11-18','description':'AMZN 123-1234567-1234567','amount':'22.59','currency':'CAD'}
        self.assertEqual(link_records([tx],records)[0]['status'],'review')

    def test_uber_natural_date_unknown_currency_route_identity_and_revision(self):
        original=parse_message(self.messages[1])[0]
        revised=parse_message(self.messages[2])[0]
        self.assertEqual(original['date'],'2026-11-18')
        self.assertEqual(original['amount'],'11.96')
        self.assertEqual(revised['amount'],'14.96')
        self.assertEqual(revised['kind'],'receipt_revision')
        self.assertEqual(original['trip_key'],revised['trip_key'])
        self.assertIsNone(original['reference'])
        messages=deepcopy(self.messages[1:3])
        for m in messages:
            m['text']='CAD\n'+m['text']
        # Same subject/day alone is not a trip identity.
        messages[1]['text']=messages[1]['text'].replace('100 Synthetic Street','Different Pickup')
        self.assertNotEqual(parse_message(messages[0])[0]['trip_key'],parse_message(messages[1])[0]['trip_key'])

    def test_skip_multiline_food_not_inventory(self):
        record=parse_message(self.messages[3],{'durable_items':{'Burger':{'durable':True,'name':'bad policy'}}})[0]
        self.assertEqual(record['amount'],'33.00')
        self.assertEqual(record['currency'],'CAD')
        self.assertEqual(record['date'],'2026-11-18')
        self.assertEqual(record['line_items'],[{'quantity':1,'description':'Burger','line_amount':'12.00'}])
        self.assertEqual(record['items'],[])

    def test_merchant_domain_unknown_currency_and_approximate_date(self):
        record=parse_message(self.messages[4])[0]
        self.assertEqual(record['merchant'],'Synthetic Software')
        self.assertEqual(record['reference'],'1234-5678')
        self.assertEqual(record['amount'],'10.00')
        self.assertIsNone(record['currency'])
        self.assertIsNone(record['date'])
        self.assertEqual(record['date_evidence']['kind'],'received_date_approximate')
        self.assertEqual(record['status'],'needs_review')

    def test_relationships_use_counterparty_not_shared_bank_sender(self):
        config={'relationships':{'Synthetic Partner':{'role':'partner'},'Synthetic Landlord':{'role':'landlord'},
                                 'notify@synthetic-bank.invalid':{'role':'landlord'}}}
        partner=parse_message(self.messages[5],config)[0]
        self.assertEqual(partner['purpose'],'shared groceries')
        self.assertNotIn('category_override',partner)
        landlord=deepcopy(self.messages[5])
        landlord['text']=landlord['text'].replace('Synthetic Partner','Synthetic Landlord')
        landlord=parse_message(landlord,config)[0]
        self.assertEqual(landlord['purpose'],'rent')
        self.assertEqual(landlord['category_override'],'Housing & Utilities')
        unknown=deepcopy(self.messages[5])
        unknown['text']='Sender: Somebody Else\nTotal: CAD $12.00'
        unknown=parse_message(unknown,config)[0]
        self.assertEqual(unknown['purpose'],'')
        self.assertNotIn('relationship_override',unknown)


class AdditionalSafety(unittest.TestCase):
    def test_missing_decisions_never_read_bodies(self):
        from finance.mail.gmail import decode_metadata
        metadata={'messages':[decode_metadata(raw_message())]}
        reader=GmailReader(transport=lambda *args:self.fail('must not access mailbox'))
        with self.assertRaisesRegex(ValueError,'title_only'):
            reader.selected_bodies(metadata,{})
        with self.assertRaisesRegex(ValueError,'cap'):
            reader.selected_bodies(metadata,decisions_for(metadata),max_messages=0)

    def test_changed_metadata_and_all_excluded_labels_block_full_get(self):
        from finance.mail.gmail import decode_metadata
        metadata={'messages':[decode_metadata(raw_message())]}
        for label in ('SENT','DRAFT','SPAM','TRASH'):
            calls=[]
            def transport(path,params):
                calls.append(params['format'])
                return raw_message(labels=[label])
            result=GmailReader(transport=transport).selected_bodies(metadata,decisions_for(metadata))
            self.assertEqual(result,[])
            self.assertEqual(calls,['metadata'])
        def changed(path,params):
            self.assertEqual(params['format'],'metadata')
            raw=raw_message()
            raw['payload']['headers'][1]['value']='Changed subject'
            return raw
        with self.assertRaisesRegex(ValueError,'changed'):
            GmailReader(transport=changed).selected_bodies(metadata,decisions_for(metadata))

    def test_uber_exact_url_identity(self):
        messages=deepcopy(read_json(ROOT/'fixtures/runtime_receipts.json')['messages'][1:3])
        for item in messages:
            item['text']='CAD\n'+item['text'].split('9:00 AM')[0]+'https://riders.uber.com/trips/synthetic-exact-trip'
        self.assertEqual({parse_message(m)[0]['reference'] for m in messages},{'synthetic-exact-trip'})

    def test_natural_dates_and_unsupported_date_do_not_become_approximate(self):
        base=read_json(ROOT/'fixtures/runtime_receipts.json')['messages'][4]
        for text in ('November 18, 2026','Nov 18, 2026','Nov. 18, 2026','Wednesday, November 18, 2026','18 November 2026','Date: 2026-11-18'):
            item=dict(base,text=text+'\nAmount paid $10.00')
            self.assertEqual(parse_message(item)[0]['date'],'2026-11-18')
        record=parse_message(dict(base,text='Date: unknown\nAmount paid $10.00'))[0]
        self.assertIsNone(record['date'])
        self.assertNotIn('approximate_date',record)


class IdentityControls(unittest.TestCase):
    def test_route_local_and_offset_time_agree(self):
        messages=deepcopy(read_json(ROOT/'fixtures/runtime_receipts.json')['messages'][1:3])
        for item in messages:
            item['text']='CAD\n'+item['text']
        messages[1]['text']=messages[1]['text'].replace('9:00 AM\n100 Synthetic Street\n9:15 AM\n200 Example Avenue',
                            'Pickup time: 2026-11-18T14:00:00+00:00\nFrom: 100 Synthetic Street\nTo: 200 Example Avenue')
        messages[0]['received_at']='2026-11-18T17:00:00+00:00'
        records=[parse_message(m)[0] for m in messages]
        self.assertEqual(records[0]['trip_key'],records[1]['trip_key'])

    def test_conflicting_inventory_lines_and_dst_wall_time_stay_review(self):
        message=deepcopy(read_json(ROOT/'fixtures/runtime_receipts.json')['messages'][0])
        message['text']='Order # 123-1234567-1234567\nDate: 2026-11-18\n* Webcam\nQuantity: 1\n19.99 CAD\n* Webcam\nQuantity: 2\n19.99 CAD\nTotal: CAD $22.59'
        record=parse_message(message,{'durable_items':{'Webcam':{'name':'Webcam','durable':True}}})[0]
        self.assertEqual(record['items'],[])
        self.assertTrue(record['inventory_review'])
        self.assertEqual(record['status'],'needs_review')
        uber=deepcopy(read_json(ROOT/'fixtures/runtime_receipts.json')['messages'][1])
        uber['text']=uber['text'].replace('Nov 18, 2026','Nov 1, 2026').replace('9:00 AM','1:30 AM')
        self.assertIsNone(parse_message(uber)[0]['trip_key'])

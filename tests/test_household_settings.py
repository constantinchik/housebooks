"""What the admin sets for everyone, and trying a service before its key is saved. No network."""
import io
import os
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from finance.household import logins, settings
from finance.household.owners import AccessError
from finance.household.zone import default_zone
from finance.mail import google_mail
from finance.services import ai, jev
from test_household import Household


class SettingsTests(Household):
    def setUp(self):
        super().setUp()
        self.addCleanup(settings._chosen.clear)
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {'FINANCE_TIMEZONE': 'America/Toronto', 'FINANCE_QUOTES': 'on'}).start()

    def save(self, subject='sub-alex', **fields):
        return self.call(subject, '/household/settings', fields=fields)

    def test_a_choice_wins_over_the_install_and_can_be_taken_back(self):
        self.assertEqual(str(default_zone()), 'America/Toronto')
        self.assertEqual(self.save(timezone='Europe/Berlin', prices=False)['prices'], 'off')
        self.assertEqual(str(default_zone()), 'Europe/Berlin')
        settings._chosen = {}
        with self.db() as db:
            settings.load(db)  # as after a restart
        self.assertEqual((settings.value('timezone'), settings.value('prices')), ('Europe/Berlin', 'off'))
        self.assertEqual(self.save(timezone='', prices=None), {'timezone': 'America/Toronto', 'prices': 'on', 'ai_model': None, 'ai_small_model': None, 'authentik_sign_out': 'off',
                                                              'currency': 'CAD', 'currencies': '', 'canadian_accounts': 'on'})

    def test_only_the_admin_and_only_known_values(self):
        with self.assertRaises(AccessError):
            self.save('sub-sam', timezone='UTC')
        for bad in ({'timezone': 'Mars/Base'}, {'prices': 'yes'}, {'authentik_sign_out': 'on'}, {'ai_model': '--model'}, {'ai_model': 'a b'}, {'other': 1}, {}):
            with self.assertRaises(ValueError):
                self.save(**bad)

    def test_signing_out_of_authentik_too_is_kept(self):
        self.assertEqual(self.save(authentik_sign_out=True)['authentik_sign_out'], 'on')
        self.assertEqual(self.save(authentik_sign_out=False)['authentik_sign_out'], 'off')

    def test_chosen_models_are_asked(self):
        self.save(ai_model='gpt-9', ai_small_model='gpt-9-mini')
        with patch.object(ai, 'call', return_value={'result': {}}) as call:
            ai.ask('p', {})
            ai.ask_small('p', {})
        self.assertEqual([c.args[2]['model'] for c in call.call_args_list], ['gpt-9', 'gpt-9-mini'])

    def test_the_first_browser_sets_the_zone_only_when_nobody_did(self):
        with patch.dict(os.environ, {'FINANCE_TIMEZONE': 'UTC', 'FINANCE_AUTH': 'password'}), patch.object(logins, '_N', 16), self.db() as db:
            logins.accept(db, logins.nullcontext(), logins.setup_code(db), username='alex', password='a long enough phrase', timezone='Asia/Tokyo')
            self.assertEqual(settings.value('timezone'), 'Asia/Tokyo')
            settings.first_zone(db, 'Asia/Seoul')
            settings.load(db)
            self.assertEqual(settings.value('timezone'), 'Asia/Tokyo')


class ServiceChecks(Household):
    def check(self, **body):
        return self.call('sub-alex', '/services/test', **body)

    def google(self, code):
        def refuse(*_args, **_kwargs):
            error = google_mail.GoogleError('refused')
            error.code = code
            raise error
        return google_mail.check_client('id', 'secret', 'https://home.test/x', call=refuse)

    def test_google_says_which_part_is_wrong(self):
        self.google('invalid_grant')  # it knows the client; only the made-up code is wrong
        for code, text in (('invalid_client', "doesn't know this client"), ('redirect_uri_mismatch', 'redirect URI'), ('server_error', 'refused')):
            with self.assertRaisesRegex(google_mail.GoogleError, text):
                self.google(code)

    def test_a_wrong_jev_key(self):
        def answer(code):
            def opener(*_args, **_kwargs):
                raise HTTPError('u', code, 'm', {}, io.BytesIO(b''))
            return opener
        jev.check_key('k', opener=lambda *_args, **_kwargs: io.BytesIO(b'{}'))
        with self.assertRaisesRegex(jev.JevError, "doesn't accept"):
            jev.check_key('k', opener=answer(401))
        with self.assertRaisesRegex(jev.JevError, 'try again later'):
            jev.check_key('k', opener=answer(503))
        with patch.object(jev, 'urlopen', side_effect=URLError('x')), self.assertRaisesRegex(jev.JevError, "can't be reached"):
            jev.check_key('k', opener=jev.urlopen)

    def test_checks_saved_keys_and_never_saves_one(self):
        with self.assertRaisesRegex(ValueError, 'Enter the key'):
            self.check(service='jev')
        with patch.object(jev, 'check_key') as check:
            self.assertEqual(self.check(service='jev', screening_key='new'), {'works': True})
            self.call('sub-alex', '/services/save', screening_key='saved')
            self.check(service='jev')
        self.assertEqual([c.args[0] for c in check.call_args_list], ['new', 'saved'])
        with self.assertRaises(AccessError):
            self.call('sub-sam', '/services/test', service='jev')

    def test_chatgpt_problems_are_explained(self):
        for code, text in (('limit', 'no use left'), ('not_connected', 'new sign-in'), ('failed', 'no answer')):
            with patch.object(ai, 'ask', side_effect=ai.AiError(code)), self.assertRaisesRegex(ValueError, text):
                self.check(service='chatgpt')
        with patch.object(ai, 'ask', return_value={'ok': True}):
            self.assertEqual(self.check(service='chatgpt'), {'works': True})


del Household  # imported only as a base: its own tests run in test_household

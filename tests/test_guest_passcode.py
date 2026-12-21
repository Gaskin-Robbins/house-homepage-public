import os
import tempfile
import unittest
from unittest import mock

from app import GUEST_COOKIE, create_app


class GuestPasscodeTests(unittest.TestCase):
    passcode = 'fictional code for tests ☀'

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = {
            'TESTING': True,
            'DATA_DIR': directory.name,
            'SESSION_COOKIE_SECURE': True,
        }
        self.app = self.make_app(self.passcode)
        self.client = self.app.test_client()

    def make_app(self, passcode):
        environment = {key: value for key, value in os.environ.items() if key != 'GUEST_PASSCODE'}
        if passcode is not None:
            environment['GUEST_PASSCODE'] = passcode
        with mock.patch.dict(os.environ, environment, clear=True):
            return create_app(self.settings)

    def unlock(self, passcode):
        return self.client.post('/api/guest/unlock', json={'passcode': passcode})

    def login_owner(self):
        csrf = self.client.get('/api/session').json['csrf']
        result = self.client.post('/api/login', json={'password': 'welcome-home'}, headers={'X-CSRF-Token': csrf})
        self.assertEqual(result.status_code, 200)
        return result.json['csrf']

    def test_unset_and_empty_environment_leave_guide_open(self):
        for passcode in (None, ''):
            with self.subTest(passcode=passcode):
                client = self.make_app(passcode).test_client()
                for path in ('/', '/guest'):
                    with client.get(path) as response:
                        self.assertIn(b'id="app"', response.data)
                self.assertEqual(client.get('/guest/card').status_code, 200)
                self.assertEqual(client.get('/api/guide').status_code, 200)
                self.assertIsNone(client.post('/api/guest/unlock', json={}).headers.get('Set-Cookie'))

    def test_locked_guide_and_arrival_card_do_not_expose_details(self):
        for path in ('/', '/guest', '/guest/card'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'id="guest-unlock-form"', response.data)
                self.assertNotIn(b'href="/owner"', response.data)
                self.assertNotIn(self.passcode.encode(), response.data)
        guide = self.client.get('/api/guide')
        self.assertEqual(guide.status_code, 401)
        self.assertEqual(guide.json['code'], 'guest_passcode_required')
        self.assertNotIn(self.passcode.encode(), guide.data)
        self.assertNotIn('wifi', guide.json)
        self.assertEqual(self.client.get('/healthz').status_code, 200)
        for path in ('/static/guest.css', '/static/guest-unlock.js'):
            response = self.client.get(path)
            response.close()
            self.assertEqual(response.status_code, 200)

    def test_wrong_code_is_throttled_without_blocking_owner_sign_in(self):
        clock = mock.Mock(return_value=100)
        with mock.patch('app.time.monotonic', clock):
            for _ in range(10):
                response = self.unlock('incorrect')
                self.assertEqual(response.status_code, 401)
                self.assertIn("isn't right", response.json['error'])
                self.assertIsNone(response.headers.get('Set-Cookie'))
            self.assertEqual(self.unlock(self.passcode).status_code, 429)
            self.assertEqual(self.client.get('/api/guide').status_code, 401)
            self.login_owner()
            clock.return_value += 60
            self.assertEqual(self.unlock(self.passcode).status_code, 200)

    def test_unlock_only_accepts_json(self):
        path = '/api/guest/unlock'
        self.assertEqual(self.client.post(path, data={'passcode': self.passcode}).status_code, 415)
        self.assertEqual(self.client.post(path, json={'passcode': 123}).status_code, 400)
        self.assertEqual(self.client.get('/api/guide').status_code, 401)

    def test_guest_cookie_unlocks_only_guest_routes_and_can_be_locked(self):
        response = self.unlock(self.passcode)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        cookie = self.client.get_cookie(GUEST_COOKIE)
        self.assertTrue(cookie.http_only and cookie.secure)
        self.assertEqual(cookie.same_site, 'Strict')
        self.assertEqual(cookie.max_age, 12 * 60 * 60)
        self.assertIsNone(self.client.get_cookie(self.app.config['SESSION_COOKIE_NAME']))
        self.assertEqual(self.client.get('/api/guide').status_code, 200)
        with self.client.get('/guest') as page:
            self.assertIn(b'id="app"', page.data)
        self.assertNotIn(b'id="guest-unlock-form"', self.client.get('/guest/card').data)

        public = {'/api/session', '/api/login', '/api/guide', '/api/weather', '/api/guest/unlock', '/api/guest/lock'}
        for rule in self.app.url_map.iter_rules():
            if not rule.rule.startswith('/api/') or rule.rule in public:
                continue
            path = rule.build({name: '1' for name in rule.arguments}, append_unknown=False)[1]
            for method in rule.methods - {'OPTIONS', 'HEAD'}:
                with self.subTest(method=method, path=path):
                    self.assertEqual(self.client.open(path, method=method, json={}).status_code, 401)
        self.assertEqual(self.client.get('/api/session').json['role'], 'guest')

        self.assertEqual(self.client.post('/api/guest/lock', json={}).status_code, 200)
        self.assertIsNone(self.client.get_cookie(GUEST_COOKIE))
        self.assertEqual(self.client.get('/api/guide').status_code, 401)

    def test_guest_cookie_is_signed_expiring_and_bound_to_passcode(self):
        with mock.patch('itsdangerous.timed.time.time', return_value=100):
            self.unlock(self.passcode)
        value = self.client.get_cookie(GUEST_COOKIE).value
        self.client.set_cookie(self.app.config['SESSION_COOKIE_NAME'], value)
        with mock.patch('itsdangerous.timed.time.time', return_value=101):
            self.assertEqual(self.client.get('/api/devices').status_code, 401)
            self.assertEqual(self.client.get('/api/guide').status_code, 200)
            rotated = self.make_app('replacement test code').test_client()
            rotated.set_cookie(GUEST_COOKIE, value)
            self.assertEqual(rotated.get('/api/guide').status_code, 401)
            self.client.set_cookie(GUEST_COOKIE, value + 'x')
            self.assertEqual(self.client.get('/api/guide').status_code, 401)
        self.client.set_cookie(GUEST_COOKIE, value)
        with mock.patch('itsdangerous.timed.time.time', return_value=100 + 12 * 3600 + 1):
            self.assertEqual(self.client.get('/api/guide').status_code, 401)

    def test_owner_bypasses_gate_without_guest_cookie(self):
        with self.client.get('/owner') as page:
            self.assertIn(b'id="app"', page.data)
        csrf = self.login_owner()
        self.assertIsNone(self.client.get_cookie(GUEST_COOKIE))
        for path in ('/', '/guest', '/guest/card', '/api/guide'):
            with self.subTest(path=path):
                with self.client.get(path) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertNotIn(b'id="guest-unlock-form"', response.data)
        self.assertEqual(self.client.get('/api/devices').status_code, 200)
        self.assertEqual(self.client.post('/api/logout', json={}, headers={'X-CSRF-Token': csrf}).status_code, 200)
        self.assertEqual(self.client.get('/api/guide').status_code, 401)

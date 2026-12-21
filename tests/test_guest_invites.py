import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from app import GUEST_COOKIE, ROOT, create_app


INVITES = '/api/guest/invites'
NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)


class GuestInviteTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / 'house.sqlite3'
        guide = json.loads((ROOT / 'config' / 'house.example.json').read_text())
        guide['guest_url'] = 'https://guest.example.com/guest'
        guide_file = Path(directory.name) / 'house.json'
        guide_file.write_text(json.dumps(guide))
        self.config = dict(TESTING=True, DATA_DIR=directory.name, DEMO_MODE=True, OWNER_PASSWORD='',
                           GUEST_ACCESS_MODE='invite', GUEST_PASSCODE='', GUEST_PUBLIC_URL='', SESSION_COOKIE_SECURE=True,
                           HOUSE_CONFIG=guide_file)
        self.app = create_app(self.config)
        self.owner = self.app.test_client()
        self.guest = self.app.test_client()
        csrf = self.owner.get('/api/session').json['csrf']
        login = self.owner.post('/api/login', json={'password': 'welcome-home'}, headers={'X-CSRF-Token': csrf})
        self.assertEqual(login.status_code, 200)
        self.headers = {'X-CSRF-Token': login.json['csrf']}
        clock = mock.patch('guest_invites.now_utc', return_value=NOW)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def create(self, **values):
        response = self.owner.post(INVITES, json={'label': 'Weekend guests', **values}, headers=self.headers)
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        return response.json

    def unlock(self, code):
        return self.guest.post('/api/guest/unlock', json={'code': code})

    def revoke(self, invite):
        return self.owner.post(f"{INVITES}/{invite['id']}/revoke", headers=self.headers)

    def listed(self):
        response = self.owner.get(INVITES)
        self.assertEqual(response.status_code, 200)
        return {invite['id']: invite for invite in response.json['invites']}

    def assert_locked(self):
        for path in ('/', '/guest', '/guest/card'):
            with self.subTest(path=path):
                self.assertIn(b'Enter your invite code', self.guest.get(path).data)
        self.assertEqual(self.guest.get('/api/guide').status_code, 401)

    def test_create_list_revoke_delete_and_one_time_response(self):
        invite = self.create(expires_in_hours=72)
        custom = 'fictional stay + sunshine'
        other = self.create(code=custom)
        link = urlsplit(other['invite_url'])
        self.assertEqual((link.scheme, link.netloc, link.path, link.query), ('https', 'guest.example.com', '/guest', ''))
        self.assertEqual(parse_qs(link.fragment), {'invite': [custom]})
        self.assertEqual(other['code'], custom)
        self.assertIsNone(other['expires_at'])
        row = self.listed()[invite['id']]
        self.assertEqual(row['label'], 'Weekend guests')
        self.assertEqual(row['status'], 'active')
        self.assertEqual(datetime.fromisoformat(row['expires_at']), NOW + timedelta(days=3))
        self.assertEqual(datetime.fromisoformat(row['created_at']), NOW)
        self.assertEqual(row['use_count'], 0)
        self.assertIsNone(row['last_used_at'])
        for summary in self.listed().values():
            self.assertNotIn('code', summary)
            self.assertNotIn('code_hash', summary)
            self.assertNotIn('invite_url', summary)
        with sqlite3.connect(self.database) as db:
            digest, hint = db.execute('SELECT code_hash, code_hint FROM guest_invites WHERE id = ?',
                                      (other['id'],)).fetchone()
        self.assertIsInstance(digest, bytes)
        self.assertEqual(len(digest), 32)
        self.assertNotIn(custom, hint)
        self.assertNotIn(custom.encode(), self.database.read_bytes())
        self.assertEqual(self.revoke(invite).status_code, 200)
        self.assertEqual(self.listed()[invite['id']]['status'], 'revoked')
        self.assertEqual(self.owner.delete(f"{INVITES}/{invite['id']}", headers=self.headers).status_code, 200)
        self.assertNotIn(invite['id'], self.listed())
        self.assertEqual(self.revoke(invite).status_code, 404)

    def test_invite_writes_require_csrf_and_guest_cookie_cannot_authorize_owner(self):
        invite = self.create()
        operations = [('GET', INVITES), ('POST', INVITES), ('POST', f"{INVITES}/{invite['id']}/revoke"),
                      ('DELETE', f"{INVITES}/{invite['id']}")]
        for method, path in operations[1:]:
            self.assertEqual(self.owner.open(path, method=method, json={}).status_code, 403)
        for unlocked in (False, True):
            if unlocked:
                self.assertEqual(self.unlock(invite['code']).status_code, 200)
            for method, path in operations:
                self.assertEqual(self.guest.open(path, method=method, json={}).status_code, 401)
            self.assertEqual(self.guest.get('/api/devices').status_code, 401)

    def test_configured_public_url_overrides_guide_and_proxy_request_origin(self):
        proxy_app = create_app({**self.config, 'GUEST_PUBLIC_URL': 'https://stay.example.org/guest'})
        client = proxy_app.test_client()
        client.set_cookie(proxy_app.config['SESSION_COOKIE_NAME'],
                          self.owner.get_cookie(proxy_app.config['SESSION_COOKIE_NAME']).value,
                          domain='owner.example.com')
        response = client.post(INVITES, base_url='http://owner.example.com', json={'label': 'Proxy guests'},
                               headers={**self.headers, 'X-Forwarded-Proto': 'https'})
        self.assertEqual(response.status_code, 201)
        invite_url = urlsplit(response.json['invite_url'])
        self.assertEqual((invite_url.scheme, invite_url.netloc, invite_url.path),
                         ('https', 'stay.example.org', '/guest'))
        with self.assertRaisesRegex(RuntimeError, 'GUEST_PUBLIC_URL'):
            create_app({**self.config, 'GUEST_PUBLIC_URL': '/guest'})

    def test_invite_url_preserves_proxy_alias_and_query(self):
        for configured_path, expected_path in (('/stay/welcome', '/stay/welcome'), ('', '/guest')):
            with self.subTest(configured_path=configured_path):
                public_url = f'https://guest.example.com{configured_path}?locale=en&view=arrival%20guide'
                app = create_app({**self.config, 'GUEST_PUBLIC_URL': public_url})
                client = app.test_client()
                cookie_name = app.config['SESSION_COOKIE_NAME']
                client.set_cookie(cookie_name, self.owner.get_cookie(cookie_name).value)
                response = client.post(INVITES, json={'label': 'Proxy guests'}, headers=self.headers)
                self.assertEqual(response.status_code, 201)
                link = urlsplit(response.json['invite_url'])
                self.assertEqual(link.path, expected_path)
                self.assertEqual(link.query, 'locale=en&view=arrival%20guide')
                self.assertEqual(parse_qs(link.fragment), {'invite': [response.json['code']]})

    def test_invite_mode_gates_without_legacy_code_but_owner_and_public_assets_work(self):
        self.assert_locked()
        for path in ('/', '/guest', '/guest/card', '/api/guide'):
            with self.owner.get(path) as response:
                self.assertEqual(response.status_code, 200)
                self.assertNotIn(b'guest-unlock-form', response.data)
        self.assertEqual(self.guest.get('/healthz').status_code, 200)
        with self.guest.get('/static/guest-unlock.js') as response:
            self.assertEqual(response.status_code, 200)
        with self.guest.get('/guest', query_string={'invite': 'fictional-query-code'}) as response:
            self.assertEqual(response.headers['Referrer-Policy'], 'no-referrer')
            self.assertNotIn(b'fictional-query-code', response.data)

    def test_valid_code_cookie_usage_and_instant_revocation(self):
        invite = self.create()
        self.clock.return_value += timedelta(minutes=5)
        self.assertEqual(self.unlock(invite['code']).status_code, 200)
        cookie = self.guest.get_cookie(GUEST_COOKIE)
        self.assertTrue(cookie.http_only and cookie.secure)
        self.assertEqual(cookie.same_site, 'Strict')
        self.assertEqual(self.guest.get('/api/guide').status_code, 200)
        with self.guest.get('/guest/card') as response:
            self.assertNotIn(b'guest-unlock-form', response.data)
        row = self.listed()[invite['id']]
        self.assertEqual(row['use_count'], 1)
        self.assertEqual(datetime.fromisoformat(row['last_used_at']), self.clock.return_value)
        self.assertEqual(self.revoke(invite).status_code, 200)
        self.assertIsNotNone(self.guest.get_cookie(GUEST_COOKIE))
        self.assert_locked()
        self.assertEqual(self.unlock(invite['code']).status_code, 401)
        self.assertEqual(self.listed()[invite['id']]['use_count'], 1)

    def test_expiry_invalidates_cookie_and_rejects_redemption(self):
        invite = self.create(expires_at='2030-01-02T02:00:00+02:00')
        self.assertEqual(self.unlock(invite['code']).status_code, 200)
        self.clock.return_value = NOW + timedelta(days=1)
        self.assert_locked()
        self.assertEqual(self.unlock(invite['code']).status_code, 401)
        self.assertEqual(self.listed()[invite['id']]['status'], 'expired')

    def test_deleted_cookie_is_denied_even_if_code_is_recreated(self):
        invite = self.create()
        self.assertEqual(self.unlock(invite['code']).status_code, 200)
        self.assertEqual(self.owner.delete(f"{INVITES}/{invite['id']}", headers=self.headers).status_code, 200)
        self.assertEqual(self.unlock(invite['code']).status_code, 401)
        self.create(code=invite['code'])
        self.assert_locked()

    def test_invalid_codes_are_throttled(self):
        invite = self.create()
        with mock.patch('app.time.monotonic', return_value=100) as clock:
            for _ in range(10):
                response = self.unlock('fictional-wrong-code')
                self.assertEqual(response.status_code, 401)
                self.assertIsNone(response.headers.get('Set-Cookie'))
            self.assertEqual(self.unlock(invite['code']).status_code, 429)
            clock.return_value += 60
            self.assertEqual(self.unlock(invite['code']).status_code, 200)

    def test_create_rejects_invalid_expiry_and_duplicate_codes(self):
        for value in ({'label': '  '}, {'expires_in_hours': 0}, {'expires_in_hours': True},
                      {'expires_at': '2030-12-01'}, {'expires_at': '2029-01-01T00:00:00Z'},
                      {'expires_at': '2030-12-01T00:00:00Z', 'expires_in_hours': 24}, {'code': 'short'}):
            with self.subTest(value=value):
                response = self.owner.post(INVITES, json={'label': 'Weekend guests', **value}, headers=self.headers)
                self.assertEqual(response.status_code, 400)
        invite = self.create()
        duplicate = self.owner.post(INVITES, json={'label': 'Another invite', 'code': invite['code']},
                                    headers=self.headers)
        self.assertEqual(duplicate.status_code, 409)
        self.assertNotIn(invite['code'].encode(), duplicate.data)

    def test_migration_preserves_existing_tasks_and_invites_persist(self):
        with sqlite3.connect(self.database) as db:
            db.execute('DROP TABLE guest_invites')
            db.execute("INSERT INTO tasks (id, done, title) VALUES ('existing', 1, 'Existing task')")
        create_app(self.config)
        invite = self.create()
        self.guest = create_app(self.config).test_client()
        self.assertEqual(self.unlock(invite['code']).status_code, 200)
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute("SELECT done, title FROM tasks WHERE id = 'existing'").fetchone(),
                             (1, 'Existing task'))

    def test_legacy_fallback_is_explicit_and_independent(self):
        self.guest = create_app({**self.config, 'GUEST_PASSCODE': 'fictional-legacy-code'}).test_client()
        self.assertEqual(self.guest.get('/api/guide').status_code, 401)
        self.assertEqual(self.unlock('fictional-legacy-code').status_code, 200)
        self.assertEqual(self.guest.get('/api/guide').status_code, 200)
        self.assertEqual(self.guest.post('/api/guest/lock', json={}).status_code, 200)
        self.assertEqual(self.guest.get('/api/guide').status_code, 401)

import json
import re
import sqlite3
import tempfile
import unittest
import zoneinfo
from datetime import date, datetime, timezone
from html import unescape
from pathlib import Path
from unittest import mock
from urllib.parse import unquote
from xml.etree import ElementTree

import segno

from app import DEFAULT_PORT, GUIDE_SOURCE_LIMIT, config_path, create_app, resolve_port
from devices import MockDevices


SAMPLES = Path(__file__).resolve().parents[1] / 'config'


class HouseTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.config = {
            "TESTING": True, "DATA_DIR": self.directory.name, "SECRET_KEY": "a-test-secret-that-is-not-for-deployment",
            "HOUSE_CONFIG": SAMPLES / 'house.example.json', "DEVICE_CONFIG": SAMPLES / 'devices.example.json',
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.csrf = self.client.get('/api/session').json['csrf']

    def tearDown(self):
        self.directory.cleanup()

    def mutate(self, path, body, method='post', csrf=None):
        return getattr(self.client, method)(path, json=body, headers={'X-CSRF-Token': self.csrf if csrf is None else csrf})

    def login(self):
        result = self.mutate('/api/login', {'password': 'welcome-home'})
        self.assertEqual(result.status_code, 200)
        self.csrf = result.json['csrf']

    def test_guest_can_read_guide_but_not_owner_data_or_controls(self):
        guide = self.client.get('/api/guide')
        self.assertEqual(guide.status_code, 200)
        self.assertEqual(len(guide.json['contacts']), 3)
        self.assertEqual(date.fromisoformat(guide.json['pickup']['date']).weekday(), guide.json['pickup']['weekday'])
        for path in ['/api/devices', '/api/maintenance']:
            self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.mutate('/api/devices/living-lamp', {'on': False}, 'patch').status_code, 401)
        self.assertEqual(self.mutate('/api/scenes/away', {}).status_code, 401)
        self.assertEqual(self.mutate('/api/maintenance/filter', {'done': True}, 'patch').status_code, 401)

    def test_config_dir_resolves_private_then_checkout_then_examples_per_file(self):
        root = Path(self.directory.name)
        checkout = root / 'config'
        private = root / 'private checkout'
        checkout.mkdir()
        private.mkdir()
        for sample in SAMPLES.glob('*.example.json'):
            (checkout / sample.name).write_bytes(sample.read_bytes())
        house = json.loads((checkout / 'house.example.json').read_bytes())
        house['name'] = 'Private guide'
        (private / 'house.json').write_text(json.dumps(house), encoding='utf-8')
        devices = (checkout / 'devices.example.json').read_bytes()
        (checkout / 'devices.json').write_bytes(devices)
        options = {key: value for key, value in self.config.items() if key not in {'HOUSE_CONFIG', 'DEVICE_CONFIG'}}

        with mock.patch('app.ROOT', root), mock.patch.dict('os.environ', CONFIG_DIR=str(private)):
            app = create_app(options)
            self.assertEqual(app.config['HOUSE_CONFIG'], private / 'house.json')
            self.assertEqual(app.test_client().get('/api/guide').json['name'], 'Private guide')
            self.assertEqual(app.config['DEVICE_CONFIG'], checkout / 'devices.json')

            (private / 'house.json').unlink()
            (checkout / 'devices.json').unlink()
            app = create_app(options)
            self.assertEqual(app.config['HOUSE_CONFIG'], checkout / 'house.example.json')
            self.assertEqual(app.config['DEVICE_CONFIG'], checkout / 'devices.example.json')

    def test_house_guide_updates_on_refresh(self):
        path = Path(self.directory.name) / 'house.json'
        self.app.config['HOUSE_CONFIG'] = path
        sample_path = SAMPLES / 'house.example.json'
        sample = sample_path.read_text(encoding='utf-8')
        path.write_text(sample, encoding='utf-8')
        self.assertEqual(self.client.get('/api/guide').json['pickup']['weekday'], 2)

        house = json.loads(sample)
        house['pickup'].update(weekday=4, time='8:00 AM')
        house['maintenance'] = [{'title': 'Mudroom', 'text': 'Leave muddy shoes on the mat.'}]
        house['contacts'] = [{'name': 'House host', 'role': 'Host', 'detail': 'Call first.', 'phone': '+1 (202) 555-0148'}]
        edited = path.with_suffix('.tmp')
        edited.write_text(json.dumps(house), encoding='utf-8')
        edited.replace(path)

        guide = self.client.get('/api/guide')
        self.assertEqual(guide.status_code, 200)
        self.assertEqual(guide.json['pickup']['time'], '8:00 AM')
        self.assertEqual(date.fromisoformat(guide.json['pickup']['date']).weekday(), 4)
        self.assertEqual(guide.json['maintenance'], house['maintenance'])
        self.assertEqual(guide.json['contacts'], house['contacts'])

    def test_mounted_checkout_falls_back_to_the_bundled_example(self):
        root = Path(self.directory.name)
        checkout = root / 'checkout'
        checkout.mkdir()
        (checkout / 'devices.json').touch()
        config_dir = {'CONFIG_DIR': str(root / 'empty'), 'CHECKOUT_CONFIG_DIR': str(checkout)}
        with mock.patch.dict('os.environ', config_dir):
            self.assertEqual(config_path('devices.json'), checkout / 'devices.json')
            self.assertEqual(config_path('house.json'), SAMPLES / 'house.example.json')

    def test_house_guide_works_without_system_timezone_data(self):
        self.addCleanup(zoneinfo.reset_tzpath, zoneinfo.TZPATH)
        self.addCleanup(zoneinfo.ZoneInfo.clear_cache)
        zoneinfo.reset_tzpath(())
        zoneinfo.ZoneInfo.clear_cache()
        guide = self.client.get('/api/guide')
        self.assertEqual(guide.status_code, 200, guide.json)

    def test_house_guide_errors_point_to_the_edit_without_publishing_it(self):
        path = Path(self.directory.name) / 'house.json'
        sample = json.loads(self.app.config['HOUSE_CONFIG'].read_text(encoding='utf-8'))
        self.app.config['HOUSE_CONFIG'] = path
        for override, field in (
            ({'pickup': {**sample['pickup'], 'weekday': 7}}, 'pickup.weekday'),
            ({'pickup': {**sample['pickup'], 'weekday': True}}, 'pickup.weekday'),
            ({'timezone': 'Not/AZone'}, 'timezone'),
            ({'demo_content': 'false'}, 'demo_content'),
            ({'maintenance': [{'title': 'No text'}]}, 'maintenance entry 1.text'),
            ({'contacts': [{**sample['contacts'][0], 'phone': '555-0100 ext. 3'}]}, 'contacts entry 1.phone'),
            ({'private': 'Never return this'}, 'unsupported field'),
            ({'wifi': {'network': 'Guest', 'instructions': 'Ask host', 'password': 'Never return this'}}, 'unsupported field'),
            ({'wifi': {'network': 42, 'instructions': 'Ask host'}}, 'wifi.network'),
            ({'wifi': {'network': 'Guest', 'instructions': ''}}, 'wifi.instructions'),
            ({'house_rules': [{'title': 'Quiet hours'}]}, 'house_rules entry 1.text'),
            ({'house_rules': 'Not a list'}, 'house_rules'),
            ({'address': 42}, 'address'),
            ({'arrival': None}, 'arrival'),
            ({'parking': '  '}, 'parking'),
            ({'checkout': []}, 'checkout'),
            ({'appliance_tips': 'Not a list'}, 'appliance_tips'),
            ({'appliance_tips': [{'title': 'Washer'}]}, 'appliance_tips entry 1.text'),
            ({'guest_url': '/guest'}, 'guest_url'),
            ({'guest_url': 'javascript:alert(1)'}, 'guest_url'),
            ({'guest_url': 'https://example.org@example.org/guest'}, 'guest_url'),
            ({'guest_url': 'https://example.org:invalid/guest'}, 'guest_url'),
            ({'guest_url': 'http://999.0.0.1/guest'}, 'guest_url'),
            ({'guest_url': 'http://[v1.example]/guest'}, 'guest_url'),
            ({'guest_url': 'http://[fe80::1%example]/guest'}, 'guest_url'),
            ({'guest_url': 'http://[fe80::1%25example]/guest'}, 'guest_url'),
            ({'guest_url': 'https://example.org/' + 'a' * 500}, 'guest_url'),
        ):
            with self.subTest(field=field, override=override):
                path.write_text(json.dumps({**sample, **override}), encoding='utf-8')
                guide = self.client.get('/api/guide')
                self.assertEqual(guide.status_code, 503)
                self.assertEqual(guide.json['code'], 'invalid_house_guide')
                self.assertIn(field, guide.json['error'])
                self.assertNotIn('Never return this', guide.get_data(as_text=True))

        path.write_text('{\n  "name": }', encoding='utf-8')
        guide = self.client.get('/api/guide')
        self.assertEqual(guide.status_code, 503)
        self.assertIn('line 2, column', guide.json['error'])
        path.write_text(json.dumps(sample), encoding='utf-8')
        self.assertEqual(self.client.get('/api/guide').status_code, 200)

    def test_guest_essentials_are_optional_and_refresh_with_the_guide(self):
        path = Path(self.directory.name) / 'house.json'
        house = json.loads(self.app.config['HOUSE_CONFIG'].read_text(encoding='utf-8'))
        self.app.config['HOUSE_CONFIG'] = path
        for field in ('wifi', 'house_rules', 'address'):
            house.pop(field, None)
        path.write_text(json.dumps(house), encoding='utf-8')
        self.assertEqual(self.client.get('/api/guide').status_code, 200)

        essentials = {'wifi': {'network': 'Guest network', 'instructions': 'Ask host for the password.'},
                      'house_rules': [{'title': 'Parking', 'text': 'Use the marked space.'}],
                      'address': '123 Example Street'}
        house.update(essentials)
        path.write_text(json.dumps(house), encoding='utf-8')
        guide = self.client.get('/api/guide')
        self.assertEqual(guide.status_code, 200)
        for field, value in essentials.items():
            self.assertEqual(guide.json[field], value)

    def test_arrival_card_and_guide_share_optional_stay_details(self):
        path = Path(self.directory.name) / 'house.json'
        house = json.loads(self.app.config['HOUSE_CONFIG'].read_text(encoding='utf-8'))
        self.app.config['HOUSE_CONFIG'] = path
        fields = ('arrival', 'parking', 'checkout', 'appliance_tips', 'guest_url')
        for field in fields:
            house.pop(field, None)
        path.write_text(json.dumps(house), encoding='utf-8')
        guide = self.client.get('/api/guide')
        self.assertEqual(guide.status_code, 200)
        self.assertTrue(all(field not in guide.json for field in fields))
        card = self.client.get('/guest/card')
        self.assertEqual(card.status_code, 200)
        self.assertIn('Ask your host for details', card.text)
        self.assertIn('Ask your host for help using the appliances', card.text)

        stay = {'arrival': 'Ring the bell & wait.', 'parking': 'Use the marked space.',
                'checkout': 'Close the windows.',
                'appliance_tips': [{'title': 'Dryer', 'text': 'Clean the filter after use.'}]}
        path.write_text(json.dumps({**house, **stay}), encoding='utf-8')
        guide = self.client.get('/api/guide')
        for field in stay:
            self.assertEqual(guide.json[field], stay[field])
        card = self.client.get('/guest/card')
        self.assertEqual(card.status_code, 200)
        self.assertNotIn('Set-Cookie', card.headers)
        for text in ('Guest arrival card', 'Print / Save as PDF', 'Sample card.', 'Arrival', 'Parking',
                     'Checkout', 'Appliance quick tips', 'Ring the bell &amp; wait.', 'Use the marked space.',
                     'Close the windows.', 'Dryer', 'Clean the filter after use.'):
            self.assertIn(text, card.text)

        path.write_text(json.dumps({**house, 'arrival': {'code': 'Never return this'}}), encoding='utf-8')
        card = self.client.get('/guest/card')
        self.assertEqual(card.status_code, 503)
        self.assertIn('arrival must be non-empty text', card.text)
        self.assertNotIn('Never return this', card.text)

    def test_arrival_card_qr_uses_guide_url_override_or_request_origin(self):
        path = Path(self.directory.name) / 'house.json'
        house = json.loads(self.app.config['HOUSE_CONFIG'].read_text(encoding='utf-8'))
        self.app.config['HOUSE_CONFIG'] = path
        house.pop('guest_url', None)
        for override, expected in (
            (None, 'https://house.example.org:9443/guest'),
            ('https://stay.example.org/guest?from=card&lang=en', 'https://stay.example.org/guest?from=card&lang=en'),
            ('http://127.0.0.1:8765/guest', 'http://127.0.0.1:8765/guest'),
            ('http://127.0.001.010/guest', 'http://127.0.001.010/guest'),
            ('http://127.1/guest', 'http://127.1/guest'),
            ('http://[::ffff:192.0.2.10]:8765/guest', 'http://[::ffff:192.0.2.10]:8765/guest'),
            ('https://例え.example.org:8443/雪%2Fguest?q=café&lang=日本#入口',
             'https://xn--r8jz45g.example.org:8443/%E9%9B%AA%2Fguest?q=caf%C3%A9&lang=%E6%97%A5%E6%9C%AC#%E5%85%A5%E5%8F%A3'),
            ('https://straße.example/guest', 'https://xn--strae-oqa.example/guest'),
            ('https://例え。テスト．example｡org/guest', 'https://xn--r8jz45g.xn--zckzah.example.org/guest'),
            ('http://192.0.２。10/guest', 'http://192.0.2.10/guest'),
        ):
            with self.subTest(override=override):
                if override:
                    house['guest_url'] = override
                path.write_text(json.dumps(house), encoding='utf-8')
                card = self.client.get('/guest/card', base_url='https://house.example.org:9443')
                self.assertEqual(card.status_code, 200)
                self.assertIn(f'href="{expected.replace("&", "&amp;")}"', card.text)
                match = re.search(r'<img src="(data:image/svg\+xml[^"]+)"', card.text)
                self.assertIsNotNone(match)
                uri = unescape(match[1])
                svg = ElementTree.fromstring(unquote(uri.split(',', 1)[1]))
                self.assertEqual(svg.tag, '{http://www.w3.org/2000/svg}svg')
                self.assertEqual(uri, segno.make_qr(expected).svg_data_uri(light="#fff"))

    def test_guest_url_uses_browser_ipv4_parsing(self):
        path = Path(self.directory.name) / 'house.json'
        house = json.loads(self.app.config['HOUSE_CONFIG'].read_text(encoding='utf-8'))
        self.app.config['HOUSE_CONFIG'] = path
        example_prefix = '192.168.'
        for hostname, expected_status in (
            (f'{example_prefix}1.256.', 503),
            (f'{example_prefix}001.080', 503),
            (f'{example_prefix}1。256', 503),
            (f'{example_prefix}1。２５６', 503),
            ('0x100.1', 503),
            ('example.0x10', 503),
            ('1.2.3.4.5', 503),
            ('1.16777216', 503),
            (f'{example_prefix}001.010', 200),
            ('10.1', 200),
            (f'{example_prefix}1.10', 200),
            (f'{example_prefix}０。1', 200),
            ('0x7f.01', 200),
            ('1.16777215', 200),
        ):
            with self.subTest(hostname=hostname):
                path.write_text(json.dumps({**house, 'guest_url': f'http://{hostname}/guest'}), encoding='utf-8')
                guide = self.client.get('/api/guide')
                self.assertEqual(guide.status_code, expected_status)
                if expected_status == 503:
                    self.assertIn('guest_url', guide.json['error'])

    def test_house_guide_rejects_duplicate_fields(self):
        path = Path(self.directory.name) / 'house.json'
        sample = self.app.config['HOUSE_CONFIG'].read_text(encoding='utf-8')
        self.app.config['HOUSE_CONFIG'] = path
        path.write_text(sample.replace('"weekday":', '"weekday": 4, "weekday":', 1), encoding='utf-8')

        guide = self.client.get('/api/guide')
        self.assertEqual(guide.status_code, 503)
        self.assertEqual(guide.json['code'], 'invalid_house_guide')
        self.assertIn('pickup.weekday appears more than once', guide.json['error'])

    def test_owner_guide_preview_publish_history_and_export(self):
        private = Path(self.directory.name) / 'private'
        private.mkdir()
        options = {key: value for key, value in self.config.items() if key != 'HOUSE_CONFIG'}
        with mock.patch.dict('os.environ', CONFIG_DIR=str(private), CHECKOUT_CONFIG_DIR=self.directory.name):
            self.app = create_app(options)
            self.client = self.app.test_client()
            self.csrf = self.client.get('/api/session').json['csrf']
            base = '/api/owner/guide'
            for suffix in ['', '/export', '/revisions/1']:
                self.assertEqual(self.client.get(base + suffix).status_code, 401)
            for suffix in ['/preview', '/publish']:
                self.assertEqual(self.mutate(base + suffix, {'source': '{}'}).status_code, 401)
            self.login()
            initial = self.client.get(base).json
            self.assertTrue(initial['writable'])
            self.assertEqual(initial['revisions'], [])
            draft = json.loads(initial['source'])
            original_name = draft['name']
            draft['name'] = 'Example weekend cottage'
            draft['welcome'] = 'A' * 9000
            source = json.dumps(draft)
            self.assertEqual(self.mutate(base + '/publish', {'source': source}, csrf='wrong').status_code, 403)
            invalid = self.mutate(base + '/preview', {'source': '{"name":'})
            self.assertEqual(invalid.status_code, 400)
            self.assertIn('line 1, column', invalid.json['error'])
            invalid = self.mutate(base + '/publish', {'source': json.dumps({**draft, 'timezone': 'not-a-timezone'})})
            self.assertEqual(invalid.status_code, 400)
            self.assertIn('timezone', invalid.json['error'])
            preview = self.mutate(base + '/preview', {'source': source})
            self.assertEqual(preview.status_code, 200, preview.json)
            self.assertIn('date', preview.json['guide']['pickup'])
            self.assertEqual(preview.json['guide']['name'], draft['name'])
            self.assertEqual(self.client.get('/api/guide').json['name'], original_name)
            self.assertFalse((private / 'house.json').exists())

            result = self.mutate(base + '/publish', {'source': source, 'base': initial['base']})
            self.assertEqual(result.status_code, 200, result.json)
            self.assertEqual(json.loads((private / 'house.json').read_bytes()), draft)
            self.assertEqual(self.app.test_client().get('/api/guide').json, result.json['guide'])
            revision, = result.json['revisions']
            self.assertEqual(revision['name'], draft['name'])
            history = self.client.get(f"{base}/revisions/{revision['id']}").json
            self.assertEqual(json.loads(history['source']), draft)
            self.assertEqual(history['previous_source'], initial['source'])
            self.assertEqual(self.client.get(f'{base}/revisions/404').status_code, 404)
            export = self.client.get(base + '/export')
            self.assertEqual(export.headers['Content-Disposition'], 'attachment; filename="house.json"')
            self.assertEqual(export.json, draft)
            self.assertEqual(self.mutate(base + '/publish', {'source': source, 'base': result.json['base']}).json['revisions'], [revision])

            self.app = create_app(options)
            self.client = self.app.test_client()
            self.csrf = self.client.get('/api/session').json['csrf']
            self.login()
            self.assertEqual(self.client.get(base + '/export').json, draft)
            self.assertEqual(self.client.get(base).json['revisions'], [revision])

    def test_read_only_guide_keeps_guest_view_and_export_without_writing(self):
        private = Path(self.directory.name) / 'private'
        private.mkdir()
        path = private / 'house.json'
        path.write_bytes((SAMPLES / 'house.example.json').read_bytes())
        self.app = create_app({**self.config, 'HOUSE_CONFIG': path})
        self.client = self.app.test_client()
        self.csrf = self.client.get('/api/session').json['csrf']
        self.login()
        base = '/api/owner/guide'
        original = path.read_text(encoding='utf-8')
        draft = {**json.loads(original), 'name': 'Example porch house'}
        payload = {'source': json.dumps(draft), 'base': self.client.get(base).json['base']}
        with mock.patch('app.os.access', return_value=False):
            status = self.client.get(base).json
            self.assertFalse(status['writable'])
            self.assertIn('read-only', status['warning'])
            self.assertEqual(self.client.get(base + '/export').status_code, 200)
            result = self.mutate(base + '/publish', payload)
            self.assertEqual(result.status_code, 409)
            self.assertEqual(result.json['code'], 'read_only_guide')
        with mock.patch('app.os.replace', side_effect=PermissionError):
            result = self.mutate(base + '/publish', payload)
            self.assertEqual(result.status_code, 409)
        self.assertEqual(path.read_text(encoding='utf-8'), original)
        self.assertEqual(list(private.iterdir()), [path])
        self.assertEqual(self.client.get(base).json['revisions'], [])
        self.assertEqual(self.client.get('/api/guide').json['name'], json.loads(original)['name'])

    def test_stale_guide_draft_cannot_replace_a_newer_publication(self):
        path = Path(self.directory.name) / 'house.json'
        path.write_bytes((SAMPLES / 'house.example.json').read_bytes())
        self.app = create_app({**self.config, 'HOUSE_CONFIG': path})
        self.client = self.app.test_client()
        self.csrf = self.client.get('/api/session').json['csrf']
        self.login()
        url = '/api/owner/guide'
        initial = self.client.get(url).json
        source = json.loads(initial['source'])
        first = {**source, 'name': 'Example hill house'}
        result = self.mutate(url + '/publish', {'source': json.dumps(first), 'base': initial['base']})
        self.assertEqual(result.status_code, 200, result.json)
        self.assertNotEqual(result.json['base'], initial['base'])
        stale = {**source, 'name': 'Example valley house'}
        result = self.mutate(url + '/publish', {'source': json.dumps(stale), 'base': initial['base']})
        self.assertEqual(result.status_code, 409)
        self.assertIn('changed since you opened it', result.json['error'])
        self.assertEqual(json.loads(path.read_bytes()), first)
        self.assertEqual(len(self.client.get(url).json['revisions']), 1)

    def test_preview_and_publish_share_the_guide_source_size_limit(self):
        path = Path(self.directory.name) / 'house.json'
        path.write_bytes((SAMPLES / 'house.example.json').read_bytes())
        self.app = create_app({**self.config, 'HOUSE_CONFIG': path})
        self.client = self.app.test_client()
        self.csrf = self.client.get('/api/session').json['csrf']
        self.login()
        url = '/api/owner/guide'
        initial = self.client.get(url).json
        draft = {**json.loads(initial['source']), 'welcome': ''}
        remaining = GUIDE_SOURCE_LIMIT - len(json.dumps(draft, ensure_ascii=False).encode('utf-8'))
        draft['welcome'] = 'é' * (remaining // 2) + 'a' * (remaining % 2)
        source = json.dumps(draft, ensure_ascii=False)
        self.assertEqual(len(source.encode('utf-8')), GUIDE_SOURCE_LIMIT)
        for action, metadata in [('preview', {}), ('publish', {'base': initial['base']})]:
            with self.subTest(action=action):
                oversize = self.mutate(f'{url}/{action}', {'source': source + ' ', **metadata})
                self.assertEqual(oversize.status_code, 413)
                result = self.mutate(f'{url}/{action}', {'source': source, **metadata})
                self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.client.get(url + '/export').get_data(as_text=True), source)

    def test_failed_guide_revision_commit_restores_publication_and_allows_retry(self):
        class FailingCommit(sqlite3.Connection):
            def commit(self):
                raise sqlite3.OperationalError('Example commit failure')

        connect = sqlite3.connect
        root = Path(self.directory.name)
        options = {key: value for key, value in self.config.items() if key != 'HOUSE_CONFIG'}
        for existing in (True, False):
            with self.subTest(existing=existing):
                directory = root / str(existing)
                directory.mkdir()
                path = directory / 'house.json'
                if existing:
                    path.write_bytes((SAMPLES / 'house.example.json').read_bytes())
                with mock.patch.dict('os.environ', CONFIG_DIR=str(directory), CHECKOUT_CONFIG_DIR=str(directory)):
                    self.app = create_app({**options, 'DATA_DIR': directory / 'data'})
                self.client = self.app.test_client()
                self.csrf = self.client.get('/api/session').json['csrf']
                self.login()
                url = '/api/owner/guide'
                initial = self.client.get(url).json
                draft = {**json.loads(initial['source']), 'name': 'Example garden house'}
                payload = {'source': json.dumps(draft), 'base': initial['base']}
                with mock.patch('app.sqlite3.connect', side_effect=lambda *args: connect(*args, factory=FailingCommit)):
                    result = self.mutate(url + '/publish', payload)
                self.assertEqual(result.status_code, 503)
                self.assertEqual(path.exists(), existing)
                if existing:
                    self.assertEqual(path.read_text(encoding='utf-8'), initial['source'])
                self.assertEqual(self.client.get(url).json, initial)
                self.assertEqual(self.client.get('/api/guide').json['name'], json.loads(initial['source'])['name'])
                result = self.mutate(url + '/publish', payload)
                self.assertEqual(result.status_code, 200, result.json)
                revision, = result.json['revisions']
                saved = self.client.get(f"{url}/revisions/{revision['id']}").json
                self.assertEqual(saved['previous_source'], initial['source'])
                self.assertEqual(json.loads(path.read_bytes()), draft)

    def test_login_csrf_rotation_and_logout_revoke_access(self):
        self.assertEqual(self.mutate('/api/login', {'password': 'wrong'}).status_code, 401)
        self.assertEqual(self.mutate('/api/login', {'password': 'welcome-home'}, csrf='bad-token').status_code, 403)
        old_csrf = self.csrf
        self.login()
        self.assertNotEqual(old_csrf, self.csrf)
        self.assertEqual(self.client.get('/api/devices').status_code, 200)
        self.assertEqual(self.mutate('/api/devices/living-lamp', {'on': False}, 'patch', csrf=old_csrf).status_code, 403)
        self.assertEqual(self.mutate('/api/logout', {}).status_code, 200)
        self.assertEqual(self.client.get('/api/devices').status_code, 401)

    def test_updates_and_checklist_survive_new_app_instance(self):
        self.login()
        self.assertEqual(self.mutate('/api/devices/living-lamp', {'on': False, 'brightness': 31}, 'patch').status_code, 200)
        self.assertEqual(self.mutate('/api/devices/climate', {'target': 69, 'mode': 'heat'}, 'patch').status_code, 200)
        self.assertEqual(self.mutate('/api/devices/office-fan', {'on': True, 'speed': 'high'}, 'patch').status_code, 200)
        self.assertEqual(self.mutate('/api/maintenance/filter', {'done': True}, 'patch').status_code, 200)
        new_app = create_app(self.config)
        with new_app.test_client() as client:
            token = client.get('/api/session').json['csrf']
            client.post('/api/login', json={'password': 'welcome-home'}, headers={'X-CSRF-Token': token})
            devices = {device['id']: device for device in client.get('/api/devices').json['devices']}
            self.assertFalse(devices['living-lamp']['on'])
            self.assertEqual(devices['living-lamp']['brightness'], 31)
            self.assertEqual(devices['climate']['target'], 69)
            self.assertEqual(devices['office-fan']['speed'], 'high')
            self.assertTrue(client.get('/api/maintenance').json['tasks']['filter'])

    def test_invalid_updates_never_change_state(self):
        self.login()
        before = self.client.get('/api/devices').json
        cases = [('living-lamp', {'brightness': 101}), ('living-lamp', {'brightness': True}), ('climate', {'target': 0}), ('climate', {'mode': 'broken'}), ('office-fan', {'speed': 'turbo'}), ('living-lamp', {'room': 'Private'}), ('living-lamp', {'on': 'true'}), ('living-lamp', {}), ('living-lamp', []), ('living-lamp', None)]
        for device_id, body in cases:
            result = self.mutate(f'/api/devices/{device_id}', body, 'patch')
            self.assertIn(result.status_code, (400, 415), (device_id, body))
        self.assertEqual(self.client.get('/api/devices').json, before)
        self.assertEqual(self.mutate('/api/devices/missing', {'on': False}, 'patch').status_code, 404)

    def test_owner_can_manage_private_house_todos(self):
        self.assertEqual(self.mutate('/api/maintenance', {'title': 'Private job'}).status_code, 401)
        self.assertEqual(self.mutate('/api/maintenance/filter', {}, 'delete').status_code, 401)
        self.login()
        created = self.mutate('/api/maintenance', {'title': '  Book chimney sweep  ', 'detail': '<call the host>'})
        self.assertEqual(created.status_code, 201)
        task_id = created.json['id']
        path = f'/api/maintenance/{task_id}'
        self.assertEqual(self.mutate(path, {'title': 'Sweep both chimneys', 'done': True}, 'patch').status_code, 200)
        item = next(item for item in self.client.get('/api/maintenance').json['items'] if item['id'] == task_id)
        self.assertEqual(item, dict(id=task_id, title='Sweep both chimneys', detail='<call the host>', done=True,
                                    due_date=None, repeat_mode=None, repeat_interval=None, repeat_unit=None,
                                    last_completed=None, system_id=''))
        self.assertEqual(self.mutate(path, {}, 'delete', csrf='wrong').status_code, 403)
        self.assertEqual(self.mutate(path, {}, 'delete').status_code, 200)
        self.assertEqual(self.mutate(path, {'done': False}, 'patch').status_code, 404)
        self.assertEqual(self.mutate(path, {}, 'delete').status_code, 404)

    def test_todo_validation_does_not_modify_existing_tasks(self):
        self.login()
        before = self.client.get('/api/maintenance').json
        for body in ({}, {'title': ' '}, {'title': 5}, {'title': 'x' * 161}, {'title': 'x', 'detail': 'y' * 501}, {'title': 'x', 'done': 1}, {'title': 'x', 'id': 'filter'}, []):
            self.assertEqual(self.mutate('/api/maintenance', body).status_code, 400)
            self.assertEqual(self.mutate('/api/maintenance/filter', body, 'patch').status_code, 400)
        self.assertEqual(self.client.get('/api/maintenance').json, before)

    def test_fixed_repeat_advances_on_original_schedule_and_keeps_monthly_anchor(self):
        self.login()
        body = dict(title='Check a window', due_date='2024-01-31', repeat_mode='fixed',
                    repeat_interval=1, repeat_unit='months')
        task_id = self.mutate('/api/maintenance', body).json['id']
        with mock.patch('app.datetime', wraps=datetime) as clock:
            for completed, next_due in (('2024-02-09', '2024-02-29'), ('2024-02-29', '2024-03-31')):
                clock.now.return_value = datetime.fromisoformat(completed + 'T20:00:00+00:00')
                self.assertEqual(self.mutate(f'/api/maintenance/{task_id}', {'done': True}, 'patch').status_code, 200)
                checklist = self.client.get('/api/maintenance').json
                item = next(item for item in checklist['items'] if item['id'] == task_id)
                self.assertEqual((item['due_date'], item['last_completed']), (next_due, completed))
                self.assertFalse(item['done'])
                self.assertFalse(checklist['tasks'][task_id])

    def test_after_completion_repeat_uses_house_date_and_survives_restart(self):
        self.login()
        body = dict(title='Water the fern', due_date='2024-01-13', repeat_mode='after_completion',
                    repeat_interval=2, repeat_unit='weeks')
        task_id = self.mutate('/api/maintenance', body).json['id']
        instant = datetime(2024, 2, 3, 2, tzinfo=timezone.utc)
        with mock.patch('app.datetime', wraps=datetime) as clock:
            clock.now.side_effect = lambda tz: instant.astimezone(tz)
            self.assertEqual(self.client.get('/api/maintenance').json['today'], '2024-02-02')
            self.assertEqual(self.mutate(f'/api/maintenance/{task_id}', {'done': True}, 'patch').status_code, 200)
        with create_app(self.config).test_client() as client:
            headers = {'X-CSRF-Token': client.get('/api/session').json['csrf']}
            client.post('/api/login', json={'password': 'welcome-home'}, headers=headers)
            item = next(item for item in client.get('/api/maintenance').json['items'] if item['id'] == task_id)
            self.assertEqual((item['due_date'], item['last_completed'], item['done']), ('2024-02-16', '2024-02-02', False))

    def test_invalid_task_schedule_edits_are_atomic(self):
        self.login()
        body = dict(title='Clean a shelf', due_date='2028-02-29', repeat_mode='fixed',
                    repeat_interval=3, repeat_unit='days')
        task_id = self.mutate('/api/maintenance', body).json['id']
        before = self.client.get('/api/maintenance').json['items']
        for updates in ({'due_date': None}, {'due_date': '2027-02-29'}, {'due_date': '20280229'},
                        {'repeat_mode': 'sometimes'}, {'repeat_interval': True}, {'repeat_interval': 366},
                        {'repeat_interval': 0}, {'repeat_unit': 'years'}, {'last_completed': '2028-02-29'}):
            self.assertEqual(self.mutate(f'/api/maintenance/{task_id}', updates, 'patch').status_code, 400)
        self.assertEqual(self.client.get('/api/maintenance').json['items'], before)

    def test_recurring_tasks_use_house_timezone_even_if_guide_is_invalid(self):
        house = json.loads((SAMPLES / 'house.example.json').read_text(encoding='utf-8'))
        house['pickup']['weekday'] = 7
        path = Path(self.directory.name) / 'house.json'
        path.write_text(json.dumps(house), encoding='utf-8')
        self.app.config['HOUSE_CONFIG'] = path
        self.login()
        self.assertEqual(self.client.get('/api/guide').status_code, 503)
        task_id = self.mutate('/api/maintenance', dict(title='Check a window', due_date='2024-02-02',
                                                      repeat_mode='fixed', repeat_interval=1, repeat_unit='days')).json['id']
        instant = datetime(2024, 2, 3, 2, tzinfo=timezone.utc)
        with mock.patch('app.datetime', wraps=datetime) as clock:
            clock.now.side_effect = lambda tz: instant.astimezone(tz)
            self.assertEqual(self.mutate(f'/api/maintenance/{task_id}', {'done': True}, 'patch').status_code, 200)
            checklist = self.client.get('/api/maintenance').json
        self.assertEqual(checklist['today'], '2024-02-02')
        item = next(item for item in checklist['items'] if item['id'] == task_id)
        self.assertEqual((item['due_date'], item['last_completed']), ('2024-02-03', '2024-02-02'))

    def test_recurring_tasks_use_timezone_from_newly_published_guide(self):
        with mock.patch.dict('os.environ', CONFIG_DIR=self.directory.name):
            self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.csrf = self.client.get('/api/session').json['csrf']
        self.login()
        initial = self.client.get('/api/owner/guide').json
        draft = json.loads(initial['source'])
        draft['timezone'] = 'UTC'
        task_id = self.mutate('/api/maintenance', dict(title='Check a window', repeat_mode='after_completion',
                                                      repeat_interval=1, repeat_unit='days')).json['id']
        instant = datetime(2024, 2, 3, 2, tzinfo=timezone.utc)
        with mock.patch('app.datetime', wraps=datetime) as clock:
            clock.now.side_effect = lambda tz: instant.astimezone(tz)
            self.assertEqual(self.client.get('/api/maintenance').json['today'], '2024-02-02')
            result = self.mutate('/api/owner/guide/publish', {'source': json.dumps(draft), 'base': initial['base']})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(self.mutate(f'/api/maintenance/{task_id}', {'done': True}, 'patch').status_code, 200)
            checklist = self.client.get('/api/maintenance').json
        self.assertEqual(checklist['today'], '2024-02-03')
        item = next(item for item in checklist['items'] if item['id'] == task_id)
        self.assertEqual((item['due_date'], item['last_completed']), ('2024-02-04', '2024-02-03'))

    def test_calendar_is_owner_only_and_exports_incomplete_dated_tasks(self):
        path = '/api/maintenance.ics'
        self.assertEqual(self.client.get(path).status_code, 401)
        self.login()
        title = 'Clean, check; rinse\\dry\n' + 'é' * 40
        for body in (dict(title=title, due_date='2028-02-29', detail='Private notes not exported'),
                     dict(title='Completed dated job', due_date='2028-02-29', done=True),
                     dict(title='Undated job')):
            self.assertEqual(self.mutate('/api/maintenance', body).status_code, 201)
        calendar = self.client.get(path)
        self.assertEqual(calendar.status_code, 200)
        self.assertEqual(calendar.content_type, 'text/calendar; charset=utf-8')
        self.assertEqual(calendar.headers['Cache-Control'], 'no-store')
        self.assertTrue(all(len(line) <= 75 for line in calendar.data.split(b'\r\n')))
        unfolded = calendar.get_data(as_text=True).replace('\r\n ', '')
        self.assertEqual(unfolded.count('BEGIN:VEVENT'), 1)
        self.assertIn('DTSTART;VALUE=DATE:20280229\r\n', unfolded)
        self.assertIn('SUMMARY:Clean\\, check\\; rinse\\\\dry\\n' + 'é' * 40 + '\r\n', unfolded)
        self.assertNotIn('Private notes not exported', unfolded)

    def test_calendar_without_incomplete_dated_tasks_returns_no_content(self):
        self.login()
        self.assertEqual(self.mutate('/api/maintenance', dict(title='Finished job', due_date='2028-02-29', done=True)).status_code, 201)
        response = self.client.get('/api/maintenance.ics')
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.data, b'')
        self.assertNotIn('Content-Disposition', response.headers)

    def test_existing_todo_schema_migrates_without_reseeding(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            with sqlite3.connect(Path(directory) / 'house.sqlite3') as db:
                db.execute('CREATE TABLE tasks (id TEXT PRIMARY KEY, done INTEGER NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL)')
                db.execute("INSERT INTO tasks VALUES ('existing', 1, 'Existing to-do', 'Saved notes')")
            with create_app({**self.config, 'DATA_DIR': directory}).test_client() as client:
                headers = {'X-CSRF-Token': client.get('/api/session').json['csrf']}
                client.post('/api/login', json={'password': 'welcome-home'}, headers=headers)
                self.assertEqual(client.get('/api/maintenance').json['items'], [
                    dict(id='existing', done=True, title='Existing to-do', detail='Saved notes', due_date=None,
                         repeat_mode=None, repeat_interval=None, repeat_unit=None, last_completed=None, system_id='')])

    def test_legacy_checklist_migrates_and_deletions_do_not_reappear(self):
        import sqlite3
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'house.sqlite3'
            with sqlite3.connect(database) as db:
                db.execute('CREATE TABLE tasks (id TEXT PRIMARY KEY, done INTEGER NOT NULL)')
                db.execute("INSERT INTO tasks VALUES ('filter', 1)")
            config = {**self.config, 'DATA_DIR': directory}
            for restart in range(2):
                with create_app(config).test_client() as client:
                    token = client.get('/api/session').json['csrf']
                    token = client.post('/api/login', json={'password': 'welcome-home'}, headers={'X-CSRF-Token': token}).json['csrf']
                    headers = {'X-CSRF-Token': token}
                    checklist = client.get('/api/maintenance').json
                    self.assertTrue(checklist['tasks']['filter'])
                    self.assertTrue(next(item for item in checklist['items'] if item['id'] == 'filter')['title'])
                    if restart == 0:
                        self.assertEqual(client.delete('/api/maintenance/detectors', json={}, headers=headers).status_code, 200)
                        self.assertEqual(client.post('/api/maintenance', json={'title': 'Custom renovation job'}, headers=headers).status_code, 201)
                    else:
                        self.assertNotIn('detectors', checklist['tasks'])
                        self.assertIn('Custom renovation job', [item['title'] for item in checklist['items']])

    def test_interrupted_checklist_upgrade_rolls_back_schema_and_data(self):
        import sqlite3
        from pathlib import Path
        from unittest.mock import patch
        connect = sqlite3.connect
        class InterruptedUpgrade(sqlite3.Connection):
            def execute(self, sql, *args):
                if 'ADD COLUMN detail' in sql:
                    raise RuntimeError('Simulated shutdown during upgrade')
                return super().execute(sql, *args)
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'house.sqlite3'
            with connect(database) as db:
                db.execute('CREATE TABLE tasks (id TEXT PRIMARY KEY, done INTEGER NOT NULL)')
                db.execute("INSERT INTO tasks VALUES ('filter', 1)")
            config = {**self.config, 'DATA_DIR': directory}
            with patch('app.sqlite3.connect', side_effect=lambda *args, **kwargs: connect(*args, **kwargs, factory=InterruptedUpgrade)):
                with self.assertRaisesRegex(RuntimeError, 'Simulated shutdown'):
                    create_app(config)
            with connect(database) as db:
                self.assertEqual([column[1] for column in db.execute('PRAGMA table_info(tasks)')], ['id', 'done'])
                self.assertEqual(db.execute('SELECT done FROM tasks').fetchone()[0], 1)
            create_app(config)
            with connect(database) as db:
                self.assertEqual(db.execute("SELECT title, done FROM tasks WHERE id = 'filter'").fetchone(), ('Check the HVAC filter', 1))

    def test_custom_inventory_updates_devices_but_preserves_saved_settings(self):
        self.login()
        self.assertEqual(self.mutate('/api/devices/living-lamp', {'brightness': 31}, 'patch').status_code, 200)
        path = Path(self.directory.name) / 'devices.json'
        inventory = [
            {'id': 'study-fan', 'name': 'Standing fan', 'room': 'Study', 'kind': 'fan'},
            {'id': 'living-lamp', 'name': 'Desk lamp', 'room': 'Study', 'kind': 'light'},
        ]
        path.write_text(json.dumps(inventory), encoding='utf-8')
        self.client = create_app({**self.config, 'DEVICE_CONFIG': path}).test_client()
        self.csrf = self.client.get('/api/session').json['csrf']
        self.login()

        devices = self.client.get('/api/devices').json['devices']
        self.assertEqual([device['id'] for device in devices], ['study-fan', 'living-lamp'])
        self.assertEqual(devices[0]['speed'], 'low')
        self.assertEqual(devices[1], {**inventory[1], 'on': True, 'brightness': 31})
        self.assertEqual(self.mutate('/api/devices/porch-light', {'on': False}, 'patch').status_code, 404)
        scene = self.mutate('/api/scenes/away', {}).json['devices']
        self.assertEqual([device['id'] for device in scene], ['study-fan', 'living-lamp'])
        self.assertFalse(scene[1]['on'])

    def test_invalid_inventory_reports_the_entry_at_startup(self):
        path = Path(self.directory.name) / 'devices.json'
        config = {**self.config, 'DEVICE_CONFIG': path}
        device = {'id': 'study-fan', 'name': 'Standing fan', 'room': 'Study', 'kind': 'fan'}
        for contents, message in (
            ('[', r'Invalid JSON at line 1, column'),
            (json.dumps([device, device]), r'Device 2\.id is already used'),
            (json.dumps([{**device, 'kind': 'switch'}]), r'Device 1\.kind'),
        ):
            with self.subTest(contents=contents):
                path.write_text(contents, encoding='utf-8')
                with self.assertRaisesRegex(RuntimeError, r'Check devices\.json: ' + message):
                    create_app(config)
    def test_scenes_have_documented_effects(self):
        self.login()
        self.mutate('/api/devices/living-lamp', {'brightness': 31}, 'patch')
        devices = self.mutate('/api/scenes/away', {}).json['devices']
        self.assertTrue(all(not device['on'] for device in devices if device['kind'] != 'climate'))
        self.assertEqual(next(device['brightness'] for device in devices if device['id'] == 'living-lamp'), 31)
        self.assertEqual(next(device['target'] for device in devices if device['kind'] == 'climate'), 78)
        devices = self.mutate('/api/scenes/evening', {}).json['devices']
        self.assertTrue(all(device['on'] and device['brightness'] == 45 for device in devices if device['kind'] == 'light'))
        self.assertEqual(self.mutate('/api/scenes/not-real', {}).status_code, 400)

    def test_light_dimming_and_power_remain_consistent(self):
        self.login()
        def update(changes):
            response = self.mutate('/api/devices/living-lamp', changes, 'patch')
            self.assertEqual(response.status_code, 200)
            return response.json['device']
        self.assertFalse(update({'brightness': 0})['on'])
        restored = update({'on': True})
        self.assertTrue(restored['on'])
        self.assertGreater(restored['brightness'], 0)
        update({'on': False})
        dimmed = update({'brightness': 25})
        self.assertTrue(dimmed['on'])
        self.assertEqual(dimmed['brightness'], 25)
        off = update({'on': False, 'brightness': 31})
        self.assertFalse(off['on'])
        self.assertEqual(off['brightness'], 31)

    def test_non_demo_requires_strong_credentials(self):
        for extra in ({'OWNER_PASSWORD': ''}, {'SECRET_KEY': 'short'}):
            config = {**self.config, 'DEMO_MODE': False, 'OWNER_PASSWORD': 'a-long-owner-password', **extra}
            with self.assertRaises(RuntimeError):
                create_app(config)

    def test_fresh_demo_generates_private_stable_session_key(self):
        from pathlib import Path
        config = {**self.config, 'SECRET_KEY': ''}
        first = create_app(config)
        keyfile = Path(self.directory.name) / 'session.key'
        self.assertEqual(keyfile.stat().st_mode & 0o777, 0o600)
        second = create_app(config)
        self.assertEqual(first.config['SECRET_KEY'], second.config['SECRET_KEY'])
        self.assertGreaterEqual(len(first.config['SECRET_KEY']), 32)

    def test_local_owner_password_replaces_the_demo_password(self):
        self.assertTrue(self.client.get('/api/session').json['demo_password'])
        config = {**self.config, 'OWNER_PASSWORD': 'my-local-test-password'}
        self.client = create_app(config).test_client()
        session_info = self.client.get('/api/session').json
        self.csrf = session_info['csrf']
        self.assertTrue(session_info['demo'])
        self.assertFalse(session_info['demo_password'])
        self.assertEqual(self.mutate('/api/login', {'password': 'welcome-home'}).status_code, 401)
        self.assertEqual(self.mutate('/api/login', {'password': config['OWNER_PASSWORD']}).status_code, 200)

    def test_rate_limit_and_security_headers(self):
        for _ in range(10):
            self.assertEqual(self.mutate('/api/login', {'password': 'wrong'}).status_code, 401)
        self.assertEqual(self.mutate('/api/login', {'password': 'wrong'}).status_code, 429)
        response = self.client.get('/')
        self.assertEqual(response.headers['X-Frame-Options'], 'DENY')
        self.assertIn("script-src 'self'", response.headers['Content-Security-Policy'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        response.close()

    def test_default_port_and_port_override(self):
        self.assertEqual(DEFAULT_PORT, 8765)
        with mock.patch.dict('os.environ', {}, clear=True):
            self.assertEqual(resolve_port(), 8765)
        with mock.patch.dict('os.environ', {'PORT': ''}, clear=True):
            self.assertEqual(resolve_port(), 8765)
        with mock.patch.dict('os.environ', {'PORT': '9000'}, clear=True):
            self.assertEqual(resolve_port(), 9000)
        self.assertEqual(resolve_port(' 8765 '), 8765)
        for bad in ('0', '-1', '65536', 'abc', '8080.5', True):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    resolve_port(bad)


if __name__ == '__main__':
    unittest.main()

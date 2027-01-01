import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError, URLError

from app import create_app
from devices import HomeAssistantAdapter


URL = 'https://ha.example.org'
TOKEN = 'test-placeholder'
PLUG = {'id': 'example-plug', 'name': 'Example smart plug', 'room': 'Hall',
        'kind': 'plug', 'entity_id': 'switch.example_smart_plug'}
INVENTORY = [
    {'id': 'lamp', 'name': 'Lamp', 'room': 'Study', 'kind': 'light', 'entity_id': 'light.reading'},
    {'id': 'thermostat', 'name': 'Thermostat', 'room': 'Study', 'kind': 'climate', 'entity_id': 'climate.study'},
    {'id': 'fan', 'name': 'Fan', 'room': 'Study', 'kind': 'fan', 'entity_id': 'fan.ceiling'},
    {'id': 'switch', 'name': 'Plug', 'room': 'Hall', 'kind': 'fan', 'entity_id': 'switch.plug'},
    {'id': 'missing-light', 'name': 'Missing light', 'room': 'Hall', 'kind': 'light', 'entity_id': 'light.missing'},
    {'id': 'unmapped', 'name': 'Unmapped', 'room': 'Hall', 'kind': 'light'},
    {'id': 'away', 'name': 'Away', 'room': 'House', 'kind': 'scene', 'entity_id': 'scene.example_away'},
]
STATES = {
    'light.reading': {'state': 'on', 'attributes': {'brightness': 128, 'supported_color_modes': ['brightness']}},
    'climate.study': {'state': 'heat', 'attributes': {'current_temperature': 21.5, 'temperature': 22,
                      'min_temp': 10, 'max_temp': 30, 'target_temp_step': 0.5, 'hvac_modes': ['off', 'heat', 'cool']}},
    'fan.ceiling': {'state': 'on', 'attributes': {'percentage': 66, 'supported_features': 1}},
    'switch.plug': {'state': 'off', 'attributes': {}},
    'light.unlisted': {'state': 'on', 'attributes': {}},
    'scene.example_away': {'state': 'unknown', 'attributes': {}},
}


class HomeAssistantTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = temporary.name
        path = Path(directory) / 'devices.json'
        path.write_text(json.dumps(INVENTORY), encoding='utf-8')
        self.options = {'TESTING': True, 'DATA_DIR': directory, 'DEVICE_CONFIG': path, 'DEMO_MODE': True,
                        'OWNER_PASSWORD': '', 'SECRET_KEY': 'test-only-session-key', 'HA_URL': URL, 'HA_TOKEN': TOKEN}
        opener = mock.patch('urllib.request.OpenerDirector.open', side_effect=self.fake_ha)
        self.open = opener.start()
        self.addCleanup(opener.stop)
        self.calls = []
        self.app = create_app(self.options)
        self.client = self.app.test_client()
        self.csrf = self.client.get('/api/session').json['csrf']

    def fake_ha(self, request, *, timeout):
        self.assertEqual(request.headers['Authorization'], f'Bearer {TOKEN}')
        self.assertEqual(timeout, 3)
        self.assertTrue(request.full_url.startswith(f'{URL}/api/'))
        endpoint = request.full_url.removeprefix(f'{URL}/api/')
        if request.get_method() == 'POST':
            self.assertEqual(request.headers['Content-type'], 'application/json')
            self.calls.append((endpoint, json.loads(request.data)))
            return io.BytesIO(b'[]')
        if endpoint == 'states':
            data = [{'entity_id': entity, **record} for entity, record in STATES.items()]
        elif endpoint == 'config':
            data = {'unit_system': {'temperature': '°C'}}
        else:
            try:
                data = STATES[endpoint.removeprefix('states/')]
            except KeyError:
                raise HTTPError(request.full_url, 404, 'Not found', {}, io.BytesIO(b'{}')) from None
        return io.BytesIO(json.dumps(data).encode())

    def mutate(self, path, data, method='post'):
        return getattr(self.client, method)(path, json=data, headers={'X-CSRF-Token': self.csrf})

    def login(self):
        result = self.mutate('/api/login', {'password': 'welcome-home'})
        self.assertEqual(result.status_code, 200)
        self.csrf = result.json['csrf']

    def configure_plug(self):
        self.options['DEVICE_CONFIG'].write_text(json.dumps([PLUG]), encoding='utf-8')
        self.app = create_app(self.options)
        self.client = self.app.test_client()
        self.csrf = self.client.get('/api/session').json['csrf']

    def test_plug_snapshot_and_power_services(self):
        self.configure_plug()
        self.login()
        entity = PLUG['entity_id']
        path = f"/api/devices/{PLUG['id']}"
        record = {'state': 'off', 'attributes': {'percentage': 66}}
        with mock.patch.dict(STATES, {entity: record}):
            snapshot = self.client.get('/api/devices').json
            public_plug = {key: value for key, value in PLUG.items() if key != 'entity_id'}
            self.assertEqual(snapshot['devices'], [{**public_plug, 'on': False, 'available': True}])
            for on in (True, False):
                response = self.mutate(path, {'on': on}, 'patch')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json['device'], {**public_plug, 'on': on, 'available': True})
                record['state'] = 'on' if on else 'off'
                self.assertIs(self.client.get('/api/devices').json['devices'][0]['on'], on)
            self.assertEqual(self.calls, [
                ('services/switch/turn_on', {'entity_id': entity}),
                ('services/switch/turn_off', {'entity_id': entity}),
            ])
            self.calls.clear()
            for changes in ({}, {'on': 'on'}, {'speed': 'high'}, {'brightness': 50}, {'target': 72}):
                with self.subTest(changes=changes):
                    self.assertEqual(self.mutate(path, changes, 'patch').status_code, 400)
            for state in ('unknown', 'unavailable', 'unexpected'):
                with self.subTest(state=state):
                    record['state'] = state
                    self.assertFalse(self.client.get('/api/devices').json['devices'][0]['available'])
                    self.assertEqual(self.mutate(path, {'on': True}, 'patch').status_code, 503)
        self.assertFalse(self.client.get('/api/devices').json['devices'][0]['available'])
        self.assertEqual(self.calls, [])

    def test_plug_mapping_rejects_other_domains_and_invalid_switch_ids(self):
        for entity in ('light.example_smart_plug', 'fan.example_smart_plug', 'switch.'):
            with self.subTest(entity=entity):
                self.options['DEVICE_CONFIG'].write_text(json.dumps([{**PLUG, 'entity_id': entity}]), encoding='utf-8')
                with self.assertRaisesRegex(RuntimeError, r'Device 1\.entity_id'):
                    create_app(self.options)
        self.open.assert_not_called()

    def test_guest_routes_and_guide_do_not_expose_plug_data(self):
        self.configure_plug()
        self.app.config['API_TOKEN'] = 'fictional-shortcuts-token'
        for path in ('/guest', '/guest/card', '/api/guide', '/api/session'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                for key in ('id', 'name', 'entity_id'):
                    self.assertNotIn(PLUG[key], response.get_data(as_text=True))
        self.assertEqual(self.client.get('/api/devices').status_code, 401)
        self.assertEqual(self.mutate(f"/api/devices/{PLUG['id']}", {'on': True}, 'patch').status_code, 401)
        self.assertEqual(self.client.get('/api/shortcuts/status').status_code, 401)
        self.assertEqual(self.client.post(f"/api/shortcuts/devices/{PLUG['id']}", json={'action': 'toggle'}).status_code, 401)
        self.login()
        self.assertNotIn(PLUG['id'], self.client.get('/api/guide').get_data(as_text=True))
        self.open.assert_not_called()

    def test_shortcuts_use_mapped_home_assistant_devices_and_scenes(self):
        self.app.config['API_TOKEN'] = 'fictional-shortcuts-token'
        headers = {'Authorization': 'Bearer fictional-shortcuts-token'}
        status = self.client.get('/api/shortcuts/status', headers=headers)
        self.assertEqual(status.status_code, 200)
        self.assertIn({'name': 'Study', 'lights': ['lamp']}, status.json['rooms'])
        self.assertEqual(status.json['scenes'], ['away'])
        self.assertNotIn('entity_id', status.get_data(as_text=True))
        self.open.assert_not_called()
        for path, body in (
            ('rooms/Study/lights', {'action': 'on', 'brightness': 40}),
            ('devices/thermostat', {'action': 'on', 'target': 21.5}),
            ('scenes/away', {}),
        ):
            with self.subTest(path=path):
                result = self.client.post(f'/api/shortcuts/{path}', json=body, headers=headers)
                self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.calls, [
            ('services/light/turn_on', {'entity_id': 'light.reading', 'brightness_pct': 40}),
            ('services/climate/turn_on', {'entity_id': 'climate.study'}),
            ('services/climate/set_temperature', {'entity_id': 'climate.study', 'temperature': 21.5}),
            ('services/scene/turn_on', {'entity_id': 'scene.example_away'}),
        ])
        unavailable = self.client.post('/api/shortcuts/rooms/Hall/lights', json={'action': 'on'}, headers=headers)
        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(unavailable.json['code'], 'device_backend_error')
        self.assertEqual(len(self.calls), 4)

    def test_owner_only_snapshot_normalizes_mapped_states_without_exposing_token(self):
        self.assertIsInstance(self.app.extensions['devices'], HomeAssistantAdapter)
        self.assertEqual(self.client.get('/api/devices').status_code, 401)
        self.assertEqual(self.mutate('/api/scenes/away', {}).status_code, 401)
        self.open.assert_not_called()
        self.login()
        response = self.client.get('/api/devices')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertNotIn(TOKEN, response.get_data(as_text=True))
        self.assertNotIn('entity_id', response.get_data(as_text=True))
        snapshot = response.json
        self.assertEqual(snapshot['provider'], 'home_assistant')
        self.assertEqual(snapshot['health'], 'connected')
        self.assertEqual(snapshot['url'], URL)
        self.assertEqual(snapshot['scenes'], ['away'])
        self.assertEqual([device['id'] for device in snapshot['devices']],
                         ['lamp', 'thermostat', 'fan', 'switch', 'missing-light'])
        light, climate, fan, plug, missing = snapshot['devices']
        self.assertEqual(light['brightness'], 50)
        self.assertTrue(light['dimmable'])
        self.assertEqual((climate['temperature'], climate['target'], climate['temperature_unit']), (21.5, 22, '°C'))
        self.assertEqual(climate['modes'], ['off', 'heat', 'cool'])
        self.assertEqual(climate['target_step'], 0.5)
        self.assertEqual(fan['speed'], 'medium')
        self.assertFalse(plug['on'])
        self.assertFalse(plug['has_speed'])
        self.assertFalse(missing['available'])

    def test_controls_call_ha_services_with_mapped_ids_and_validate_settings(self):
        self.login()
        patches = [
            ('lamp', {'brightness': 41}, 'light/turn_on', {'entity_id': 'light.reading', 'brightness_pct': 41}),
            ('lamp', {'brightness': 0}, 'light/turn_off', {'entity_id': 'light.reading'}),
            ('thermostat', {'target': 22.5}, 'climate/set_temperature', {'entity_id': 'climate.study', 'temperature': 22.5}),
            ('thermostat', {'mode': 'cool'}, 'climate/set_hvac_mode', {'entity_id': 'climate.study', 'hvac_mode': 'cool'}),
            ('fan', {'speed': 'low'}, 'fan/turn_on', {'entity_id': 'fan.ceiling', 'percentage': 33}),
            ('fan', {'speed': 'medium'}, 'fan/turn_on', {'entity_id': 'fan.ceiling', 'percentage': 66}),
            ('fan', {'speed': 'high'}, 'fan/turn_on', {'entity_id': 'fan.ceiling', 'percentage': 100}),
            ('switch', {'on': True}, 'switch/turn_on', {'entity_id': 'switch.plug'}),
        ]
        for device_id, data, service, expected in patches:
            with self.subTest(device=device_id, data=data):
                result = self.mutate(f'/api/devices/{device_id}', data, 'patch')
                self.assertEqual(result.status_code, 200, result.json)
                self.assertEqual(result.json['device']['id'], device_id)
                self.assertEqual(self.calls.pop(), (f'services/{service}', expected))
        self.assertEqual(self.mutate('/api/scenes/away', {}).status_code, 200)
        self.assertEqual(self.calls.pop(), ('services/scene/turn_on', {'entity_id': 'scene.example_away'}))
        for device_id, changes in [('switch', {'speed': 'high'}), ('thermostat', {'target': 72}),
                                   ('thermostat', {'mode': 'auto'}), ('lamp', {'brightness': True})]:
            self.assertEqual(self.mutate(f'/api/devices/{device_id}', changes, 'patch').status_code, 400)
        self.assertEqual(self.mutate('/api/scenes/morning', {}).status_code, 400)
        self.assertEqual(self.mutate('/api/devices/unmapped', {'on': True}, 'patch').status_code, 404)
        self.assertEqual(self.calls, [])

    def test_unavailable_backend_does_not_fall_back_and_recovers_on_next_snapshot(self):
        self.login()
        self.open.side_effect = URLError('not reachable')
        result = self.client.get('/api/devices').json
        self.assertEqual((result['provider'], result['health'], result['devices']), ('home_assistant', 'unreachable', []))
        self.assertEqual(result['url'], URL)
        self.assertEqual(self.mutate('/api/devices/lamp', {'on': False}, 'patch').status_code, 503)
        self.assertEqual(self.mutate('/api/scenes/away', {}).status_code, 503)
        self.assertEqual(self.client.get('/api/maintenance').status_code, 200)
        self.open.side_effect = self.fake_ha
        self.assertEqual(self.client.get('/api/devices').json['health'], 'connected')

    def test_acknowledged_fan_and_switch_power_is_returned_even_when_ha_state_lags(self):
        self.login()
        for device, entity, on in [('switch', 'switch.plug', True), ('fan', 'fan.ceiling', False)]:
            with self.subTest(device=device):
                path = f'/api/devices/{device}'
                response = self.mutate(path, {'on': on}, 'patch')
                self.assertEqual(response.status_code, 200)
                self.assertIs(response.json['device']['on'], on)
                self.assertNotEqual(STATES[entity]['state'], 'on' if on else 'off')
                reverse = self.mutate(path, {'on': not response.json['device']['on']}, 'patch')
                self.assertIs(reverse.json['device']['on'], not on)
                domain = entity.split('.')[0]
                expected = ('turn_on', 'turn_off') if on else ('turn_off', 'turn_on')
                self.assertEqual(self.calls, [(f'services/{domain}/{service}', {'entity_id': entity})
                                              for service in expected])
                self.calls.clear()

    def test_turning_off_fan_clears_speed_so_the_same_speed_can_be_selected_again(self):
        self.login()
        path = '/api/devices/fan'
        stopped = self.mutate(path, {'on': False}, 'patch')
        self.assertEqual(stopped.status_code, 200)
        self.assertIsNone(stopped.json['device']['speed'])
        restarted = self.mutate(path, {'speed': 'medium'}, 'patch')
        self.assertEqual(restarted.status_code, 200)
        self.assertTrue(restarted.json['device']['on'])
        self.assertEqual(restarted.json['device']['speed'], 'medium')
        self.assertEqual(self.calls, [
            ('services/fan/turn_off', {'entity_id': 'fan.ceiling'}),
            ('services/fan/turn_on', {'entity_id': 'fan.ceiling', 'percentage': 66}),
        ])

    def test_rejected_credentials_and_invalid_json_report_sanitized_unavailable_status(self):
        self.login()
        self.open.side_effect = HTTPError(f'{URL}/api/states', 401, TOKEN, {}, io.BytesIO(TOKEN.encode()))
        response = self.client.get('/api/devices')
        self.assertEqual(response.json['health'], 'unreachable')
        self.assertNotIn(TOKEN, response.get_data(as_text=True))
        self.open.side_effect = None
        self.open.return_value = io.BytesIO(b'not-json')
        self.assertEqual(self.client.get('/api/devices').json['health'], 'unreachable')

    def test_scene_deleted_from_ha_is_reported_without_sending_a_service_call(self):
        self.login()
        with mock.patch.dict(STATES):
            del STATES['scene.example_away']
            result = self.mutate('/api/scenes/away', {})
        self.assertEqual(result.status_code, 503)
        self.assertIn('not found in Home Assistant', result.json['error'])
        self.assertEqual(self.calls, [])

    def test_partial_configuration_keeps_mock_inventory_and_never_contacts_ha(self):
        for setting in ('HA_URL', 'HA_TOKEN'):
            with self.subTest(setting=setting):
                app = create_app({**self.options, setting: ''})
                with app.test_client() as self.client:
                    self.csrf = self.client.get('/api/session').json['csrf']
                    self.login()
                    snapshot = self.client.get('/api/devices').json
                self.assertEqual((snapshot['provider'], snapshot['health']), ('mock', 'simulated'))
                self.assertEqual(len(snapshot['devices']), 6)
                self.assertNotIn('url', snapshot)
                self.assertNotIn('entity_id', snapshot['devices'][0])
        self.open.assert_not_called()

    def test_bundled_example_never_supplies_live_mappings(self):
        sample = Path(__file__).resolve().parents[1] / 'config' / 'devices.example.json'
        self.app = create_app({**self.options, 'DEVICE_CONFIG': sample})
        self.client = self.app.test_client()
        self.csrf = self.client.get('/api/session').json['csrf']
        self.login()
        snapshot = self.client.get('/api/devices').json
        self.assertEqual(snapshot['health'], 'connected')
        self.assertEqual(snapshot['devices'], [])
        self.assertEqual(snapshot['scenes'], [])

    def test_invalid_mapping_and_unsafe_url_are_rejected(self):
        for url in ('file:///example', 'https://name:password@example.org', 'https://ha.example.org/?secret=value'):
            with self.subTest(url=url), self.assertRaisesRegex(RuntimeError, 'HA_URL'):
                create_app({**self.options, 'HA_URL': url})
        bad_devices = [{**INVENTORY[0], 'entity_id': 'switch.reading'}]
        self.options['DEVICE_CONFIG'].write_text(json.dumps(bad_devices), encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, r'Device 1\.entity_id'):
            create_app(self.options)
        self.open.assert_not_called()

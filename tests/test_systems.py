import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app


class SystemsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        samples = Path(__file__).resolve().parents[1] / 'config'
        self.config = {
            'TESTING': True, 'DATA_DIR': directory.name, 'DEMO_MODE': True, 'OWNER_PASSWORD': '',
            'HOUSE_CONFIG': samples / 'house.example.json', 'DEVICE_CONFIG': samples / 'devices.example.json',
        }
        self.start_app()

    def start_app(self):
        self.client = create_app(self.config).test_client()
        self.csrf = self.client.get('/api/session').json['csrf']

    def mutate(self, method, path, body, csrf=None):
        return self.client.open(path, method=method, json=body,
                                headers={'X-CSRF-Token': self.csrf if csrf is None else csrf})

    def login(self):
        result = self.mutate('POST', '/api/login', {'password': 'welcome-home'})
        self.assertEqual(result.status_code, 200)
        self.csrf = result.json['csrf']

    def systems(self):
        result = self.client.get('/api/systems')
        self.assertEqual(result.status_code, 200)
        return {system['id']: system for system in result.json['systems']}

    def tasks(self):
        fields = ('id', 'title', 'detail', 'done', 'system_id')
        return {item['id']: {field: item[field] for field in fields}
                for item in self.client.get('/api/maintenance').json['items']}

    def test_recurring_task_keeps_system_link_when_completed(self):
        self.login()
        result = self.mutate('POST', '/api/maintenance', {
            'title': 'Example recurring job', 'system_id': 'hvac-main',
            'repeat_mode': 'after_completion', 'repeat_interval': 1, 'repeat_unit': 'months',
        })
        self.assertEqual(result.status_code, 201)
        task_id = result.json['id']
        self.assertEqual(self.mutate('PATCH', f'/api/maintenance/{task_id}', {'done': True}).status_code, 200)
        task = next(item for item in self.client.get('/api/maintenance').json['items'] if item['id'] == task_id)
        self.assertEqual(task['system_id'], 'hvac-main')
        self.assertFalse(task['done'])
        self.assertIsNotNone(task['last_completed'])
        self.assertGreater(task['due_date'], task['last_completed'])

    def test_systems_require_owner_and_mutations_require_csrf(self):
        self.assertEqual(self.client.get('/api/systems').status_code, 401)
        for method, path, body in (
            ('POST', '/api/systems', {'name': 'Example fan'}),
            ('PATCH', '/api/systems/hvac-main', {'name': 'Example fan'}),
            ('DELETE', '/api/systems/hvac-main', {}),
        ):
            with self.subTest(method=method):
                self.assertEqual(self.mutate(method, path, body).status_code, 401)
        self.login()
        self.assertEqual(self.mutate('DELETE', '/api/systems/hvac-main', {}, csrf='wrong').status_code, 403)
        self.assertIn('hvac-main', self.systems())
        self.assertEqual(self.mutate('POST', '/api/logout', {}).status_code, 200)
        self.assertEqual(self.client.get('/api/systems').status_code, 401)

    def test_crud_and_persistence_across_app_instances_including_empty_directory(self):
        self.login()
        self.assertEqual(set(self.systems()), {'hvac-main', 'water-heater', 'kitchen-fridge'})
        created = self.mutate('POST', '/api/systems', {'name': '  Example fan  '})
        self.assertEqual(created.status_code, 201)
        system_id = created.json['id']
        path = f'/api/systems/{system_id}'
        self.assertEqual(created.json['system'], {
            'id': system_id, 'name': 'Example fan', 'category': 'other', 'location': '', 'model': '', 'serial': '',
            'filter_size': '', 'manual_url': '', 'warranty': '', 'service_provider': '', 'service_contact': '', 'notes': '',
        })
        changes = {
            'category': 'electrical', 'location': 'Attic', 'model': 'Example FN-1', 'serial': 'EX-FN-1',
            'filter_size': 'Example screen', 'manual_url': 'https://example.com/manuals/fan',
            'warranty': 'Example parts warranty', 'service_provider': 'Example Electric',
            'service_contact': '+1 (202) 555-0194', 'notes': '  Example note  ',
        }
        updated = self.mutate('PATCH', path, changes)
        self.assertEqual(updated.status_code, 200)
        expected = {**created.json['system'], **changes, 'notes': 'Example note'}
        self.assertEqual(updated.json, {'ok': True, 'system': expected})
        self.assertEqual(self.mutate('DELETE', '/api/systems/hvac-main', {}).json, {'ok': True})

        self.start_app()
        self.login()
        self.assertNotIn('hvac-main', self.systems())
        self.assertEqual(self.systems()[system_id], expected)
        for item in self.systems():
            self.assertEqual(self.mutate('DELETE', f'/api/systems/{item}', {}).status_code, 200)
        self.assertEqual(self.mutate('PATCH', path, {'name': 'Example fan'}).status_code, 404)
        self.assertEqual(self.mutate('DELETE', path, {}).status_code, 404)
        self.start_app()
        self.login()
        self.assertEqual(self.client.get('/api/systems').json, {'systems': []})

    def test_validation_rejects_bad_system_fields_without_changes(self):
        self.login()
        before = self.systems()
        self.assertEqual(self.mutate('POST', '/api/systems', {'location': 'Hall'}).status_code, 400)
        for body in (
            [], {}, {'name': ''}, {'name': '   '}, {'name': 'x' * 121}, {'name': 42},
            {'category': 'invalid'}, {'category': ''}, {'category': []}, {'id': 'hvac-main'},
            {'manual_url': 'javascript:alert(1)'}, {'manual_url': '//example.com'}, {'manual_url': 'https://'},
            {'manual_url': 'https://example.com/' + 'x' * 500}, {'location': 'x' * 121},
            {'model': 'x' * 121}, {'serial': 'x' * 121}, {'filter_size': 'x' * 121},
            {'warranty': 'x' * 241}, {'service_provider': 'x' * 161}, {'service_contact': 123},
            {'notes': 'x' * 1001},
        ):
            with self.subTest(body=body):
                create = {'name': 'Example system', **body} if body and isinstance(body, dict) else body
                self.assertEqual(self.mutate('POST', '/api/systems', create).status_code, 400)
                self.assertEqual(self.mutate('PATCH', '/api/systems/hvac-main', body).status_code, 400)
        self.assertEqual(self.systems(), before)
        updated = self.mutate('PATCH', '/api/systems/hvac-main', {'manual_url': ''})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json['system']['manual_url'], '')

    def test_tasks_can_link_move_and_unlink_without_deleting_tasks(self):
        self.login()
        self.assertEqual(self.tasks()['filter']['system_id'], 'hvac-main')
        created = self.mutate('POST', '/api/maintenance', {'title': 'Example job', 'system_id': 'water-heater'})
        self.assertEqual(created.status_code, 201)
        task_id = created.json['id']
        path = f'/api/maintenance/{task_id}'
        self.assertEqual(self.tasks()[task_id]['system_id'], 'water-heater')
        for system_id in (None, 1, 'x' * 121, 'missing'):
            with self.subTest(system_id=system_id):
                self.assertEqual(self.mutate('POST', '/api/maintenance', {'title': 'Example', 'system_id': system_id}).status_code, 400)
                self.assertEqual(self.mutate('PATCH', path, {'system_id': system_id}).status_code, 400)
        self.assertEqual(self.tasks()[task_id]['system_id'], 'water-heater')
        self.assertEqual(self.mutate('PATCH', path, {'system_id': ''}).status_code, 200)
        self.assertEqual(self.tasks()[task_id]['system_id'], '')
        self.assertEqual(self.mutate('PATCH', path, {'system_id': 'hvac-main', 'done': True}).status_code, 200)
        self.assertEqual(self.tasks()[task_id]['system_id'], 'hvac-main')
        self.assertEqual(self.mutate('DELETE', '/api/systems/hvac-main', {}).status_code, 200)
        tasks = self.tasks()
        self.assertEqual(tasks['filter']['system_id'], '')
        self.assertEqual(tasks[task_id], {'id': task_id, 'title': 'Example job', 'detail': '', 'done': True, 'system_id': ''})
        self.start_app()
        self.login()
        self.assertEqual(self.tasks(), tasks)

    def test_migration_links_existing_filter_without_reseeding_tasks(self):
        with tempfile.TemporaryDirectory() as directory:
            with sqlite3.connect(Path(directory) / 'house.sqlite3') as db:
                db.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, done INTEGER NOT NULL, title TEXT, detail TEXT)")
                db.execute("INSERT INTO tasks VALUES ('filter', 1, 'Check the HVAC filter', 'Example task · Replace as needed')")
            self.config['DATA_DIR'] = directory
            self.start_app()
            self.login()
            self.assertEqual(self.tasks(), {'filter': {
                'id': 'filter', 'title': 'Check the HVAC filter', 'detail': 'Example task · Replace as needed',
                'done': True, 'system_id': 'hvac-main',
            }})
            self.assertEqual(self.mutate('PATCH', '/api/maintenance/filter', {'system_id': ''}).status_code, 200)
            self.start_app()
            self.login()
            self.assertEqual(self.tasks()['filter']['system_id'], '')

    def test_migration_leaves_repurposed_filter_unlinked(self):
        for title, detail in (
            ('Custom filter task', 'Example task · Replace as needed'),
            ('Check the HVAC filter', 'Custom notes'),
        ):
            with self.subTest(title=title, detail=detail), tempfile.TemporaryDirectory() as directory:
                with sqlite3.connect(Path(directory) / 'house.sqlite3') as db:
                    db.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, done INTEGER NOT NULL, title TEXT, detail TEXT)")
                    db.execute("INSERT INTO tasks VALUES ('filter', 1, ?, ?)", (title, detail))
                self.config['DATA_DIR'] = directory
                self.start_app()
                self.login()
                self.assertIn('hvac-main', self.systems())
                self.assertEqual(self.tasks(), {'filter': {
                    'id': 'filter', 'title': title, 'detail': detail, 'done': True, 'system_id': '',
                }})

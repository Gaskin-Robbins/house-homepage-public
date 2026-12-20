import csv
import io
import json
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from werkzeug.datastructures import FileStorage
from werkzeug.test import encode_multipart

from app import create_app
from inventory import MAX_FILE_BYTES


BASE = '/api/inventory'
SAMPLE = f'{BASE}/example-air-purifier'


def document(file_format):
    Image.init()
    with io.BytesIO() as output:
        Image.new('RGB', (12, 12), 'white').save(output, file_format)
        return output.getvalue()


class InventoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data_dir = Path(directory.name)
        samples = Path(__file__).resolve().parents[1] / 'config'
        self.config = {
            'TESTING': True, 'DATA_DIR': self.data_dir, 'DEMO_MODE': True, 'OWNER_PASSWORD': '',
            'HOUSE_CONFIG': samples / 'house.example.json', 'DEVICE_CONFIG': samples / 'devices.example.json',
        }
        self.start()

    def start(self):
        self.client = create_app(self.config).test_client()
        self.csrf = self.client.get('/api/session').json['csrf']

    def mutate(self, method, path, body=None):
        return self.client.open(path, method=method, json={} if body is None else body,
                                headers={'X-CSRF-Token': self.csrf})

    def login(self):
        result = self.mutate('POST', '/api/login', {'password': 'welcome-home'})
        self.assertEqual(result.status_code, 200)
        self.csrf = result.json['csrf']

    def add_item(self, **fields):
        result = self.mutate('POST', BASE, {'name': 'Example item', **fields})
        self.assertEqual(result.status_code, 201, result.json)
        return result.json['item']

    def upload(self, content, filename='example-receipt.png', mime='image/png', kind='receipt', item_path=SAMPLE, csrf=None):
        boundary, body = encode_multipart({
            'kind': kind, 'file': FileStorage(io.BytesIO(content), filename, content_type=mime),
        })
        return self.client.post(f'{item_path}/attachments',
                                data=body, content_type=f'multipart/form-data; boundary={boundary}',
                                headers={'X-CSRF-Token': self.csrf if csrf is None else csrf})

    def test_guest_cannot_access_any_endpoint_and_owner_needs_csrf(self):
        self.login()
        attachment = self.upload(document('PNG')).json['attachment']
        file_path = f'{SAMPLE}/attachments/{attachment["id"]}'
        for method, path in (('POST', BASE), ('PATCH', SAMPLE), ('DELETE', SAMPLE),
                             ('POST', f'{SAMPLE}/attachments'), ('DELETE', file_path)):
            self.assertEqual(self.client.open(path, method=method, json={}).status_code, 403)
        self.assertEqual(self.mutate('POST', f'{SAMPLE}/attachments').status_code, 415)
        self.assertEqual(self.mutate('POST', '/api/logout').status_code, 200)
        for method, path in (
            ('GET', BASE), ('OPTIONS', BASE), ('GET', SAMPLE), ('GET', f'{BASE}/export/csv'), ('GET', f'{BASE}/export/json'),
            ('HEAD', file_path), ('GET', file_path), ('GET', f'{file_path}?download=1'),
            ('POST', BASE), ('PATCH', SAMPLE), ('DELETE', SAMPLE),
            ('POST', f'{SAMPLE}/attachments'), ('DELETE', file_path),
        ):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.client.open(path, method=method).status_code, 401)
        self.assertEqual(self.upload(document('PNG'), csrf='invalid').status_code, 401)

    def test_full_item_crud_and_no_reseeding_after_delete_all(self):
        self.login()
        initial = self.client.get(BASE).json
        self.assertEqual(initial['item_count'], 2)
        self.assertEqual(initial['total_value'], '219.99')
        self.assertTrue(all(item['vendor'] == 'example.com' for item in initial['items']))
        item = self.add_item(name=' Example fan ', category='Appliances', location='Hall', tags=[' Air ', 'Air'],
                             quantity=3, manufacturer='Example Works', model='EX-FAN-01', serial='EX-FA-0001',
                             purchase_date='2024-02-29', purchase_price=12.5, vendor='example.com',
                             warranty_expiration='2028-02-29', warranty_notes='Example parts', notes='Example note')
        path = f'{BASE}/{item["id"]}'
        self.assertEqual(item, {
            'id': item['id'], 'name': 'Example fan', 'category': 'Appliances', 'location': 'Hall', 'tags': ['Air'],
            'quantity': 3, 'manufacturer': 'Example Works', 'model': 'EX-FAN-01', 'serial': 'EX-FA-0001',
            'purchase_date': '2024-02-29', 'purchase_price': '12.50', 'vendor': 'example.com',
            'warranty_expiration': '2028-02-29', 'warranty_notes': 'Example parts', 'notes': 'Example note',
        })
        changes = {'quantity': 2, 'purchase_price': None, 'warranty_expiration': None}
        self.assertEqual(self.mutate('PATCH', path, changes).json['item'], {**item, **changes})
        self.assertEqual(self.mutate('DELETE', SAMPLE).status_code, 200)
        self.start()
        self.login()
        self.assertEqual(self.client.get(path).json, {'item': {**item, **changes}, 'attachments': []})
        self.assertEqual(self.client.get(SAMPLE).status_code, 404)
        self.assertEqual(self.mutate('PATCH', SAMPLE, {'name': 'Example'}).status_code, 404)
        for row in self.client.get(BASE).json['items']:
            self.assertEqual(self.mutate('DELETE', f'{BASE}/{row["id"]}').status_code, 200)
        self.assertEqual(self.mutate('DELETE', path).status_code, 404)
        self.start()
        self.login()
        self.assertEqual(self.client.get(BASE).json['items'], [])

    def test_bad_item_fields_are_rejected(self):
        self.login()
        for body in ({}, [], {'name': ' '}, {'location': 'Hall'}, {'name': 'x' * 121},
                     {'name': 4}, {'name': 'Example', 'id': 'unsupported'}):
            with self.subTest(body=body):
                self.assertEqual(self.mutate('POST', BASE, body).status_code, 400)
        for change in (
            {'purchase_date': '2025-02-29'}, {'purchase_date': 20250101}, {'warranty_expiration': '20250101'},
            {'tags': 'example'}, {'tags': [' ']}, {'tags': ['x' * 41]}, {'tags': ['x'] * 21},
            {'quantity': True}, {'quantity': 0}, {'quantity': 1.5}, {'quantity': 1000000},
            {'purchase_price': '-1'}, {'purchase_price': '0.001'}, {'purchase_price': True},
            {'purchase_price': '10000000'}, {'notes': 'x' * 2001}, {'vendor': 'a\x00b'},
        ):
            with self.subTest(change=change):
                self.assertEqual(self.mutate('PATCH', SAMPLE, change).status_code, 400)
        long_notes = {'notes': '例' * 2000, 'warranty_notes': '例' * 2000}
        response = self.mutate('PATCH', SAMPLE, long_notes)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['item']['notes'], long_notes['notes'])

    def test_search_filters_warranty_window_and_totals(self):
        self.login()
        today = date.fromisoformat(self.client.get(BASE).json['warranty_window']['start'])
        self.add_item(name='Example heater', location='Study', category='Appliances',
                      tags=['Été'], quantity=2, purchase_price='2.01', warranty_expiration=today.isoformat())
        self.add_item(name='Example radiator', location='Study', category='Appliances',
                      serial='EX-RADIATOR', warranty_expiration=(today + timedelta(days=30)).isoformat())
        self.add_item(name='Example past date', location='Study', category='Appliances',
                      warranty_expiration=(today - timedelta(days=1)).isoformat())
        self.add_item(name='Example future date', location='Study', category='Appliances',
                      warranty_expiration=(today + timedelta(days=31)).isoformat())
        result = self.client.get(BASE, query_string={'q': ' ÉTÉ ', 'location': 'study', 'category': 'appliances'}).json
        self.assertEqual([item['name'] for item in result['items']], ['Example heater'])
        self.assertEqual((result['item_count'], result['total_value']), (1, '4.02'))
        self.assertIn('Living room', result['locations'])
        self.assertIn('Lighting', result['categories'])
        result = self.client.get(BASE, query_string={'location': 'Study', 'expiring': '1'}).json
        self.assertEqual([item['name'] for item in result['items']], ['Example heater', 'Example radiator'])
        result = self.client.get(BASE, query_string={'q': 'radiator'}).json
        self.assertEqual(result['item_count'], 1)

    def test_warranty_filter_and_exports_use_house_timezone(self):
        self.login()
        self.add_item(name='Example local boundary', location='Study', warranty_expiration='2026-06-01')
        self.add_item(name='Example outside range', location='Study', warranty_expiration='2026-07-02')
        instant = datetime(2026, 6, 2, 1, tzinfo=timezone.utc)
        with patch('app.datetime', wraps=datetime) as clock:
            clock.now.side_effect = instant.astimezone
            query = '?location=Study&expiring=1'
            result = self.client.get(f'{BASE}{query}').json
            self.assertEqual(result['warranty_window'], {'start': '2026-06-01', 'end': '2026-07-01'})
            self.assertEqual(result['warranty_window']['start'], self.client.get('/api/maintenance').json['today'])
            self.assertEqual([item['name'] for item in result['items']], ['Example local boundary'])
            exported = self.client.get(f'{BASE}/export/json{query}').json['items']
            self.assertEqual([item['name'] for item in exported], ['Example local boundary'])
            response = self.client.get(f'{BASE}/export/csv{query}')
            rows = csv.DictReader(io.StringIO(response.get_data(as_text=True)))
            self.assertEqual([item['name'] for item in rows], ['Example local boundary'])

    def test_attachments_are_persistent_scoped_private_and_deleted_with_item(self):
        self.login()
        samples = [
            ('PNG', '../../example-receipt.png', 'image/png', 'receipt'),
            ('PDF', 'example-manual.pdf', 'application/pdf', 'manual'),
            ('JPEG', r'..\..\example-warranty.jpg', 'image/jpeg', 'warranty'),
            ('WEBP', 'example-image.webp', 'image/webp', 'manual'),
        ]
        uploaded = []
        for file_format, filename, mime, kind in samples:
            contents = document(file_format)
            result = self.upload(contents, filename, mime, kind)
            self.assertEqual(result.status_code, 201, result.json)
            meta = result.json['attachment']
            self.assertEqual(set(meta), {'id', 'filename', 'kind', 'mime_type', 'size'})
            self.assertNotIn('/', meta['filename'])
            self.assertNotIn('\\', meta['filename'])
            self.assertEqual((meta['size'], meta['mime_type'], meta['kind']), (len(contents), mime, kind))
            uploaded.append((meta, contents))

        self.assertTrue(all(path.name in {'house.sqlite3', 'session.key'} for path in self.data_dir.iterdir()))
        self.start()
        self.login()
        self.assertEqual(self.client.get(SAMPLE).json['attachments'], [meta for meta, _ in uploaded])
        for meta, content in uploaded:
            path = f'{SAMPLE}/attachments/{meta["id"]}'
            result = self.client.get(path)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.data, content)
            self.assertEqual(result.mimetype, meta['mime_type'])
            self.assertEqual(result.headers['Cache-Control'], 'no-store')
            self.assertEqual(result.headers['X-Content-Type-Options'], 'nosniff')
            self.assertTrue(result.headers['Content-Disposition'].startswith('inline;'))
            result = self.client.get(f'{path}?download=1')
            self.assertTrue(result.headers['Content-Disposition'].startswith('attachment;'))
            self.assertEqual(self.client.get(path, headers={'Range': 'bytes=0-1'}).data, content[:2])
            wrong_path = path.replace('example-air-purifier', 'example-floor-lamp')
            self.assertEqual(self.client.get(wrong_path).status_code, 404)
            self.assertEqual(self.mutate('DELETE', wrong_path).status_code, 404)

        deleted_path = f'{SAMPLE}/attachments/{uploaded[0][0]["id"]}'
        self.assertEqual(self.mutate('DELETE', deleted_path).status_code, 200)
        self.assertEqual(self.client.get(deleted_path).status_code, 404)
        self.assertEqual(len(self.client.get(SAMPLE).json['attachments']), 3)
        self.assertEqual(self.mutate('DELETE', SAMPLE).status_code, 200)
        self.start()
        with sqlite3.connect(self.data_dir / 'house.sqlite3') as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM inventory_attachments').fetchone(), (0,))

    def test_unicode_attachment_stem_retains_extension_and_uses_safe_fallback(self):
        self.login()
        contents = document('PDF')
        result = self.upload(contents, '領収書.pdf', 'application/pdf')
        self.assertEqual(result.status_code, 201, result.json)
        attachment = result.json['attachment']
        self.assertEqual(attachment['filename'], 'document.pdf')
        response = self.client.get(f'{SAMPLE}/attachments/{attachment["id"]}?download=1')
        self.assertEqual(response.data, contents)
        self.assertIn('filename=document.pdf', response.headers['Content-Disposition'])

    def test_high_resolution_photo_is_accepted_but_decompression_bombs_are_not(self):
        self.login()
        with Image.new('L', (8000, 6000)) as image, io.BytesIO() as output:
            image.save(output, 'PNG')
            contents = output.getvalue()
        self.assertLess(len(contents), MAX_FILE_BYTES)
        result = self.upload(contents, 'example-large-photo.png')
        self.assertEqual(result.status_code, 201, result.json)
        with patch.object(Image, 'MAX_IMAGE_PIXELS', 20_000_000):
            self.assertEqual(self.upload(contents, 'example-large-photo.png').status_code, 415)
        self.assertEqual(len(self.client.get(SAMPLE).json['attachments']), 1)

    def test_invalid_attachments_do_not_write(self):
        self.login()
        png = document('PNG')
        for content, filename, mime in (
            (png, 'example.png', 'application/octet-stream'),
            (png, 'example.pdf', 'application/pdf'),
            (png, 'example.png.html', 'image/png'),
            (png, 'example.svg', 'image/svg+xml'),
            (png[:20], 'example.png', 'image/png'),
            (b'not a document', 'example.pdf', 'application/pdf'),
            (b'', 'example.png', 'image/png'),
        ):
            with self.subTest(filename=filename, mime=mime):
                self.assertEqual(self.upload(content, filename, mime).status_code, 415)
        self.assertEqual(self.upload(png, kind='unknown').status_code, 400)
        self.assertEqual(self.upload(png, item_path=f'{BASE}/missing').status_code, 404)
        self.assertEqual(self.upload(bytes(MAX_FILE_BYTES + 1)).status_code, 413)
        self.assertEqual(self.upload(bytes(MAX_FILE_BYTES + 128 * 1024)).status_code, 413)
        self.assertEqual(self.client.get(SAMPLE).json['attachments'], [])
        self.assertEqual(self.client.post('/api/login', json={'password': 'x' * 9000},
                                         headers={'X-CSRF-Token': self.csrf}).status_code, 413)

    def test_csv_and_json_export_filter_and_do_not_leak_attachment_bytes(self):
        self.login()
        self.add_item(name='=Example', category='Reports', tags=['Example'], notes='Example, note\nExample line')
        self.add_item(name='Other example', category='Other')
        self.upload(document('PDF'), 'example-manual.pdf', 'application/pdf', 'manual')
        result = self.client.get(f'{BASE}/export/json')
        self.assertIn('attachment;', result.headers['Content-Disposition'])
        self.assertEqual(result.headers['Cache-Control'], 'no-store')
        sample = next(item for item in result.json['items'] if item['id'] == 'example-air-purifier')
        self.assertEqual(sample['attachments'][0]['filename'], 'example-manual.pdf')
        self.assertNotIn('content', sample['attachments'][0])
        filtered = self.client.get(f'{BASE}/export/json?category=reports').json['items']
        self.assertEqual([item['name'] for item in filtered], ['=Example'])
        result = self.client.get(f'{BASE}/export/csv?category=reports')
        self.assertTrue(result.headers['Content-Disposition'].endswith('home-inventory.csv'))
        self.assertEqual(result.mimetype, 'text/csv')
        rows = list(csv.DictReader(io.StringIO(result.get_data(as_text=True))))
        self.assertEqual([row['name'] for row in rows], ["'=Example"])
        self.assertEqual(json.loads(rows[0]['tags']), ['Example'])
        self.assertEqual(rows[0]['notes'], 'Example, note\nExample line')
        self.assertEqual(self.client.get(f'{BASE}/export/invalid').status_code, 404)

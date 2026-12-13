# SPDX-License-Identifier: MIT
import builtins
import codecs
import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tests.helpers import module

factory = module('ba_factory', 'packs/tools/test-data-factory/factory.py')


class FactoryTests(unittest.TestCase):
    def test_stdlib_vi_vn_determinism(self):
        data = factory.generate(20, seed=12)
        self.assertEqual(data, factory.generate(20, seed=12))
        self.assertNotEqual(data, factory.generate(20, seed=13))
        self.assertTrue(factory.validate_rows(data))
        self.assertTrue(any(not c.isascii() for row in data['customers'] for c in row['name']))
        self.assertTrue(all(len(row['phone']) == 10 for row in data['customers']))

    def test_optional_faker_fallback(self):
        original = builtins.__import__
        def offline(name, *args, **kwargs):
            if name == 'faker':
                raise ImportError('synthetic offline')
            return original(name, *args, **kwargs)
        with patch('builtins.__import__', side_effect=offline):
            self.assertEqual(factory.generate(5, use_faker=True), factory.generate(5))

    def test_fk_enforced(self):
        connection = factory.connect()
        self.addCleanup(connection.close)
        self.assertEqual(connection.execute('PRAGMA foreign_keys').fetchone()[0], 1)
        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO orders VALUES (1, 999, 0, '2026-01-01T00:00:00Z')")
        data = factory.generate(2)
        data['orders'][0]['customer_id'] = 999
        with self.assertRaisesRegex(ValueError, 'FK'):
            factory.validate_rows(data)

    def test_duplicate_rejection(self):
        data = factory.generate(2)
        data['customers'].append(dict(data['customers'][0]))
        with self.assertRaises(ValueError):
            factory.validate_rows(data)

    def test_exports_bom_json_and_sql(self):
        data = factory.generate(5)
        with tempfile.TemporaryDirectory() as tmp:
            output = factory.export(data, tmp)
            csv_path = output / 'customers.csv'
            self.assertTrue(csv_path.read_bytes().startswith(codecs.BOM_UTF8))
            with csv_path.open(encoding='utf-8-sig', newline='') as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 5)
            self.assertEqual(json.loads((output / 'data.json').read_text(encoding='utf-8')), data)
            sql = (output / 'data.sql').read_text()
            self.assertIn('INSERT INTO', sql)
            connection = factory.connect()
            self.addCleanup(connection.close)
            connection.executescript(sql)
            self.assertEqual(connection.execute('SELECT count(*) FROM orders').fetchone()[0], 5)

    def test_custom_schema_and_constraints(self):
        ddl = 'CREATE TABLE p (id INTEGER PRIMARY KEY); CREATE TABLE c (id INTEGER PRIMARY KEY, p_id INTEGER NOT NULL REFERENCES p(id), value INTEGER CHECK(value >= 0));'
        rows = {'p': [{'id': 1}], 'c': [{'id': 1, 'p_id': 1, 'value': 0}]}
        self.assertTrue(factory.validate_rows(rows, ddl))
        rows['c'][0]['value'] = -1
        with self.assertRaises(ValueError):
            factory.validate_rows(rows, ddl)

    def test_edges(self):
        edges = factory.edge_case_fixtures()
        self.assertIsNone(edges['null'])
        self.assertEqual(edges['empty'], '')
        self.assertGreater(len(edges['long_unicode']), 10000)
        self.assertIn(0, edges['boundary_values'])
        self.assertEqual(edges['duplicate_keys'][0], edges['duplicate_keys'][1])

    def test_invalid_count_locale_and_identifier(self):
        for count in [-1, True, '1']:
            with self.assertRaises(ValueError):
                factory.generate(count)
        with self.assertRaises(ValueError):
            factory.generate(locale='unknown')
        with self.assertRaises(ValueError):
            factory.validate_rows({'../bad': [{'id': 1}]})

    def test_custom_ddl_cannot_disable_foreign_keys(self):
        connection = factory.connect('PRAGMA foreign_keys = OFF;' + factory.SAMPLE_DDL)
        self.addCleanup(connection.close)
        self.assertEqual(connection.execute('PRAGMA foreign_keys').fetchone()[0], 1)
        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO orders VALUES (1, 999, 0, '2026-01-01T00:00:00Z')")

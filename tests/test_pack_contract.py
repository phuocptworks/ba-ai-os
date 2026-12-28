# SPDX-License-Identifier: MIT
import copy
import json
import unittest
from core.pack_schema import load_pack, validate
from tests.helpers import ROOT


class PackTests(unittest.TestCase):
    def setUp(self):
        base = ROOT / 'packs/tools/local-memory'
        self.pack = json.loads((base / 'pack.json').read_text())
        self.adapter = json.loads((base / 'adapters/claude-code.json').read_text())

    def test_default_packs(self):
        for name in ['local-memory', 'test-data-factory', 'csv-json-tracker', 'office-docs', 'spec-validators', 'control-panel']:
            result = load_pack(ROOT / 'packs/tools' / name)
            self.assertEqual(result['pack']['license'], 'MIT')

    def test_runtime_keys_rejected(self):
        for key in ['mcp_servers', 'hooks', 'rule_snippets']:
            pack = copy.deepcopy(self.pack)
            pack[key] = {}
            with self.assertRaises(ValueError):
                validate(pack, self.adapter)

    def test_fail_closed(self):
        self.adapter['mcp_servers'] = {'opaque': {'command': 'synthetic'}}
        result = validate(self.pack, self.adapter)
        self.assertTrue(result['downgraded_to_readonly'])
        self.assertEqual(result['adapter']['write_tools'], [])
        self.assertEqual(result['adapter']['mcp_servers'], {})
        self.assertTrue(result['warnings'])
        self.assertTrue(self.adapter['write_tools'])

    def test_hook_capable_runtime_keeps_writes(self):
        self.adapter['supports_hooks'] = True
        result = validate(self.pack, self.adapter)
        self.assertFalse(result['downgraded_to_readonly'])
        self.assertTrue(result['adapter']['write_tools'])

    def test_types_and_unknown_keys(self):
        for key, value in [('requires_write_guard', 'true'), ('skills', 'bad'), ('extra', 1), ('license', 'unknown')]:
            pack = dict(self.pack, **{key: value})
            with self.assertRaises(ValueError):
                validate(pack, self.adapter)
        with self.assertRaises(ValueError):
            validate(self.pack, dict(self.adapter, supports_hooks='false'))

    def test_missing_key(self):
        del self.pack['dependencies']
        with self.assertRaises(ValueError):
            validate(self.pack, self.adapter)

    def test_w1_original_stdlib_packs_contract(self):
        for name in ['office-docs', 'spec-validators']:
            result = load_pack(ROOT / 'packs/tools' / name)
            pack, adapter = result['pack'], result['adapter']
            self.assertEqual(pack['version'], '1.1.0')
            self.assertEqual(pack['dependencies'], [])
            self.assertEqual(pack['skills'], [])
            self.assertTrue(pack['default_enabled'])
            self.assertFalse(pack['requires_write_guard'])
            self.assertTrue(adapter['supports_hooks'])
            self.assertTrue(adapter['write_tools'])
            self.assertFalse(result['downgraded_to_readonly'])

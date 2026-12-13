# SPDX-License-Identifier: MIT
import tempfile
import unittest
from pathlib import Path
from tests.helpers import module

memory = module('ba_memory', 'packs/tools/local-memory/local_memory.py')


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.memory = memory.LocalMemory(self.root)

    def test_initialize_and_roundtrip(self):
        self.memory.initialize()
        self.assertTrue((self.root / '.ba-os/decisions').is_dir())
        for name in ['STATUS.md', 'facts.md']:
            self.memory.write(name, 'Tiếng Việt có dấu')
            self.assertEqual(self.memory.read(name), 'Tiếng Việt có dấu')
        self.memory.initialize()
        self.assertEqual(self.memory.read('STATUS.md'), 'Tiếng Việt có dấu')
        self.memory.write_decision(1, '# ADR: quyết định')
        self.assertIn('quyết định', self.memory.read('decisions/ADR-001.md'))

    def test_traversal_refused_for_read_and_write(self):
        for name in ['../outside', 'decisions/../../outside', str(self.root / 'outside'), '..' + chr(92) + 'outside']:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.memory.write(name, 'bad')
                with self.assertRaises(ValueError):
                    self.memory.read(name)
        self.assertFalse((self.root / 'outside').exists())

    def test_symlink_escape(self):
        self.memory.initialize()
        outside = self.root / 'outside'
        outside.mkdir()
        try:
            (self.root / '.ba-os/escape').symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('Nền tảng không cho tạo symlink')
        with self.assertRaises(ValueError):
            self.memory.write('escape/file', 'bad')
        with self.assertRaises(ValueError):
            self.memory.read('escape/file')

    def test_root_symlink_rejected(self):
        target = self.root / 'outside'
        target.mkdir()
        try:
            (self.root / '.ba-os').symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('Nền tảng không cho tạo symlink')
        with self.assertRaises(ValueError):
            memory.LocalMemory(self.root)

    def test_invalid_adr_number(self):
        for number in [0, -1, '1', True]:
            with self.assertRaises(ValueError):
                self.memory.write_decision(number, 'bad')

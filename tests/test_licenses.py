# SPDX-License-Identifier: MIT
import tempfile
import unittest
from pathlib import Path

from scripts.allowlist_tool import generate, inventory, verify
from tests.helpers import ROOT


class LicenseTests(unittest.TestCase):
    def test_root_mit(self):
        value = (ROOT / 'LICENSE').read_text(encoding='utf-8')
        for clause in ['MIT License', 'Copyright (c) 2026 phuocptworks', 'Permission is hereby granted', 'THE SOFTWARE IS PROVIDED "AS IS"']:
            self.assertIn(clause, value)

    def test_notices(self):
        value = (ROOT / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8')
        for clause in ['0 third-party skills', 'Component | Upstream URL | Pinned Commit SHA | License | Notice / Modifications']:
            self.assertIn(clause, value)

    def test_no_incompatible_license(self):
        prohibited = ('CC' + ' BY' + '-SA').casefold()
        for name in inventory(ROOT):
            self.assertNotIn(prohibited, (ROOT / name).read_bytes().decode('utf-8', errors='replace').casefold(), name)

    def test_deny_by_default_inventory_and_hash(self):
        self.assertGreater(verify(), 25)

    def test_manifest_tamper_and_unlisted_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'a.txt').write_text('original')
            generate(root)
            self.assertEqual(verify(root), 2)
            (root / 'a.txt').write_text('changed')
            with self.assertRaises(ValueError):
                verify(root)
            generate(root)
            (root / 'extra.txt').write_text('unlisted')
            with self.assertRaises(ValueError):
                verify(root)

    def test_manifest_self_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root)
            path = root / 'allowlist.toml'
            path.write_text(path.read_text() + '# changed\n')
            with self.assertRaises(ValueError):
                verify(root)

    def test_w2_optional_converter_notice_and_original_python(self):
        text = (ROOT / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8')
        for token in ['microsoft/markitdown', 'https://github.com/microsoft/markitdown',
                      'MIT', 'optional runtime', 'không vendored']:
            self.assertIn(token, text)
        for name in ['packs/tools/office-docs/to_markdown.py',
                     'packs/tools/office-docs/pre_read_guard.py', 'tests/test_to_markdown.py']:
            self.assertTrue((ROOT / name).read_text().startswith('# SPDX-License-Identifier: MIT'))

    def test_optional_office_toolkit_is_listed_and_not_bundled(self):
        for name in ['THIRD_PARTY_NOTICES.md', 'README.md', 'README.vi.md', 'packs/tools/office-docs/README.md']:
            self.assertIn('https://github.com/phuocptworks/agent-office-toolkit', (ROOT / name).read_text(encoding='utf-8'), name)
        self.assertEqual(list(ROOT.glob('packs/**/office.py')), [])

    def test_w2_humanized_main_guides(self):
        for name in ['README.md', 'README.vi.md', 'docs/maintenance/README.md', 'docs/maintenance/README.en.md']:
            text = (ROOT / name).read_text(encoding='utf-8')
            for phrase in ['—', 'Thay vì', 'Instead of', 'purpose-built', 'enforces disciplined']:
                self.assertNotIn(phrase, text, name)

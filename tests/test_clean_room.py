# SPDX-License-Identifier: MIT
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts.clean_room_scan import DEFAULT_EMAIL, scan
from tests.helpers import ROOT, isolated_env


class CleanRoomTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = isolated_env(self.root)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), *args], env=self.env,
                              check=True, capture_output=True)

    def initialize_git(self):
        self.git('init', '-b', 'main')
        self.git('config', '--local', 'user.name', 'Synthetic Author')
        self.git('config', '--local', 'user.email', DEFAULT_EMAIL)
        self.git('config', '--local', 'commit.gpgsign', 'false')

    def test_working_tree_literal(self):
        (self.root / 'a.txt').write_text('synthetic-denied-value')
        self.assertTrue(scan(self.root, denylist={'literals': ['synthetic-denied-value']}))

    def test_deleted_history_blob(self):
        self.initialize_git()
        leak = self.root / 'removed.txt'
        leak.write_text('synthetic-historical-leak')
        self.git('add', '.')
        self.git('commit', '-m', 'fixture')
        self.git('rm', 'removed.txt')
        self.git('commit', '-m', 'remove fixture')
        self.assertFalse(scan(self.root, denylist={'literals': ['synthetic-historical-leak']}))
        with patch.dict(os.environ, self.env, clear=True):
            findings = scan(self.root, True, denylist={'literals': ['synthetic-historical-leak']})
        self.assertTrue(any('removed.txt' in f for f in findings))

    def test_banned_author_and_committer(self):
        self.initialize_git()
        (self.root / 'safe.txt').write_text('safe')
        self.git('add', '.')
        self.git('config', 'user.email', 'synthetic@example.test')
        self.git('commit', '-m', 'fixture')
        with patch.dict(os.environ, self.env, clear=True):
            self.assertTrue(scan(self.root, True))
            self.assertFalse(scan(self.root, True, ['synthetic@example.test']))

    def test_author_only_banned(self):
        self.initialize_git()
        (self.root / 'safe.txt').write_text('safe')
        self.git('add', '.')
        self.git('commit', '--author=Synthetic <synthetic@example.test>', '-m', 'fixture')
        with patch.dict(os.environ, self.env, clear=True):
            self.assertTrue(scan(self.root, True))

    def test_common_tokens_and_private_key(self):
        tokens = [prefix + suffix + 'a' * 24 for prefix, suffix in
                  [('ghp', '_'), ('github_pat', '_'), ('sk-ant', '-'), ('sk-proj', '-'), ('xoxb', '-')]]
        tokens.append('-' * 5 + 'BEGIN ' + 'RSA PRIVATE KEY' + '-' * 5)
        for value in tokens:
            with self.subTest(prefix=value[:5]):
                (self.root / 'fixture.txt').write_text(value)
                self.assertTrue(scan(self.root))

    def test_personal_home_paths(self):
        values = ['/' + 'home' + '/synthetic-user/file',
                  'C:' + '\\' + 'Users' + '\\' + 'synthetic-user' + '\\' + 'file',
                  'D:' + '\\' + 'Edge' + 'Synthetic/file']
        for value in values:
            (self.root / 'fixture.txt').write_text(value)
            self.assertTrue(scan(self.root))

    def test_word_boundaries_case_sensitive(self):
        deny = {'word_boundary_case_sensitive': ['ERA', 'TOT']}
        file = self.root / 'fixture.txt'
        file.write_text('GENERAL TOTAL era tot _ERA ERA1 1TOT TOT_suffix')
        self.assertFalse(scan(self.root, denylist=deny))
        for value in ['ERA', 'TOT', '(ERA)', 'TOT.']:
            file.write_text(value)
            self.assertTrue(scan(self.root, denylist=deny))

    def test_external_denylist_cli(self):
        deny = self.root / 'deny.json'
        deny.write_text(json.dumps({'regexes': ['synthetic-[0-9]+']}))
        # Đặt denylist ngoài cây fixture được quét.
        tree = self.root / 'tree'
        tree.mkdir()
        (tree / 'fixture').write_text('synthetic-123')
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/clean_room_scan.py'), '--root', str(tree), '--denylist', str(deny)], env=self.env, capture_output=True)
        self.assertEqual(result.returncode, 1)

    def test_invalid_denylist_fails_closed(self):
        with self.assertRaises(ValueError):
            scan(self.root, denylist={'unknown': []})

    def test_complete_source_git_gates_in_temporary_repository(self):
        from scripts.allowlist_tool import inventory
        for name in inventory(ROOT):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        self.initialize_git()
        self.git('add', '.')
        def run(*args):
            return subprocess.run([sys.executable, *args], cwd=self.root, env=self.env,
                                  capture_output=True, text=True)
        for args in [('scripts/allowlist_tool.py', '--generate'),
                     ('scripts/install_git_hooks.py',)]:
            result = run(*args)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.git('add', '.')
        self.git('commit', '-m', 'synthetic source fixture')
        self.assertEqual(self.git('config', '--local', 'core.hooksPath').stdout.strip(), b'.githooks')
        for args in [('scripts/allowlist_tool.py', '--verify'),
                     ('scripts/clean_room_scan.py', '--commits'),
                     ('-m', 'unittest', 'tests/test_licenses.py')]:
            result = run(*args)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        shell = shutil.which('sh')
        if shell:
            hook = subprocess.run([shell, '.githooks/pre-push'], cwd=self.root, env=self.env,
                                  capture_output=True, text=True)
            self.assertEqual(hook.returncode, 0, hook.stdout + hook.stderr)
            (self.root / 'leak.txt').write_text('gh' + 'p_' + 'a' * 24)
            hook = subprocess.run([shell, '.githooks/pre-push'], cwd=self.root, env=self.env,
                                  capture_output=True, text=True)
            self.assertNotEqual(hook.returncode, 0)
            (self.root / 'leak.txt').unlink()
            self.check_push_from_linked_worktree()

    def check_push_from_linked_worktree(self):
        # Từ worktree phụ, git đặt GIT_DIR cho hook; kiểm tra không được đọc nhầm kho vì biến đó.
        with tempfile.TemporaryDirectory() as tmp:
            remote, linked = Path(tmp) / 'remote.git', Path(tmp) / 'linked'
            self.git('init', '--bare', str(remote))
            self.git('worktree', 'add', '-b', 'feature', str(linked))
            def push():
                return subprocess.run(['git', '-C', str(linked), 'push', str(remote), 'HEAD:main'],
                                      env=self.env, capture_output=True, text=True)
            result = push()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            (linked / 'leak.txt').write_text('gh' + 'p_' + 'a' * 24)
            self.assertNotEqual(push().returncode, 0)

    def test_w1_scan_compressed_office_and_zip_text_members_utf8_utf16_utf32(self):
        deny = {'literals': ['synthetic-archive-deny']}
        for suffix in ('.zip', '.docx', '.xlsx', '.pptx'):
            for encoding in ('utf-8', 'utf-16', 'utf-32'):
                with self.subTest(suffix=suffix, encoding=encoding):
                    path = self.root / ('fixture' + suffix)
                    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                        archive.writestr('parts/body.xml', '<p>synthetic-archive-deny</p>'.encode(encoding))
                        archive.writestr('safe.txt', 'Đây là mẫu')
                    findings = scan(self.root, denylist=deny)
                    self.assertTrue(any(path.name + '!parts/body.xml' in f for f in findings), findings)
                    path.unlink()
        with zipfile.ZipFile(self.root / 'safe.zip', 'w') as archive:
            archive.writestr('safe.xml', '<p>Đây là dữ liệu mẫu</p>')
        self.assertFalse(scan(self.root, denylist=deny))

    def test_w1_scan_zip_bomb_path_collision_and_symlink_fail_closed(self):
        path = self.root / 'fixture.zip'
        for names in [('../escape.xml',), ('a.xml', 'A.xml')]:
            with zipfile.ZipFile(path, 'w') as archive:
                for name in names:
                    archive.writestr(name, '<p/>')
            self.assertTrue(any('Archive không quét an toàn' in f for f in scan(self.root)))
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('bomb.xml', 'x' * (1024 * 1024 + 1))
        self.assertTrue(scan(self.root))
        info = zipfile.ZipInfo('link.xml')
        info.external_attr = 0o120777 << 16
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr(info, 'target')
        self.assertTrue(scan(self.root))

    def test_w1_scan_zip_actual_byte_and_entry_caps_and_invalid_archive(self):
        path = self.root / 'fixture.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            for i in range(4):
                archive.writestr(str(i) + '.txt', '1234567890')
        with patch('scripts.clean_room_scan.MAX_ENTRIES', 3):
            self.assertTrue(scan(self.root))
        with patch('scripts.clean_room_scan.MAX_BYTES', 35):
            self.assertTrue(scan(self.root))
        path.write_bytes(b'not a zip')
        self.assertTrue(scan(self.root))

    def test_w1_scan_xml_entities_split_runs_dtd_and_depth(self):
        path = self.root / 'fixture.docx'
        deny = {'literals': ['synthetic-archive-deny']}
        for text in ['<p>synthetic-archive-den&#121;</p>', '<p><r>synthetic-</r><r>archive-deny</r></p>']:
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('document.xml', text)
            self.assertTrue(any('Nội dung bị cấm' in f for f in scan(self.root, denylist=deny)))
        for text in ['<!DOCTYPE a [<!ENTITY e "safe">]><a>&e;</a>', '<a>' * 65 + '</a>' * 65]:
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('document.xml', text)
            self.assertTrue(any('Archive không quét an toàn' in f for f in scan(self.root)))

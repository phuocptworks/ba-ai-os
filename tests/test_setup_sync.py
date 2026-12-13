# SPDX-License-Identifier: MIT
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import check_env
from core import engine
from tests.helpers import ROOT, isolated_env


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'home'
        self.repo = self.root / 'repo'
        self.home.mkdir()
        self.repo.mkdir()
        for name in ['core', 'packs']:
            shutil.copytree(ROOT / name, self.repo / name, ignore=shutil.ignore_patterns('__pycache__'))
        self.settings = self.home / '.claude/settings.json'
        self.settings.parent.mkdir(parents=True)
        self.original = b'{\n "permissions": {"allow": ["Read"]}, "hooks": {"custom": []}, "mcpServers": {"mine": {}}, "theme": "dark"\n}\n'
        self.settings.write_bytes(self.original)
        self.skill = self.home / '.claude/skills/my-custom-skill/SKILL.md'
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text('Kỹ năng riêng của người dùng.', encoding='utf-8')
        self.env_patch = patch.dict(os.environ, isolated_env(self.home))
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.cli_patch = patch('check_env.claude_version', return_value='synthetic-test-cli')
        self.cli_patch.start()
        self.addCleanup(self.cli_patch.stop)
        self.engine_cli_patch = patch('core.engine.claude_version', return_value='synthetic-test-cli')
        self.engine_cli_patch.start()
        self.addCleanup(self.engine_cli_patch.stop)

    def command(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = engine.main([*args, '--repo', str(self.repo), '--home', str(self.home)])
        return code, out.getvalue()

    def initialize(self):
        self.assertEqual(self.command('init', '--defaults')[0], 0)

    def install(self):
        self.initialize()
        self.assertEqual(self.command('sync')[0], 0)

    def state(self):
        return json.loads((self.home / '.ai-os/managed-state.json').read_text())

    def test_full_flow_preserve_settings_skill_and_rollback(self):
        self.initialize()
        self.assertTrue((self.repo / 'sample-project/issues.csv').exists())
        self.assertEqual(self.command('sync', '--dry-run')[0], 0)
        self.assertFalse((self.home / '.ai-os').exists())
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertEqual(self.command('sync')[0], 0)
        current = json.loads(self.settings.read_bytes())
        for key, value in json.loads(self.original).items():
            self.assertEqual(current[key], value)
        state = self.state()
        for name in ['schema_version', 'ba_ai_os_version', 'runtime', 'claude_cli_version', 'enabled_packs', 'managed_files', 'managed_settings_keys', 'last_backup_dir']:
            self.assertIn(name, state)
        self.assertEqual(self.command('doctor')[0], 0)
        managed = self.home / '.claude/ba-ai-os/safety-floor.md'
        managed.write_text('Người dùng đã sửa.', encoding='utf-8')
        code, message = self.command('sync')
        self.assertEqual(code, 0)
        self.assertIn('bỏ qua', message)
        self.assertEqual(managed.read_text(encoding='utf-8'), 'Người dùng đã sửa.')
        self.assertEqual(self.state()['last_backup_dir'], state['last_backup_dir'])
        self.assertEqual(self.command('doctor')[0], 1)
        self.assertEqual(self.command('sync', '--rollback')[0], 0)
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertFalse(managed.exists())
        self.assertEqual(self.skill.read_text(encoding='utf-8'), 'Kỹ năng riêng của người dùng.')

    def test_force_and_latest_rollback(self):
        self.install()
        target = self.home / '.claude/ba-ai-os/safety-floor.md'
        target.write_text('Chỉnh sửa cá nhân', encoding='utf-8')
        self.assertEqual(self.command('sync', '--force')[0], 0)
        self.assertNotEqual(target.read_text(), 'Chỉnh sửa cá nhân')
        self.assertEqual(self.command('doctor')[0], 0)
        self.assertEqual(self.command('sync', '--rollback')[0], 0)
        self.assertEqual(target.read_text(encoding='utf-8'), 'Chỉnh sửa cá nhân')

    def test_corrupt_settings_does_not_write(self):
        self.initialize()
        self.settings.write_text('{broken')
        self.assertEqual(self.command('sync')[0], 1)
        self.assertEqual(self.settings.read_text(), '{broken')
        self.assertFalse((self.home / '.ai-os').exists())

    def test_canary_missing_file_and_settings_edit(self):
        self.install()
        file = self.home / '.claude/ba-ai-os/safety-floor.md'
        file.unlink()
        self.assertEqual(self.command('doctor')[0], 1)
        self.assertEqual(self.command('sync')[0], 0)
        settings = json.loads(self.settings.read_text())
        settings['ba_ai_os_managed']['version'] = 'changed'
        self.settings.write_text(json.dumps(settings))
        self.assertEqual(self.command('doctor')[0], 1)

    def test_missing_cli_fails_doctor(self):
        self.install()
        with patch('check_env.claude_version', return_value=None):
            code, output = self.command('doctor')
        self.assertEqual(code, 1)
        self.assertIn('Mẫu yêu cầu IT', output)

    def test_init_idempotence(self):
        self.initialize()
        path = self.repo / 'sample-project/README.md'
        path.write_text('Tùy chỉnh', encoding='utf-8')
        self.initialize()
        self.assertEqual(path.read_text(encoding='utf-8'), 'Tùy chỉnh')

    def test_environment_checker_is_readonly(self):
        missing = self.home / 'new-home'
        before = sorted(str(p.relative_to(self.home)) for p in self.home.rglob('*'))
        result = check_env.check_environment(missing)
        self.assertTrue(result['ok'])
        self.assertFalse(missing.exists())
        self.assertEqual(before, sorted(str(p.relative_to(self.home)) for p in self.home.rglob('*')))

    def test_invalid_pack_aborts_before_mutation(self):
        self.initialize()
        pack = self.repo / 'packs/tools/local-memory/pack.json'
        value = json.loads(pack.read_text())
        value['hooks'] = {}
        pack.write_text(json.dumps(value))
        self.assertEqual(self.command('sync')[0], 1)
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertFalse((self.home / '.ai-os').exists())

    def test_preexisting_unmanaged_file_protected(self):
        target = self.home / '.claude/ba-ai-os/safety-floor.md'
        target.parent.mkdir()
        target.write_text('Đã có trước', encoding='utf-8')
        self.install()
        self.assertEqual(target.read_text(encoding='utf-8'), 'Đã có trước')
        self.assertEqual(self.command('sync', '--rollback')[0], 0)
        self.assertEqual(target.read_text(encoding='utf-8'), 'Đã có trước')

    def test_cli_subprocess_json_env(self):
        result = subprocess.run([sys.executable, str(ROOT / 'check_env.py'), '--home', str(self.home), '--json'],
                                env=dict(os.environ, PATH=''), capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        data = json.loads(result.stdout)
        self.assertFalse(data['ok'])
        self.assertTrue(data['it_ticket'])

    def test_symlink_target_rejected(self):
        self.initialize()
        target = self.home / '.claude/ba-ai-os'
        outside = self.root / 'outside'
        outside.mkdir()
        try:
            target.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('Nền tảng không cho tạo symlink')
        self.assertEqual(self.command('sync')[0], 1)
        self.assertEqual(list(outside.iterdir()), [])

    def test_rollback_hash_validation_before_mutation(self):
        self.install()
        state = self.state()
        backup = self.home / state['last_backup_dir']
        records = json.loads((backup / 'snapshot.json').read_text())
        record = records['.claude/settings.json']
        (backup / record['blob']).write_bytes(b'tampered')
        before = self.settings.read_bytes()
        self.assertEqual(self.command('sync', '--rollback')[0], 1)
        self.assertEqual(self.settings.read_bytes(), before)

    def test_corrupt_state_cannot_claim_user_skill(self):
        self.install()
        state = self.state()
        state['managed_files']['.claude/skills/my-custom-skill/SKILL.md'] = '0' * 64
        (self.home / '.ai-os/managed-state.json').write_text(json.dumps(state))
        self.assertEqual(self.command('sync')[0], 1)
        self.assertEqual(self.command('sync', '--rollback')[0], 1)
        self.assertEqual(self.skill.read_text(encoding='utf-8'), 'Kỹ năng riêng của người dùng.')

    def test_missing_snapshot_refuses_rollback(self):
        self.install()
        snapshot = self.home / self.state()['last_backup_dir'] / 'snapshot.json'
        snapshot.unlink()
        before = self.settings.read_bytes()
        self.assertEqual(self.command('sync', '--rollback')[0], 1)
        self.assertEqual(self.settings.read_bytes(), before)

    def test_interrupted_settings_replace_recovers_original(self):
        self.initialize()
        real_replace = os.replace
        failed = False
        def interrupted(source, target):
            nonlocal failed
            if Path(target) == self.settings and not failed:
                failed = True
                raise OSError('synthetic interrupted replace')
            return real_replace(source, target)
        with patch('core.engine.os.replace', side_effect=interrupted):
            self.assertEqual(self.command('sync')[0], 1)
        self.assertTrue(failed)
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertFalse((self.home / '.claude/ba-ai-os/safety-floor.md').exists())
        self.assertFalse((self.home / '.ai-os/managed-state.json').exists())

    def test_setup_entry_point_subprocess_uses_isolated_home(self):
        result = subprocess.run([sys.executable, str(ROOT / 'setup.py'), 'init', '--defaults',
                                 '--repo', str(self.repo), '--home', str(self.home)],
                                env=dict(os.environ), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = subprocess.run([sys.executable, str(ROOT / 'setup.py'), 'sync', '--dry-run',
                                 '--repo', str(self.repo), '--home', str(self.home)],
                                env=dict(os.environ), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertFalse((self.home / '.ai-os').exists())

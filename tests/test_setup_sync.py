# SPDX-License-Identifier: MIT
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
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
        before = self.settings.read_bytes()
        self.assertEqual(self.command('sync', '--rollback')[0], 1)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(managed.read_text(encoding='utf-8'), 'Người dùng đã sửa.')
        managed.write_bytes((self.repo / 'core/safety-floor.md').read_bytes())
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

    def test_p2_nine_skills_and_exact_validator(self):
        self.install()
        for name in engine.CORE_SKILLS:
            rel = f'.claude/skills/{name}/SKILL.md'
            self.assertTrue(engine.is_managed_path(rel))
            self.assertIn(rel, self.state()['managed_files'])
            self.assertEqual((self.home / rel).read_bytes(), (self.repo / 'core/skills' / name / 'SKILL.md').read_bytes())
        for rel in ['.claude/skills/ba-user-own/SKILL.md', '.claude/skills/ba-requirement-spec/../bad',
                    '.claude/ba-ai-os//file', '.claude/ba-ai-os/./file', '.claude/ba-ai-os/',
                    '/.claude/ba-ai-os/file', '.claude/skills/ba-requirement-spec', '.claude/ba-ai-os/C:bad']:
            self.assertFalse(engine.is_managed_path(rel), rel)
        self.assertEqual(engine.canary(self.home), [])

    def test_p2_corrupt_ba_user_own_state_rejected(self):
        self.install()
        rel = '.claude/skills/ba-user-own/SKILL.md'
        user = self.home / rel
        user.parent.mkdir()
        user.write_text('Nội dung riêng', encoding='utf-8')
        state = self.state()
        state['managed_files'][rel] = engine.sha(user.read_bytes())
        (self.home / '.ai-os/managed-state.json').write_text(json.dumps(state))
        for args in [('sync', '--force'), ('sync', '--rollback'), ('doctor',)]:
            self.assertEqual(self.command(*args)[0], 1)
        self.assertEqual(user.read_text(encoding='utf-8'), 'Nội dung riêng')

    def test_p2_unmanaged_collision_even_force_atomic(self):
        self.initialize()
        name = engine.CORE_SKILLS[0]
        target = self.home / '.claude/skills' / name
        target.mkdir()
        own = target / 'notes.md'
        own.write_text('Người dùng sở hữu', encoding='utf-8')
        for args in [('sync',), ('sync', '--force')]:
            code, output = self.command(*args)
            self.assertEqual(code, 0)
            self.assertIn('bỏ qua toàn bộ skill', output)
            self.assertEqual(list(target.iterdir()), [own])
            self.assertEqual(self.state()['skipped_skills'][name], 'collision')
            self.assertNotIn(f'.claude/skills/{name}/SKILL.md', self.state()['managed_files'])
        self.assertEqual(engine.canary(self.home), [])

    def test_p2_preexisting_empty_skill_directory_collision(self):
        self.initialize()
        name = engine.CORE_SKILLS[0]
        target = self.home / '.claude/skills' / name
        target.mkdir()
        self.assertEqual(self.command('sync', '--force')[0], 0)
        self.assertFalse((target / 'SKILL.md').exists())
        self.assertEqual(self.state()['skipped_skills'][name], 'collision')

    def test_p2_unmanaged_file_added_to_managed_skill_force_skips(self):
        self.install()
        name = engine.CORE_SKILLS[0]
        target = self.home / '.claude/skills' / name
        original = (target / 'SKILL.md').read_bytes()
        (target / 'mine.md').write_text('Riêng')
        (self.repo / 'core/skills' / name / 'SKILL.md').write_text('Nguồn mới')
        self.assertEqual(self.command('sync', '--force')[0], 0)
        self.assertEqual((target / 'SKILL.md').read_bytes(), original)
        self.assertEqual(self.state()['skipped_skills'][name], 'collision')

    def test_p2_user_edit_skips_entire_skill(self):
        name = engine.CORE_SKILLS[0]
        source = self.repo / 'core/skills' / name
        (source / 'reference.md').write_text('Bản gốc')
        self.install()
        target = self.home / '.claude/skills' / name
        (target / 'SKILL.md').write_text('Người dùng sửa')
        (source / 'reference.md').write_text('Bản mới')
        (source / 'new.md').write_text('Mới')
        code, output = self.command('sync')
        self.assertEqual(code, 0)
        self.assertIn('bỏ qua toàn bộ skill', output)
        self.assertEqual((target / 'reference.md').read_text(), 'Bản gốc')
        self.assertFalse((target / 'new.md').exists())
        self.assertEqual((target / 'SKILL.md').read_text(), 'Người dùng sửa')
        self.assertEqual(self.command('sync', '--force')[0], 0)
        self.assertEqual((target / 'reference.md').read_text(), 'Bản mới')

    def test_p2_stale_cleanup_and_rollback(self):
        name = engine.CORE_SKILLS[0]
        source = self.repo / 'core/skills' / name / 'references/old.md'
        source.parent.mkdir()
        source.write_text('Tài liệu cũ')
        self.install()
        rel = f'.claude/skills/{name}/references/old.md'
        source.unlink()
        self.assertEqual(self.command('sync')[0], 0)
        self.assertNotIn(rel, self.state()['managed_files'])
        self.assertFalse((self.home / rel).parent.exists())
        self.assertEqual(self.command('sync', '--rollback')[0], 0)
        self.assertEqual((self.home / rel).read_text(), 'Tài liệu cũ')
        self.assertIn(rel, self.state()['managed_files'])

    def test_p2_stale_pack_cleanup_preserves_user_edits(self):
        self.install()
        state = self.state()
        rel = '.claude/ba-ai-os/retired/nested/old.txt'
        target = self.home / rel
        target.parent.mkdir(parents=True)
        target.write_text('Cũ')
        state['managed_files'][rel] = engine.sha(target.read_bytes())
        (self.home / '.ai-os/managed-state.json').write_text(json.dumps(state))
        self.assertEqual(self.command('sync')[0], 0)
        self.assertFalse(target.parent.parent.exists())
        self.assertEqual(self.command('sync', '--rollback')[0], 0)
        target.write_text('Đã sửa')
        self.assertEqual(self.command('sync')[0], 0)
        self.assertEqual(target.read_text(), 'Đã sửa')

    def test_p2_rollback_protects_post_sync_skill_edit(self):
        self.install()
        target = self.home / '.claude/skills' / engine.CORE_SKILLS[0] / 'SKILL.md'
        target.write_text('Sửa sau sync')
        settings = self.settings.read_bytes()
        with self.assertRaisesRegex(ValueError, 'người dùng sửa'):
            engine.rollback(self.home)
        self.assertEqual(target.read_text(), 'Sửa sau sync')
        self.assertEqual(self.settings.read_bytes(), settings)

    def test_p2_rollback_removes_only_empty_managed_skill_dirs(self):
        self.install()
        self.assertEqual(self.command('sync', '--rollback')[0], 0)
        self.assertTrue((self.home / '.claude/skills').is_dir())
        self.assertTrue(self.skill.is_file())
        for name in engine.CORE_SKILLS:
            self.assertFalse((self.home / '.claude/skills' / name).exists())

    def test_p2_skills_symlink_skips_and_core_syncs(self):
        self.initialize()
        shutil.rmtree(self.home / '.claude/skills')
        outside = self.root / 'outside'
        outside.mkdir()
        (self.home / '.claude/skills').symlink_to(outside, target_is_directory=True)
        code, output = self.command('sync')
        self.assertEqual(code, 0)
        self.assertIn('symlink', output)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertTrue((self.home / '.claude/ba-ai-os/safety-floor.md').is_file())
        self.assertEqual(self.state()['skipped_skills'], dict.fromkeys(engine.CORE_SKILLS, 'symlink'))
        self.assertEqual(engine.canary(self.home), [])
        self.assertEqual(self.command('sync', '--rollback')[0], 0)
        self.assertTrue((self.home / '.claude/skills').is_symlink())

    def test_p2_canary_requires_nine_skills(self):
        self.install()
        state = self.state()
        state['managed_files'].pop(f'.claude/skills/{engine.CORE_SKILLS[0]}/SKILL.md')
        (self.home / '.ai-os/managed-state.json').write_text(json.dumps(state))
        self.assertTrue(any('Thiếu core skill' in f for f in engine.canary(self.home)))

    def test_p2_init_preserves_existing_sample_and_adds_missing_issues(self):
        sample = self.repo / 'sample-project'
        sample.mkdir()
        (sample / 'README.md').write_text('HomeCare hiện có')
        self.initialize()
        self.assertEqual((sample / 'README.md').read_text(), 'HomeCare hiện có')
        self.assertTrue((sample / 'issues.csv').read_bytes().startswith(b'\xef\xbb\xbf'))

    def test_p2_rollback_protects_unchanged_skill_outside_latest_snapshot(self):
        self.install()
        floor = self.repo / 'core/safety-floor.md'
        floor.write_text(floor.read_text() + '\nThay đổi nguồn giả lập.\n')
        self.assertEqual(self.command('sync')[0], 0)
        target = self.home / '.claude/skills' / engine.CORE_SKILLS[0] / 'SKILL.md'
        target.write_text('Sửa sau sync chỉ cập nhật floor')
        with self.assertRaisesRegex(ValueError, 'người dùng sửa'):
            engine.rollback(self.home)
        self.assertEqual(target.read_text(), 'Sửa sau sync chỉ cập nhật floor')

    def test_p2_stale_user_skill_file_kept_even_force(self):
        name = engine.CORE_SKILLS[0]
        source = self.repo / 'core/skills' / name / 'old.md'
        source.write_text('Nguồn cũ')
        self.install()
        target = self.home / '.claude/skills' / name / 'old.md'
        target.write_text('Người dùng sửa file cũ')
        source.unlink()
        self.assertEqual(self.command('sync', '--force')[0], 0)
        self.assertEqual(target.read_text(), 'Người dùng sửa file cũ')
        self.assertIn(f'.claude/skills/{name}/old.md', self.state()['managed_files'])

    def test_p2_skills_become_symlink_after_install_core_still_syncs(self):
        self.install()
        shutil.move(self.home / '.claude/skills', self.root / 'moved-skills')
        (self.home / '.claude/skills').symlink_to(self.root / 'moved-skills', target_is_directory=True)
        floor = self.repo / 'core/safety-floor.md'
        floor.write_text('Floor mới giả lập')
        self.assertEqual(self.command('sync')[0], 0)
        self.assertEqual((self.home / '.claude/ba-ai-os/safety-floor.md').read_text(), 'Floor mới giả lập')
        self.assertEqual(self.state()['skipped_skills'], dict.fromkeys(engine.CORE_SKILLS, 'symlink'))

    def test_p2_failure_mid_skill_sync_restores_snapshot(self):
        self.initialize()
        real_replace = os.replace
        failed = False
        def interrupted(source, target):
            nonlocal failed
            if Path(target).as_posix().endswith('/ba-backlog-audit/SKILL.md') and not failed:
                failed = True
                raise OSError('Gián đoạn giả lập giữa các skill')
            return real_replace(source, target)
        with patch('core.engine.os.replace', side_effect=interrupted):
            self.assertEqual(self.command('sync')[0], 1)
        self.assertTrue(failed)
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertFalse((self.home / '.ai-os/managed-state.json').exists())
        for name in engine.CORE_SKILLS:
            self.assertFalse((self.home / '.claude/skills' / name).exists())

    def test_w1_five_default_packs_and_nine_core_skills(self):
        self.initialize()
        profile = tomllib.loads((self.repo / 'local/profile.toml').read_text(encoding='utf-8'))
        self.assertEqual(profile['enabled_packs'], engine.DEFAULTS)
        self.assertEqual(len(profile['enabled_packs']), 6)
        self.assertEqual(len(engine.CORE_SKILLS), 10)
        self.assertEqual(engine.VERSION, '1.2.0')

    def test_w1_upgrade_profile_preserves_selection_runtime_and_sync_mode(self):
        self.initialize()
        profile = self.repo / 'local/profile.toml'
        original = 'runtime = "custom-runtime"\nsync_mode = "custom-mode"\nenabled_packs = ["custom-pack", "csv-json-tracker"]\n'
        profile.write_text(original, encoding='utf-8')
        self.initialize()
        self.assertEqual(profile.read_text(encoding='utf-8'), original)
        self.assertEqual(self.command('init', '--upgrade-profile')[0], 0)
        upgraded = tomllib.loads(profile.read_text(encoding='utf-8'))
        self.assertEqual(upgraded['runtime'], 'custom-runtime')
        self.assertEqual(upgraded['sync_mode'], 'custom-mode')
        self.assertEqual(upgraded['enabled_packs'], ['custom-pack', 'csv-json-tracker'] + [n for n in engine.DEFAULTS if n != 'csv-json-tracker'])
        before = profile.read_bytes()
        self.assertEqual(self.command('init', '--upgrade-profile')[0], 0)
        self.assertEqual(profile.read_bytes(), before)

    def test_w1_upgrade_profile_invalid_input_does_not_write(self):
        self.initialize()
        profile = self.repo / 'local/profile.toml'
        for source in ['broken', 'runtime="claude-code"\nsync_mode="copy"\nenabled_packs=[1]\n']:
            profile.write_text(source, encoding='utf-8')
            self.assertEqual(self.command('init', '--upgrade-profile')[0], 1)
            self.assertEqual(profile.read_text(encoding='utf-8'), source)

    def test_w1_old_profile_warning_then_upgrade(self):
        self.initialize()
        profile = self.repo / 'local/profile.toml'
        profile.write_text('runtime="claude-code"\nsync_mode="copy"\nenabled_packs=["local-memory"]\n', encoding='utf-8')
        code, message = self.command('sync')
        self.assertEqual(code, 0)
        self.assertIn('setup.py init --upgrade-profile', message)
        self.assertEqual(self.state()['enabled_packs'], ['local-memory'])
        self.assertEqual(self.command('init', '--upgrade-profile')[0], 0)
        self.assertEqual(self.command('sync')[0], 0)
        self.assertEqual(self.state()['enabled_packs'], engine.DEFAULTS)

    def test_w1_post_hashes_cover_all_managed_files_and_entire_settings(self):
        self.install()
        state = self.state()
        self.assertEqual(set(state['post_hashes']), set(state['managed_files']) | {'.claude/settings.json'})
        for rel, expected in state['post_hashes'].items():
            self.assertEqual(expected, engine.sha((self.home / rel).read_bytes()))
        self.assertEqual(self.command('doctor')[0], 0)

    def test_w1_rollback_blocks_pack_safety_floor_and_settings_edits_before_any_write(self):
        self.install()
        targets = ['.claude/ba-ai-os/safety-floor.md', '.claude/ba-ai-os/packs/office-docs/reader.py', '.claude/settings.json']
        for rel in targets:
            target = self.home / rel
            original = target.read_bytes()
            target.write_bytes(original + b'\n ')
            baseline = {p.relative_to(self.home): p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
            code, message = self.command('sync', '--rollback')
            self.assertEqual(code, 1, message)
            self.assertIn('người dùng sửa', message)
            self.assertEqual(baseline, {p.relative_to(self.home): p.read_bytes() for p in self.home.rglob('*') if p.is_file()})
            target.write_bytes(original)
        self.assertEqual(self.command('sync', '--rollback')[0], 0)

    def test_w1_rollback_protects_pack_outside_latest_snapshot(self):
        self.install()
        (self.repo / 'core/safety-floor.md').write_text('Nguồn mới', encoding='utf-8')
        self.assertEqual(self.command('sync')[0], 0)
        target = self.home / '.claude/ba-ai-os/packs/spec-validators/wireframe.py'
        target.write_text('Sửa sau sync', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'người dùng sửa'):
            engine.rollback(self.home)
        self.assertEqual(target.read_text(encoding='utf-8'), 'Sửa sau sync')

    def test_w1_rollback_deleted_file_manual_recreation_protected(self):
        source = self.repo / 'packs/tools/local-memory/retired.txt'
        source.write_text('Nguồn cũ', encoding='utf-8')
        self.install()
        source.unlink()
        self.assertEqual(self.command('sync')[0], 0)
        target = self.home / '.claude/ba-ai-os/packs/local-memory/retired.txt'
        target.write_text('Người dùng tạo lại', encoding='utf-8')
        self.assertEqual(self.command('sync', '--rollback')[0], 1)
        self.assertEqual(target.read_text(encoding='utf-8'), 'Người dùng tạo lại')

    def test_w1_legacy_hash_fallback_covers_pack_and_settings_managed_key(self):
        self.install()
        state = self.state()
        del state['post_hashes']
        statepath = self.home / '.ai-os/managed-state.json'
        statepath.write_text(json.dumps(state), encoding='utf-8')
        target = self.home / '.claude/ba-ai-os/packs/local-memory/local_memory.py'
        original = target.read_bytes()
        target.write_bytes(b'changed')
        self.assertEqual(self.command('sync', '--rollback')[0], 1)
        target.write_bytes(original)
        self.assertEqual(self.command('sync', '--rollback')[0], 0)

    def test_w1_rollback_rejects_wrong_engine_version_and_incomplete_hashes(self):
        self.install()
        original = self.state()
        for state in [dict(original, ba_ai_os_version='0.0.0'), dict(original, post_hashes={})]:
            (self.home / '.ai-os/managed-state.json').write_text(json.dumps(state), encoding='utf-8')
            before = self.settings.read_bytes()
            self.assertEqual(self.command('sync', '--rollback')[0], 1)
            self.assertEqual(self.settings.read_bytes(), before)

    def test_w1_doctor_rejects_unsafe_metadata_and_missing_pack_files(self):
        self.install()
        pack = self.home / '.claude/ba-ai-os/packs/office-docs/pack.json'
        metadata = json.loads(pack.read_text(encoding='utf-8'))
        metadata['doctor_checks'] = ['python3 -B {pack_dir}/office_docs.py --help; unsafe']
        pack.write_text(json.dumps(metadata), encoding='utf-8')
        code, message = self.command('doctor')
        self.assertEqual(code, 1)
        self.assertIn('doctor_checks', message)
        pack.unlink()
        self.assertEqual(self.command('doctor')[0], 1)

    def test_w1_upgrade_profile_exposed_by_setup_cli(self):
        self.initialize()
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'setup.py'), 'init', '--upgrade-profile',
                                 '--repo', str(self.repo), '--home', str(self.home)], capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_w1_legacy_fallback_protects_entire_settings_including_private_keys(self):
        self.install()
        state = self.state()
        del state['post_hashes']
        (self.home / '.ai-os/managed-state.json').write_text(json.dumps(state), encoding='utf-8')
        before = self.settings.read_bytes()
        for content in (before + b'\n', before.replace(b'"dark"', b'"light"')):
            self.settings.write_bytes(content)
            self.assertEqual(self.command('sync', '--rollback')[0], 1)
            self.assertEqual(self.settings.read_bytes(), content)
        self.settings.write_bytes(before)
        self.assertEqual(self.command('sync', '--rollback')[0], 0)

    def test_w1_legacy_fallback_preserves_original_settings_bytes_when_sync_did_not_change_settings(self):
        self.install()
        # Tạo snapshot chỉ đổi floor; settings phải giữ nguyên byte hiện có.
        (self.repo / 'core/safety-floor.md').write_text('Nguồn floor thay đổi', encoding='utf-8')
        current = self.settings.read_bytes()
        self.assertEqual(self.command('sync')[0], 0)
        state = self.state()
        del state['post_hashes']
        (self.home / '.ai-os/managed-state.json').write_text(json.dumps(state), encoding='utf-8')
        self.assertEqual(self.command('sync', '--rollback')[0], 0)
        self.assertEqual(self.settings.read_bytes(), current)

    def test_w1_failure_writing_state_after_settings_restores_all_files(self):
        self.initialize()
        real_replace = os.replace
        failed = False
        def interrupted(source, target):
            nonlocal failed
            if Path(target) == self.home / '.ai-os/managed-state.json' and not failed:
                failed = True
                raise OSError('Gián đoạn khi ghi state sau settings')
            return real_replace(source, target)
        with patch('core.engine.os.replace', side_effect=interrupted):
            self.assertEqual(self.command('sync')[0], 1)
        self.assertTrue(failed)
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertFalse((self.home / '.ai-os/managed-state.json').exists())
        self.assertFalse((self.home / '.claude/ba-ai-os/safety-floor.md').exists())

    def test_w2_hook_is_metadata_only_and_nine_skill_packs_available(self):
        self.install()
        settings = json.loads(self.settings.read_text())
        self.assertEqual(settings['hooks'], {'custom': []})
        binding = settings['ba_ai_os_managed']['bindings']['office-docs']
        self.assertNotIn('hooks', binding)
        self.assertEqual(binding['opt_in_hook_count'], 1)
        managed_blob = json.dumps(settings['ba_ai_os_managed'])
        self.assertNotIn('PreToolUse', managed_blob)
        self.assertNotIn('PermissionRequest', managed_blob)
        self.assertEqual(set(engine.SKILL_PACKS), set(engine.CORE_SKILLS))
        self.assertEqual(engine.skill_pack_doctor(self.home), [])
        (self.home / '.claude/ba-ai-os/packs/office-docs/pack.json').unlink()
        self.assertTrue(any('ba-requirement-spec' in f for f in engine.skill_pack_doctor(self.home)))

    def test_w2_disabled_pack_is_nonblocking_with_markdown_fallback(self):
        self.initialize()
        profile = self.repo / 'local/profile.toml'
        profile.write_text('runtime="claude-code"\nsync_mode="copy"\nenabled_packs=["local-memory"]\n')
        self.assertEqual(self.command('sync')[0], 0)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            failures = engine.skill_pack_doctor(self.home)
        self.assertEqual(failures, [])
        self.assertIn('Markdown', output.getvalue())
        self.assertEqual(self.command('doctor')[0], 0)

    def test_optional_office_toolkit_preflight(self):
        def item():
            result = check_env.check_environment(self.home)
            self.assertTrue(result['ok'])
            return next(c for c in result['checks'] if c['name'] == 'agent-office-toolkit')
        self.assertTrue(item()['optional'])
        self.assertFalse(item()['ok'])
        for base in ('.claude/skills', '.gemini/config/skills'):
            with self.subTest(base=base):
                skill = self.home / base / 'agent-office-toolkit'
                skill.mkdir(parents=True)
                self.assertFalse(item()['ok'])
                (skill / 'SKILL.md').write_text('synthetic')
                self.assertTrue(item()['ok'])
                (skill / 'SKILL.md').unlink()

    def test_w2_optional_markitdown_preflight_missing_and_present(self):
        for available in (None, '/synthetic/markitdown'):
            with patch('check_env.shutil.which', return_value=available), patch('check_env.importlib.util.find_spec', return_value=None):
                result = check_env.check_environment(self.home)
            item = next(c for c in result['checks'] if c['name'] == 'markitdown')
            self.assertTrue(item['optional'])
            self.assertEqual(item['ok'], bool(available))
            self.assertEqual(item['fix'], 'pip install --user "markitdown[pdf,docx,xlsx,pptx]"')
            self.assertTrue(result['ok'])

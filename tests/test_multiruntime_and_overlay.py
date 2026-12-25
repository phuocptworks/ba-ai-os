# SPDX-License-Identifier: MIT
"""Kiểm tra runtime độc lập và ranh giới ownership của personal overlay."""
import contextlib
import copy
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
from core.pack_schema import ADAPTER_KEYS, load_pack, validate
from tests.helpers import ROOT, isolated_env


class RuntimeOverlayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo, self.home = self.root / 'repo', self.root / 'home'
        self.repo.mkdir()
        self.home.mkdir()
        for name in ('core', 'packs'):
            shutil.copytree(ROOT / name, self.repo / name, ignore=shutil.ignore_patterns('__pycache__'))
        for target, value in (('check_env.claude_version', 'synthetic-cli'),
                              ('core.engine.claude_version', 'synthetic-cli'),
                              ('check_env.agy_version', None), ('core.engine.agy_version', None),
                              ('check_env.codex_version', None), ('core.engine.codex_version', None)):
            mock = patch(target, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        env = patch.dict(os.environ, isolated_env(self.home))
        env.start()
        self.addCleanup(env.stop)

    def command(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = engine.main([*args, '--repo', str(self.repo), '--home', str(self.home)])
        return code, output.getvalue()

    def ok(self, *args):
        code, output = self.command(*args)
        self.assertEqual(code, 0, output)
        return output

    def profile(self, runtime='claude-code', packs=None, local_packs=(), local_skills=()):
        target = self.repo / 'local/profile.toml'
        target.parent.mkdir(exist_ok=True)
        value = {'runtime': runtime, 'enabled_packs': list(engine.DEFAULTS if packs is None else packs),
                 'sync_mode': 'copy', 'local_packs': list(local_packs), 'local_skills': list(local_skills)}
        target.write_text(''.join(k + '=' + json.dumps(v) + '\n' for k, v in value.items()), encoding='utf-8')
        return target

    def state(self, runtime='claude-code'):
        return json.loads((self.home / engine.RUNTIME_LAYOUTS[runtime]['state_file']).read_text())

    def write_state(self, state, runtime='claude-code'):
        (self.home / engine.RUNTIME_LAYOUTS[runtime]['state_file']).write_bytes(engine.encoded(state))

    def tree(self, root=None):
        root = root or self.home
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}

    def personal_pack(self, name='personal-memory', provenance='local', license='Personal-use'):
        source = self.repo / 'packs/tools/local-memory'
        target = self.repo / 'local/packs' / name
        shutil.copytree(source, target)
        manifest = json.loads((target / 'pack.json').read_text())
        manifest.update(name=name, provenance=provenance, license=license)
        (target / 'pack.json').write_bytes(engine.encoded(manifest))
        return target

    def personal_skill(self, name='personal-notes'):
        target = self.repo / 'local/skills' / name
        target.mkdir(parents=True)
        (target / 'SKILL.md').write_text('# Ghi chú cá nhân\n', encoding='utf-8')
        (target / 'references').mkdir()
        (target / 'references/guide.md').write_text('Tài liệu tham khảo.\n', encoding='utf-8')
        return target

    def test_five_antigravity_adapters_exact_schema_and_fail_closed(self):
        for name in engine.DEFAULTS:
            with self.subTest(pack=name):
                directory = self.repo / 'packs/tools' / name
                raw = json.loads((directory / 'adapters/antigravity.json').read_text())
                self.assertEqual(set(raw), ADAPTER_KEYS)
                self.assertEqual(raw['runtime'], 'antigravity')
                self.assertIs(raw['supports_hooks'], False)
                self.assertEqual(raw['mcp_servers'], {})
                self.assertEqual(raw['hooks'], {})
                self.assertEqual(raw['rule_snippets'], [])
                result = load_pack(directory, runtime='antigravity')
                guarded = result['pack']['requires_write_guard']
                self.assertEqual(result['downgraded_to_readonly'], guarded)
                self.assertEqual(result['adapter']['write_tools'], [] if guarded else raw['write_tools'])
                self.assertEqual(result['adapter']['read_only_tools'], raw['read_only_tools'])
                self.assertEqual(bool(result['warnings']), guarded)
                if name in ('office-docs', 'spec-validators'):
                    self.assertTrue(result['adapter']['write_tools'])

    def test_five_codex_adapters_exact_schema_and_fail_closed(self):
        for name in engine.DEFAULTS:
            with self.subTest(pack=name):
                directory = self.repo / 'packs/tools' / name
                raw = json.loads((directory / 'adapters/codex.json').read_text())
                self.assertEqual(set(raw), ADAPTER_KEYS)
                self.assertEqual(raw['runtime'], 'codex')
                self.assertIs(raw['supports_hooks'], False)
                for key, empty in (('mcp_servers', {}), ('hooks', {}), ('rule_snippets', [])):
                    self.assertEqual(raw[key], empty)
                result = load_pack(directory, runtime='codex')
                guarded = result['pack']['requires_write_guard']
                self.assertEqual(result['downgraded_to_readonly'], guarded)
                self.assertEqual(result['adapter']['write_tools'], [] if guarded else raw['write_tools'])

    def test_codex_install_doctor_rollback_preserve_user_config(self):
        preserved = ['.codex/config.toml', '.codex/hooks.json', '.codex/AGENTS.md', '.codex/skills/user-skill/SKILL.md',
                     '.agents/skills/user-skill/SKILL.md', '.claude/settings.json', '.gemini/GEMINI.md']
        for rel in preserved:
            target = self.home / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b'User-owned content\n')
        before = self.tree()
        self.profile('codex')
        self.assertIn('~/.codex/ba-ai-os/safety-floor.md', self.ok('sync'))
        for name in engine.CORE_SKILLS:
            source = (self.repo / 'core/skills' / name / 'SKILL.md').read_bytes()
            installed = (self.home / '.agents/skills' / name / 'SKILL.md').read_bytes()
            self.assertEqual(installed, source.replace(b'~/.claude/ba-ai-os/', b'~/.codex/ba-ai-os/'))
            self.assertNotIn(b'~/.claude/ba-ai-os/', installed)
        added = set(self.tree()) - set(before)
        self.assertTrue(all(r.startswith(('.codex/ba-ai-os/', '.agents/skills/ba-', '.ai-os/')) for r in added))
        for rel, data in before.items():
            self.assertEqual((self.home / rel).read_bytes(), data)
        self.assertEqual(engine.canary(self.home, 'codex'), [])
        with patch('check_env.claude_version', return_value=None):
            self.ok('doctor')
        self.ok('rollback')
        self.assertEqual({r: d for r, d in self.tree().items() if not r.startswith('.ai-os/')}, before)
        self.assertFalse((self.home / '.codex/ba-ai-os').exists())

    def test_codex_core_skill_collision_and_symlink_survive_force(self):
        self.profile('codex')
        taken, linked = engine.CORE_SKILLS[:2]
        root = self.home / '.agents/skills'
        (root / taken).mkdir(parents=True)
        (root / taken / 'SKILL.md').write_bytes(b'User skill\n')
        outside = self.root / 'outside'
        outside.mkdir()
        try:
            (root / linked).symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('Máy không cho tạo symlink')
        self.ok('sync', '--force')
        self.assertEqual((root / taken / 'SKILL.md').read_bytes(), b'User skill\n')
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(self.state('codex')['skipped_skills'], {taken: 'collision', linked: 'collision'})
        self.ok('doctor')
        self.ok('rollback')
        self.assertEqual((root / taken / 'SKILL.md').read_bytes(), b'User skill\n')
        self.assertTrue((root / linked).is_symlink())

    def test_all_installs_three_independent_runtimes(self):
        self.ok('init', '--runtime', 'all')
        self.assertEqual(tomllib.loads((self.repo / 'local/profile.toml').read_text())['runtime'], 'all')
        self.assertEqual(engine.runtimes(runtime='all'), ['claude-code', 'antigravity', 'codex'])
        self.ok('sync')
        self.ok('doctor')
        others = self.tree(self.home / '.claude'), self.tree(self.home / '.gemini')
        self.ok('rollback', '--runtime', 'codex')
        self.assertFalse((self.home / '.codex/ba-ai-os').exists())
        self.assertEqual((self.tree(self.home / '.claude'), self.tree(self.home / '.gemini')), others)
        self.ok('sync')
        self.ok('rollback', '--runtime', 'all')
        for layout in engine.RUNTIME_LAYOUTS.values():
            self.assertFalse((self.home / layout['base_dir']).exists())

    def test_existing_both_profile_never_installs_codex_until_all_selected(self):
        self.profile('both')
        self.assertEqual(engine.runtimes(runtime='both'), ['claude-code', 'antigravity'])
        self.ok('sync')
        self.ok('doctor')
        self.assertFalse((self.home / '.codex').exists())
        self.assertFalse((self.home / '.agents').exists())
        baseline = self.tree()
        self.ok('sync', '--runtime', 'all')
        self.assertEqual(engine.canary(self.home, 'all'), [])
        self.assertEqual({r: d for r, d in self.tree().items() if r in baseline}, baseline)

    def test_antigravity_installs_and_preserves_all_user_roots(self):
        preserved = ['.claude/CLAUDE.md', '.claude/settings.json', '.claude/skills/user-skill/SKILL.md',
                     '.gemini/GEMINI.md', '.gemini/config/AGENTS.md', '.gemini/config/skills/user-skill/SKILL.md']
        for rel in preserved:
            target = self.home / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b'User-owned content\n')
        before = self.tree()
        self.profile('antigravity')
        output = self.ok('sync')
        self.assertIn('@~/.gemini/ba-ai-os/safety-floor.md', output)
        self.assertTrue((self.home / '.gemini/ba-ai-os/safety-floor.md').is_file())
        for name in engine.CORE_SKILLS:
            self.assertTrue((self.home / '.gemini/config/skills' / name / 'SKILL.md').is_file())
        for rel, data in before.items():
            self.assertEqual((self.home / rel).read_bytes(), data)
        self.assertFalse((self.home / '.ai-os/managed-state.json').exists())
        self.assertFalse((self.home / '.ai-os/backups').exists())
        self.assertEqual(engine.canary(self.home, 'antigravity'), [])
        with patch('check_env.claude_version', return_value=None):
            self.ok('doctor')
        self.ok('rollback')
        for rel, data in before.items():
            self.assertEqual((self.home / rel).read_bytes(), data)
        self.assertFalse((self.home / '.gemini/ba-ai-os').exists())

    def test_both_have_independent_state_backup_doctor_and_rollback(self):
        self.profile('both')
        self.ok('sync')
        self.assertEqual(engine.canary(self.home, 'both'), [])
        self.ok('doctor', '--runtime', 'both')
        claude = self.tree(self.home / '.claude')
        claude_state = (self.home / '.ai-os/managed-state.json').read_bytes()
        for runtime, layout in ((r, engine.RUNTIME_LAYOUTS[r]) for r in engine.RUNTIME_GROUPS['both']):
            state = self.state(runtime)
            self.assertEqual(state['runtime'], runtime)
            self.assertTrue(state['last_backup_dir'].startswith(layout['backups_dir'] + '/'))
            self.assertEqual(set(state['post_hashes']), set(state['managed_files']) | {layout['settings_file']})
        self.ok('rollback', '--runtime', 'antigravity')
        self.assertFalse((self.home / '.gemini/ba-ai-os').exists())
        self.assertFalse((self.home / '.ai-os/managed-state-antigravity.json').exists())
        self.assertEqual(self.tree(self.home / '.claude'), claude)
        self.assertEqual((self.home / '.ai-os/managed-state.json').read_bytes(), claude_state)
        self.ok('doctor', '--runtime', 'claude-code')
        self.ok('sync', '--runtime', 'antigravity')
        self.ok('sync', '--rollback', '--runtime', 'both')
        self.assertFalse((self.home / '.claude/ba-ai-os').exists())
        self.assertFalse((self.home / '.gemini/ba-ai-os').exists())

    def test_runtimes_array_and_cli_override_are_not_profile_mutations(self):
        path = self.profile()
        path.write_text(path.read_text().replace('runtime="claude-code"', 'runtimes=["claude-code", "antigravity"]'))
        before = path.read_bytes()
        self.ok('sync', '--runtime', 'antigravity')
        self.assertFalse((self.home / '.claude').exists())
        self.assertEqual(path.read_bytes(), before)
        self.ok('sync')
        self.ok('doctor')
        self.ok('rollback')
        self.assertFalse((self.home / '.claude/ba-ai-os').exists())
        self.assertFalse((self.home / '.gemini/ba-ai-os').exists())

    def test_both_dry_run_and_noop_preserve_runtime_backups(self):
        self.profile('both')
        before = self.tree()
        self.ok('sync', '--dry-run')
        self.assertEqual(self.tree(), before)
        self.assertFalse((self.home / '.ai-os').exists())
        self.ok('sync')
        baseline = self.tree()
        self.ok('sync')
        self.assertEqual(self.tree(), baseline)

    def test_overlay_both_namespaces_hashes_canary_doctor_and_rollback(self):
        self.personal_pack(name='local-memory')
        self.personal_skill()
        self.profile('all', local_packs=['local-memory'], local_skills=['personal-notes'])
        self.ok('sync')
        self.ok('doctor', '--runtime', 'all')
        for runtime, layout in engine.RUNTIME_LAYOUTS.items():
            state = self.state(runtime)
            self.assertEqual(state['managed_local_skills'], ['personal-notes'])
            core = self.home / layout['base_dir'] / 'packs/local-memory/pack.json'
            local = self.home / layout['base_dir'] / 'local-packs/local-memory/pack.json'
            self.assertEqual(json.loads(core.read_text())['provenance'], 'original')
            self.assertEqual(json.loads(local.read_text())['provenance'], 'local')
            for tail in ('SKILL.md', 'references/guide.md'):
                rel = layout['skills_dir'] + '/personal-notes/' + tail
                self.assertFalse(engine.is_managed_path(rel, runtime))
                self.assertTrue(engine.is_managed_path(rel, runtime, state['managed_local_skills']))
                self.assertEqual(state['managed_files'][rel], engine.sha((self.home / rel).read_bytes()))
                self.assertEqual(state['post_hashes'][rel], state['managed_files'][rel])
            bindings = state['managed_settings_keys'][engine.MANAGED_KEY]['bindings']
            self.assertIn('local-memory', bindings)
            self.assertIn('local-packs/local-memory', bindings)
            self.assertEqual(bindings['local-packs/local-memory']['write_tools'], [])
        self.ok('rollback', '--runtime', 'all')
        for layout in engine.RUNTIME_LAYOUTS.values():
            self.assertFalse((self.home / layout['skills_dir'] / 'personal-notes').exists())
            self.assertFalse((self.home / layout['base_dir']).exists())
        self.assertTrue((self.repo / 'local/skills/personal-notes/SKILL.md').is_file())

    def test_local_license_provenance_relaxation_never_applies_to_repository_packs(self):
        local = self.personal_pack()
        for provenance in ('original', 'local', 'internal', 'third-party'):
            manifest = json.loads((local / 'pack.json').read_text())
            manifest['provenance'] = provenance
            (local / 'pack.json').write_bytes(engine.encoded(manifest))
            self.assertTrue(load_pack(local, allow_local=True)['downgraded_to_readonly'])
            with self.assertRaises(ValueError):
                load_pack(local)
        self.profile(local_packs=['personal-memory'])
        core = self.repo / 'packs/tools/local-memory/pack.json'
        manifest = json.loads(core.read_text())
        for changes in ({'license': 'Personal-use'}, {'provenance': 'local'}):
            core.write_bytes(engine.encoded(dict(manifest, **changes)))
            self.assertEqual(self.command('sync')[0], 1)
            self.assertFalse((self.home / '.ai-os').exists())

    def test_local_schema_still_checks_exact_keys_types_and_fail_closed_bindings(self):
        directory = self.personal_pack()
        result = load_pack(directory, allow_local=True)
        manifest, adapter = result['pack'], result['adapter']
        for changes in ({'license': ''}, {'license': '  '}, {'license': 42}, {'provenance': 'unverified'},
                        {'requires_write_guard': 'true'}, {'skills': 'SKILL.md'}, {'hooks': {}}, {'default_enabled': 1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate(dict(manifest, **changes), adapter, allow_local=True)
        for changes in ({'extra': []}, {'supports_hooks': 'false'}, {'write_tools': 'write'}, {'hooks': []}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate(manifest, dict(adapter, **changes), allow_local=True)
        dangerous = dict(adapter, write_tools=['write'], mcp_servers={'opaque': {}}, hooks={'opaque': []}, rule_snippets=['write'])
        safe = validate(manifest, dangerous, allow_local=True)['adapter']
        self.assertEqual(safe['write_tools'], [])
        self.assertEqual(safe['hooks'], {})
        self.assertEqual(safe['mcp_servers'], {})
        self.assertEqual(safe['rule_snippets'], [])
        self.assertEqual(dangerous['write_tools'], ['write'])

    def test_reject_invalid_overlay_names_before_any_home_mutation(self):
        for key in ('local_packs', 'local_skills'):
            for name in ('../escape', 'a/b', 'a\\b', '..', 'a..b', '.', '', '/absolute', 'C:escape', 42):
                with self.subTest(key=key, name=name):
                    self.profile('both', **{key: [name]})
                    self.assertEqual(self.command('sync')[0], 1)
                    self.assertEqual(self.tree(), {})
                    self.assertFalse((self.home / '.ai-os').exists())
        self.profile(local_skills=[engine.CORE_SKILLS[0]])
        self.assertEqual(self.command('sync', '--force')[0], 1)
        self.assertFalse((self.home / '.ai-os').exists())
        for selection in ([engine.CORE_SKILLS[0].upper()], [engine.CORE_SKILLS[0] + '.'], ['notes', 'NOTES']):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                engine.names(selection, 'local_skills', local_skill=True)

    def test_reject_duplicates_bad_overlay_types_and_missing_skill(self):
        for key in ('local_packs', 'local_skills'):
            for value in (['duplicate', 'duplicate'], 'not-a-list', [False]):
                path = self.profile()
                data = tomllib.loads(path.read_text())
                data[key] = value
                path.write_text(''.join(k + '=' + json.dumps(v) + '\n' for k, v in data.items()))
                self.assertEqual(self.command('sync')[0], 1)
                self.assertFalse((self.home / '.ai-os').exists())
        directory = self.repo / 'local/skills/missing'
        directory.mkdir(parents=True)
        self.profile(local_skills=['missing'])
        self.assertEqual(self.command('sync')[0], 1)
        self.assertEqual(self.tree(), {})

    def test_overlay_source_symlinks_at_each_boundary_are_rejected(self):
        for kind in ('packs', 'skills'):
            source = self.personal_pack() if kind == 'packs' else self.personal_skill()
            key = 'local_' + kind
            name = source.name
            for target in (source, source.parent, self.repo / 'local', source / ('pack.json' if kind == 'packs' else 'SKILL.md')):
                with self.subTest(kind=kind, boundary=target.name):
                    self.profile(**{key: [name]})
                    moved = self.root / 'moved'
                    target.rename(moved)
                    target.symlink_to(moved, target_is_directory=moved.is_dir())
                    try:
                        self.assertEqual(self.command('sync')[0], 1)
                        self.assertFalse((self.home / '.ai-os').exists())
                    finally:
                        target.unlink()
                        moved.rename(target)
            nested = source / 'link'
            nested.symlink_to(self.root / 'outside')
            self.assertEqual(self.command('sync')[0], 1)
            nested.unlink()

    def test_external_personal_skill_symlink_never_probed_or_owned(self):
        self.personal_skill()
        self.profile('all', local_skills=['personal-notes'])
        links = []
        for layout in engine.RUNTIME_LAYOUTS.values():
            link = self.home / layout['skills_dir'] / 'personal-notes'
            link.parent.mkdir(parents=True)
            try:
                link.symlink_to(self.root / 'external', target_is_directory=True)
            except OSError:
                self.skipTest('Máy không cho tạo symlink')
            links.append(link)
        original = Path.stat

        def guard(path, *args, **kwargs):
            if kwargs.get('follow_symlinks', True):
                self.assertFalse(any(path == link or link in path.parents for link in links))
            return original(path, *args, **kwargs)

        with patch.object(Path, 'stat', guard):
            self.ok('sync', '--dry-run')
            self.ok('sync', '--force')
            for runtime in engine.RUNTIME_LAYOUTS:
                state = self.state(runtime)
                self.assertEqual(state['skipped_skills']['personal-notes'], 'symlink')
                for key in ('managed_files', 'post_hashes'):
                    self.assertFalse(any('/personal-notes/' in p for p in state[key]))
            self.assertEqual(engine.canary(self.home, 'all'), [])
            self.ok('rollback', '--runtime', 'all')
        self.assertTrue(all(link.is_symlink() for link in links))

    def test_managed_personal_skill_replaced_by_link_rejects_force(self):
        self.personal_skill()
        self.profile(local_skills=['personal-notes'])
        self.ok('sync')
        root = self.home / '.claude/skills/personal-notes'
        moved = self.root / 'saved'
        root.rename(moved)
        try:
            root.symlink_to(moved, target_is_directory=True)
        except OSError:
            self.skipTest('Máy không cho tạo symlink')
        before = self.tree(moved)
        self.assertNotEqual(self.command('sync', '--force')[0], 0)
        self.assertTrue(root.is_symlink())
        self.assertEqual(self.tree(moved), before)

    def test_overlay_collision_in_user_skill_even_force_preserves_bytes(self):
        self.personal_skill()
        self.profile('all', local_skills=['personal-notes'])
        for layout in engine.RUNTIME_LAYOUTS.values():
            target = self.home / layout['skills_dir'] / 'personal-notes'
            target.mkdir(parents=True)
            (target / 'SKILL.md').write_bytes(b'User skill\n')
        self.ok('sync', '--force')
        for runtime, layout in engine.RUNTIME_LAYOUTS.items():
            target = self.home / layout['skills_dir'] / 'personal-notes'
            self.assertEqual((target / 'SKILL.md').read_bytes(), b'User skill\n')
            self.assertEqual(list(target.iterdir()), [target / 'SKILL.md'])
            self.assertEqual(self.state(runtime)['skipped_skills']['personal-notes'], 'collision')
        self.assertEqual(engine.canary(self.home, 'all'), [])
        self.ok('rollback', '--runtime', 'all')
        for layout in engine.RUNTIME_LAYOUTS.values():
            self.assertEqual((self.home / layout['skills_dir'] / 'personal-notes/SKILL.md').read_bytes(), b'User skill\n')

    def test_overlay_user_edits_block_entire_skill_and_rollback_even_outside_snapshot(self):
        source = self.personal_skill()
        self.profile('antigravity', local_skills=['personal-notes'])
        self.ok('sync')
        target = self.home / '.gemini/config/skills/personal-notes'
        original = (target / 'SKILL.md').read_bytes()
        (target / 'SKILL.md').write_bytes(b'User edit')
        (source / 'references/guide.md').write_text('Nguồn cập nhật', encoding='utf-8')
        self.ok('sync')
        self.assertEqual((target / 'references/guide.md').read_bytes(), b'T\xc3\xa0i li\xe1\xbb\x87u tham kh\xe1\xba\xa3o.\n')
        # Rollback metadata của lần bỏ qua giữ nguyên user edit; snapshot cài ban đầu bị chặn.
        self.ok('rollback')
        self.assertEqual(self.command('rollback')[0], 1)
        self.assertEqual((target / 'SKILL.md').read_bytes(), b'User edit')
        self.ok('sync', '--force')
        self.assertEqual((target / 'SKILL.md').read_bytes(), original)
        self.ok('doctor')
        (self.repo / 'core/safety-floor.md').write_text('Floor cập nhật', encoding='utf-8')
        self.ok('sync')
        (target / 'references/guide.md').write_bytes(b'Changed after unrelated sync')
        baseline = self.tree()
        self.assertEqual(self.command('rollback')[0], 1)
        self.assertEqual(self.tree(), baseline)

    def test_overlay_stale_cleanup_and_rollback_restore_previous_ownership(self):
        self.personal_pack()
        self.personal_skill()
        self.profile('antigravity', local_packs=['personal-memory'], local_skills=['personal-notes'])
        self.ok('sync')
        self.profile('antigravity')
        self.ok('sync')
        self.assertEqual(self.state('antigravity')['managed_local_skills'], [])
        self.assertFalse((self.home / '.gemini/config/skills/personal-notes').exists())
        self.assertFalse((self.home / '.gemini/ba-ai-os/local-packs/personal-memory').exists())
        self.ok('doctor')
        self.ok('rollback')
        self.assertEqual(self.state('antigravity')['managed_local_skills'], ['personal-notes'])
        self.assertTrue((self.home / '.gemini/config/skills/personal-notes/SKILL.md').is_file())
        self.assertEqual(engine.canary(self.home, 'antigravity'), [])
        self.ok('doctor')

    def test_removed_collision_drops_only_ownership_metadata(self):
        self.personal_skill()
        target = self.home / '.gemini/config/skills/personal-notes'
        target.mkdir(parents=True)
        (target / 'SKILL.md').write_bytes(b'User content')
        self.profile('antigravity', local_skills=['personal-notes'])
        self.ok('sync')
        self.profile('antigravity')
        self.ok('sync')
        self.assertEqual(self.state('antigravity')['managed_local_skills'], [])
        self.assertNotIn('personal-notes', self.state('antigravity')['skipped_skills'])
        self.ok('doctor')
        self.assertEqual((target / 'SKILL.md').read_bytes(), b'User content')

    def test_antigravity_skills_parent_symlink_skips_without_touching_target(self):
        self.personal_skill()
        self.profile('antigravity', local_skills=['personal-notes'])
        outside = self.root / 'outside'
        outside.mkdir()
        parent = self.home / '.gemini'
        parent.mkdir()
        (parent / 'config').symlink_to(outside, target_is_directory=True)
        self.ok('sync')
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(set(self.state('antigravity')['skipped_skills']), set(engine.CORE_SKILLS) | {'personal-notes'})
        self.assertEqual(engine.canary(self.home, 'antigravity'), [])
        self.ok('rollback')
        self.assertTrue((parent / 'config').is_symlink())

    def test_interrupted_antigravity_sync_recovers_overlay_and_preserves_claude(self):
        self.personal_skill()
        self.profile('both', local_skills=['personal-notes'])
        self.ok('sync', '--runtime', 'claude-code')
        baseline = self.tree(self.home / '.claude')
        state = (self.home / '.ai-os/managed-state.json').read_bytes()
        original_replace = os.replace
        failed = False

        def interrupt(source, target):
            nonlocal failed
            if Path(target) == self.home / '.ai-os/managed-state-antigravity.json' and not failed:
                failed = True
                raise OSError('Gián đoạn ghi state Antigravity')
            return original_replace(source, target)

        with patch('core.engine.os.replace', side_effect=interrupt):
            self.assertEqual(self.command('sync', '--runtime', 'antigravity')[0], 1)
        self.assertTrue(failed)
        self.assertFalse((self.home / '.gemini/ba-ai-os').exists())
        self.assertFalse((self.home / '.gemini/config/skills/personal-notes').exists())
        self.assertEqual(self.tree(self.home / '.claude'), baseline)
        self.assertEqual((self.home / '.ai-os/managed-state.json').read_bytes(), state)

    def test_both_continues_other_runtime_after_one_fails(self):
        self.profile('both')
        broken = self.repo / 'packs/tools/local-memory/adapters/claude-code.json'
        broken.write_text('{}')
        self.assertEqual(self.command('sync')[0], 1)
        self.assertFalse((self.home / '.claude').exists())
        self.assertEqual(engine.canary(self.home, 'antigravity'), [])
        self.ok('doctor', '--runtime', 'antigravity')

    def test_doctor_and_canary_both_inspect_other_runtime_after_invalid_state(self):
        self.profile('both')
        self.ok('sync')
        state = self.state()
        state['runtime'] = 'invalid'
        self.write_state(state)
        (self.home / '.gemini/ba-ai-os/safety-floor.md').unlink()
        failures = engine.canary(self.home, 'both')
        self.assertTrue(any('claude-code' in f for f in failures))
        self.assertTrue(any('antigravity' in f for f in failures))
        code, output = self.command('doctor')
        self.assertEqual(code, 1)
        self.assertIn('State không thuộc runtime', output)
        self.assertIn('.gemini/ba-ai-os/safety-floor.md', output)

    def test_installed_core_skill_commands_follow_runtime_without_changing_routing(self):
        self.profile('both')
        self.ok('sync')
        for name in engine.CORE_SKILLS:
            source = (self.repo / 'core/skills' / name / 'SKILL.md').read_bytes()
            claude = (self.home / '.claude/skills' / name / 'SKILL.md').read_bytes()
            antigravity = (self.home / '.gemini/config/skills' / name / 'SKILL.md').read_bytes()
            self.assertEqual(claude, source)
            self.assertEqual(antigravity, source.replace(b'~/.claude/ba-ai-os/', b'~/.gemini/ba-ai-os/'))
            self.assertEqual(antigravity.split(b'---', 2)[:2], source.split(b'---', 2)[:2])
            self.assertNotIn(b'~/.claude/ba-ai-os/', antigravity)

    def test_runtime_state_and_backup_cannot_claim_another_runtime(self):
        self.profile('both')
        self.ok('sync')
        original = self.state('antigravity')
        for mutation in ('hash', 'runtime', 'backup'):
            state = copy.deepcopy(original)
            if mutation == 'hash':
                rel = '.claude/ba-ai-os/safety-floor.md'
                state['managed_files'][rel] = engine.sha((self.home / rel).read_bytes())
            elif mutation == 'runtime':
                state['runtime'] = 'claude-code'
            else:
                state['last_backup_dir'] = self.state()['last_backup_dir']
            self.write_state(state, 'antigravity')
            baseline = self.tree()
            self.assertEqual(self.command('rollback', '--runtime', 'antigravity')[0], 1)
            self.assertEqual(self.tree(), baseline)
        self.write_state(original, 'antigravity')
        backup = self.home / original['last_backup_dir'] / 'snapshot.json'
        records = json.loads(backup.read_text())
        records['.claude/settings.json'] = {'existed': False}
        backup.write_bytes(engine.encoded(records))
        baseline = self.tree()
        self.assertEqual(self.command('rollback', '--runtime', 'antigravity')[0], 1)
        self.assertEqual(self.tree(), baseline)

    def test_unlisted_user_skill_and_invalid_local_ownership_are_rejected(self):
        self.profile('antigravity')
        self.ok('sync')
        target = self.home / '.gemini/config/skills/user-skill/SKILL.md'
        target.parent.mkdir()
        target.write_bytes(b'User content')
        original = self.state('antigravity')
        for ownership in (None, ['../user-skill'], [engine.CORE_SKILLS[0]], ['duplicate', 'duplicate']):
            state = copy.deepcopy(original)
            if ownership is None:
                state['managed_files']['.gemini/config/skills/user-skill/SKILL.md'] = engine.sha(target.read_bytes())
            else:
                state['managed_local_skills'] = ownership
            self.write_state(state, 'antigravity')
            for args in (('sync', '--force'), ('rollback',), ('doctor',)):
                self.assertEqual(self.command(*args)[0], 1)
            self.assertEqual(target.read_bytes(), b'User content')

    def test_init_runtime_upgrade_preserves_overlay_and_all_comments(self):
        path = self.profile('antigravity', packs=['local-memory'], local_packs=['personal-memory'], local_skills=['personal-notes'])
        path.write_text('# Cấu hình cá nhân\nruntime = "antigravity" # Runtime\nsync_mode = "copy"\n'
                        'enabled_packs = [\n  "local-memory" # Pack đã chọn\n] # Danh sách\n'
                        'local_packs = ["personal-memory"] # Pack riêng\nlocal_skills = ["personal-notes"] # Skill riêng\n', encoding='utf-8')
        before = path.read_text()
        self.ok('init', '--upgrade-profile')
        after = path.read_text()
        profile = tomllib.loads(after)
        self.assertEqual(profile['runtime'], 'antigravity')
        self.assertEqual(profile['local_packs'], ['personal-memory'])
        self.assertEqual(profile['local_skills'], ['personal-notes'])
        self.assertEqual(profile['enabled_packs'], engine.DEFAULTS)
        for comment in ('# Cấu hình cá nhân', '# Runtime', '# Pack đã chọn', '# Danh sách', '# Pack riêng', '# Skill riêng'):
            self.assertIn(comment, before)
            self.assertIn(comment, after)
        self.ok('init', '--upgrade-profile')
        self.assertEqual(path.read_text(), after)

    def test_upgrade_handles_inline_empty_literal_and_trailing_comma_arrays(self):
        for expression in ('[]', '["local-memory"]', "['local-memory',]", '[\n "local-memory", # Giữ comment\n]',
                           '[\n "local-memory" # Giữ comment\n ]', '["pack#with-comment"]'):
            path = self.profile()
            path.write_text('runtime="antigravity"\nsync_mode="copy"\n"enabled_packs" = ' + expression + ' # Cuối dòng\n')
            expected = tomllib.loads(path.read_text())['enabled_packs']
            self.ok('init', '--upgrade-profile')
            result = tomllib.loads(path.read_text())
            self.assertEqual(result['enabled_packs'], expected + [n for n in engine.DEFAULTS if n not in expected])
            self.assertIn('# Cuối dòng', path.read_text())
            if '# Giữ comment' in expression:
                self.assertIn('# Giữ comment', path.read_text())

    def test_init_defaults_and_runtime_override_with_runtimes_array(self):
        self.ok('init', '--runtime', 'antigravity')
        path = self.repo / 'local/profile.toml'
        profile = tomllib.loads(path.read_text())
        self.assertEqual(profile['runtime'], 'antigravity')
        self.assertEqual(profile['local_packs'], [])
        self.assertEqual(profile['local_skills'], [])
        path.write_text(path.read_text().replace('runtime = "antigravity"', 'runtimes = ["claude-code"] # Sélection'))
        self.ok('init', '--runtime', 'both')
        result = tomllib.loads(path.read_text())
        self.assertEqual(result['runtimes'], ['claude-code', 'antigravity'])
        self.assertIn('# Sélection', path.read_text())
        self.ok('sync')
        self.ok('doctor')

    def test_invalid_runtime_profile_is_rejected_without_home_writes(self):
        for selection in ([], ['unknown'], ['claude-code', 'claude-code'], [1]):
            path = self.profile()
            path.write_text(path.read_text().replace('runtime="claude-code"', 'runtimes=' + json.dumps(selection)))
            self.assertEqual(self.command('sync')[0], 1)
            self.assertEqual(self.tree(), {})

    def test_cli_rollback_without_profile_defaults_to_claude(self):
        self.profile('both')
        self.ok('sync')
        (self.repo / 'local/profile.toml').unlink()
        self.ok('rollback')
        self.assertFalse((self.home / '.claude/ba-ai-os').exists())
        self.assertEqual(engine.canary(self.home, 'antigravity'), [])

    def test_legacy_claude_state_is_accepted_by_canary_sync_and_rollback(self):
        self.profile()
        self.ok('sync')
        state = self.state()
        state['ba_ai_os_version'] = '1.1.0'
        for key in ('managed_local_skills', 'local_packs', 'agy_cli_version'):
            state.pop(key)
        self.write_state(state)
        self.assertEqual(engine.canary(self.home), [])
        self.ok('sync')
        self.ok('rollback')
        self.assertEqual(self.state(), state)
        self.ok('rollback')
        self.assertFalse((self.home / '.claude/ba-ai-os').exists())

    def test_setup_subprocess_runtime_flag_uses_only_isolated_home(self):
        for args in (('init', '--runtime', 'both'), ('sync', '--runtime', 'antigravity'), ('rollback', '--runtime', 'antigravity')):
            result = subprocess.run([sys.executable, '-B', str(ROOT / 'setup.py'), *args,
                                     '--repo', str(self.repo), '--home', str(self.home)],
                                    capture_output=True, text=True, env=dict(os.environ), timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.home / '.claude').exists())
        self.assertFalse((self.home / '.gemini/ba-ai-os').exists())

    def test_optional_agy_presence_and_absence_never_fail_claude_preflight(self):
        for executable in (None, '/synthetic/agy'):
            with patch('check_env.shutil.which', return_value=executable):
                result = check_env.check_environment(self.home)
            item = next(c for c in result['checks'] if c['name'] == 'agy')
            self.assertTrue(item['optional'])
            self.assertEqual(item['ok'], bool(executable))
            self.assertTrue(result['ok'])

    def test_agy_version_detection_handles_success_failure_timeout_and_absence(self):
        # Hàm thực được nạp riêng để không dùng mock của fixture runtime.
        import runpy
        detect = runpy.run_path(str(ROOT / 'check_env.py'))['agy_version']
        with patch('check_env.shutil.which', return_value=None):
            self.assertIsNone(detect())
        with patch('check_env.shutil.which', return_value='/synthetic/agy'):
            for error in (OSError('Unavailable'), subprocess.TimeoutExpired('agy', 15)):
                with patch('check_env.subprocess.run', side_effect=error):
                    self.assertIsNone(detect())
            for code, expected in ((0, 'synthetic-agy'), (1, None)):
                result = subprocess.CompletedProcess(['agy', '--version'], code, stdout=' synthetic-agy\n')
                with patch('check_env.subprocess.run', return_value=result) as run:
                    self.assertEqual(detect(), expected)
                    self.assertEqual(run.call_args.args[0], ['/synthetic/agy', '--version'])

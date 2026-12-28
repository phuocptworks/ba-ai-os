# SPDX-License-Identifier: MIT
"""Bảng điều khiển: kiểm kê, dự án, biểu tượng và máy chủ, chạy trong thư mục home giả."""
from http.client import HTTPConnection
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

from core import engine
from tests.helpers import ROOT, module

PACK = ROOT/'packs/tools/control-panel'
sys.path.insert(0, str(PACK))
import inventory  # noqa: E402
import launch  # noqa: E402
import launcher  # noqa: E402
import opener  # noqa: E402
import panel  # noqa: E402
import projects  # noqa: E402
import report  # noqa: E402
import tray  # noqa: E402
import window  # noqa: E402

CATALOG = json.loads((PACK/'catalog.json').read_text(encoding='utf-8'))
MEMORY = ROOT/'packs/tools/local-memory/local_memory.py'
CLEAN = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE', 'CODEX', 'ANTIGRAVITY', 'GEMINI', 'BA_', 'XDG_'))}


class Base(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.home = self.base/'home'; self.home.mkdir()
        # Dự án nằm trong thư mục tạm của máy, nên coi một nơi khác là thư mục tạm.
        for item in (patch.dict(os.environ, CLEAN, clear=True), patch.object(tempfile, 'tempdir', str(self.base/'tam'))):
            item.start(); self.addCleanup(item.stop)
        (self.base/'tam').mkdir()

    def install(self, runtime='all', packs=None):
        repo = self.base/'repo'
        if not repo.exists():
            repo.mkdir()
            shutil.copytree(ROOT/'core', repo/'core', ignore=shutil.ignore_patterns('__pycache__'))
            # Model 3 MB không cần cho kiểm kê.
            shutil.copytree(ROOT/'packs', repo/'packs', ignore=shutil.ignore_patterns('__pycache__', '*.bin', 'vendor'))
        (repo/'local').mkdir(exist_ok=True)
        (repo/'local/profile.toml').write_text(f'runtime = "{runtime}"\nenabled_packs = {json.dumps(packs or engine.DEFAULTS)}\nsync_mode = "copy"\nlocal_packs = []\nlocal_skills = []\n', encoding='utf-8')
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(engine, 'claude_version', return_value=None), \
                patch.object(engine, 'agy_version', return_value=None), patch.object(engine, 'codex_version', return_value=None):
            engine.sync(repo, self.home)
        return out.getvalue()

    def collect(self, **environ):
        return inventory.Inventory(self.home, environ).collect()

    def skill(self, folder, name, text='---\nname: x\ndescription: Mô tả\n---\n'):
        path = self.home/folder/name; path.mkdir(parents=True)
        (path/'SKILL.md').write_text(text, encoding='utf-8')
        return path

    def project(self, name='Dự án đặt lịch'):
        path = self.base/name; (path/'.ba-os/memory/facts').mkdir(parents=True)
        return path


class ContractTests(unittest.TestCase):
    def test_layouts_match_engine(self):
        self.assertEqual(set(inventory.AGENTS), set(engine.RUNTIME_LAYOUTS))
        for name, layout in engine.RUNTIME_LAYOUTS.items():
            mine = inventory.AGENTS[name]
            self.assertEqual((mine['base'], mine['skills'], mine['state']), (layout['base_dir'], layout['skills_dir'], layout['state_file']))
        self.assertEqual(launch.BASES, tuple(l['base_dir'] for l in engine.RUNTIME_LAYOUTS.values()))

    def test_catalog_matches_kit(self):
        self.assertEqual(set(CATALOG['skills']), {*engine.CORE_SKILLS, 'ba-habit-to-skill'})
        for name, packs in engine.SKILL_PACKS.items():
            self.assertEqual(CATALOG['skills'][name]['packs'], list(packs), name)
        self.assertEqual(set(CATALOG['packs']), {p.parent.name for p in (ROOT/'packs/tools').glob('*/pack.json')})
        for name, item in CATALOG['skills'].items():
            self.assertTrue(all(item[k].strip() for k in ('title', 'when', 'gives', 'sample', 'keywords')), name)

    def test_consent_notice_is_the_tools_own(self):
        habit = module('panel_habit', 'packs/tools/habit-to-skill/habit_scan.py')
        self.assertEqual(CATALOG['packs']['habit-to-skill']['notice'], habit.NOTICE)
        for name, keys in inventory.AGENT_ENV.items():
            self.assertLessEqual(set(keys), set(habit.AGENT_ENV[name]))

    def test_public_pack_does_not_name_company_tools(self):
        for path in PACK.rglob('*'):
            if path.is_file() and path.suffix in ('.py', '.js', '.json', '.html', '.md'):
                self.assertNotIn('plane-', path.read_text(encoding='utf-8').casefold(), path.name)

    def test_every_guided_skill_has_a_known_group(self):
        groups = {s.get('group') for s in CATALOG['skills'].values()}
        self.assertEqual(groups, {'Họp và chọn hướng', 'Viết tài liệu', 'Theo dõi công việc', 'Ghi nhớ'})

    def test_every_task_form_fills_its_own_sentence(self):
        for name, skill in CATALOG['skills'].items():
            fields = skill['form']['fields']
            self.assertEqual(sorted(set(re.findall(r'\{(\w+)\}', json.dumps(skill['form'], ensure_ascii=False)))), sorted(f['name'] for f in fields), name)
            for field in fields:
                self.assertTrue(field['label'] and (field.get('options') or field['hint'] and field['blank']), name)
                self.assertTrue(all(len(o) == 2 and o[0] for o in field.get('options', [])), name)
            self.assertTrue(skill['task'], name)

    def test_page_never_builds_html_from_text(self):
        code = (PACK/'ui/app.js').read_text(encoding='utf-8')
        for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'eval('):
            self.assertNotIn(word, code)


class InventoryTests(Base):
    def test_nothing_installed(self):
        data = self.collect()
        self.assertFalse(any(a['installed'] for a in data['agents']))
        self.assertEqual(data['attention'][0]['level'], 'error')
        self.assertEqual((data['skills'], data['tokens'], data['consent']), ([], [], []))

    def test_fresh_install_is_intact(self):
        output = self.install()
        self.assertIn('Mở bảng điều khiển', output)
        data = self.collect()
        for a in data['agents']:
            self.assertTrue(a['readable'])
            self.assertEqual(a['files']['ok'], a['files']['total'])
            self.assertEqual([p['name'] for p in a['packs']], engine.DEFAULTS)
        self.assertEqual(data['attention'], [])
        self.assertEqual({s['name'] for s in data['skills']}, set(engine.CORE_SKILLS))
        self.assertTrue(all(s['source'] == 'kit' and s['guide'] for s in data['skills']))
        self.assertEqual({p['condition'] for s in data['skills'] for p in s['places']}, {'ok'})

    def test_edited_missing_and_unmanaged(self):
        self.install('claude-code')
        base = self.home/'.claude'
        (base/'skills/ba-memory/SKILL.md').write_text('đã sửa', encoding='utf-8')
        (base/'ba-ai-os/safety-floor.md').unlink()
        (base/'ba-ai-os/packs/habit-to-skill').mkdir()
        data = self.collect(); agent = data['agents'][0]
        self.assertEqual(agent['files']['missing'], ['.claude/ba-ai-os/safety-floor.md'])
        self.assertEqual(agent['files']['modified'], ['.claude/skills/ba-memory/SKILL.md'])
        self.assertEqual(agent['unmanaged_packs'], ['habit-to-skill'])
        self.assertEqual([i['level'] for i in data['attention']], ['error', 'warn', 'info'])
        memory = next(s for s in data['skills'] if s['name'] == 'ba-memory')
        self.assertEqual((memory['places'][0]['condition'], memory['description']), ('modified', None))

    def accept(self, part, on=True):
        found = inventory.Inventory(self.home, {}); found.collect()
        server = types.SimpleNamespace(home=self.home, changed=found.changed, places={})
        return panel.accept(server, {'part': part, 'on': on})

    def test_own_edit_is_quiet_until_the_file_changes_again(self):
        self.install()
        edited = self.home/'.codex/ba-ai-os/safety-floor.md'
        edited.write_text('bản của tôi', encoding='utf-8')
        item = self.collect()['attention'][0]
        self.assertEqual((item['level'], item['accept'], item['files']), ('warn', 'codex/kit', ['.codex/ba-ai-os/safety-floor.md']))
        data = self.accept('codex/kit')
        files = next(a for a in data['agents'] if a['id'] == 'codex')['files']
        self.assertEqual((data['attention'], files['modified'], files['accepted']), ([], [], item['files']))
        self.assertEqual(files['ok']+1, files['total'])
        edited.write_text('sửa thêm lần nữa', encoding='utf-8')
        self.assertEqual([i['accept'] for i in self.collect()['attention']], ['codex/kit'])
        edited.write_text('bản của tôi', encoding='utf-8')
        self.assertEqual(self.collect()['attention'], [])
        self.assertEqual(len(self.accept('codex/kit', False)['attention']), 1)
        self.accept('codex/kit'); edited.unlink()
        self.assertEqual(self.collect()['attention'][0]['level'], 'error')

    def test_only_the_version_on_screen_is_accepted(self):
        self.install()
        edited = self.home/'.codex/ba-ai-os/safety-floor.md'
        edited.write_text('bản đang hiện', encoding='utf-8')
        found = inventory.Inventory(self.home, {}); found.collect()
        edited.write_text('bản đổi sau khi trang đã hiện', encoding='utf-8')
        data = panel.accept(types.SimpleNamespace(home=self.home, changed=found.changed, places={}), {'part': 'codex/kit', 'on': True})
        self.assertEqual(data['attention'][0]['accept'], 'codex/kit')

    def test_accept_refuses_what_is_not_on_the_list(self):
        self.install()
        for part in ('codex/kit', '../x', 'codex'):
            with self.assertRaises(panel.Refused):
                self.accept(part)
        (self.home/'.codex/ba-ai-os/safety-floor.md').write_text('x', encoding='utf-8')
        record = self.home/inventory.ACCEPTED; record.parent.mkdir(parents=True, exist_ok=True)
        for broken in ('{', '[]', '{"files": [1]}', '{"files": {".codex/ba-ai-os/safety-floor.md": 5}}'):
            record.write_text(broken, encoding='utf-8')
            self.assertEqual(len(self.collect()['attention']), 1)
        self.assertEqual(self.accept('codex/kit')['attention'], [])

    @unittest.skipIf(os.name == 'nt', 'symlink cần quyền trên Windows')
    def test_accepted_link_is_not_followed(self):
        self.install()
        secret = self.base/'bi-mat'; secret.write_text('token', encoding='utf-8')
        edited = self.home/'.codex/ba-ai-os/safety-floor.md'; edited.unlink(); edited.symlink_to(secret)
        self.assertEqual(self.accept('codex/kit')['attention'], [])
        self.assertIn('link:'+str(secret), (self.home/inventory.ACCEPTED).read_text(encoding='utf-8'))
        edited.unlink(); edited.symlink_to(self.base/'noi-khac')
        self.assertEqual(len(self.collect()['attention']), 1)

    def test_skill_kept_because_of_an_accepted_edit_is_only_a_note(self):
        self.install()
        name = engine.CORE_SKILLS[0]
        (self.home/'.claude/skills'/name/'SKILL.md').write_text('bản của tôi', encoding='utf-8')
        self.edit_state(lambda state: state.update(skipped_skills={name: 'user_edit'}))
        self.assertEqual({i['level'] for i in self.collect()['attention']}, {'warn'})
        self.assertEqual({i['level'] for i in self.accept('claude-code/kit')['attention']}, {'info'})

    def test_unreadable_state_is_never_green(self):
        self.install('claude-code')
        for text in ('{hỏng', '[]', '{"managed_files": []}', '{"ba_ai_os_version": "1", "enabled_packs": [], "managed_files": {}}', '{"managed_files": {"../ngoai": "x", "/etc/passwd": "y"}}'):
            (self.home/'.ai-os/managed-state.json').write_text(text, encoding='utf-8')
            data = self.collect(); agent = data['agents'][0]
            self.assertTrue(agent['installed'])
            self.assertFalse(agent['readable'], text)
            self.assertEqual(data['attention'][0]['level'], 'error', text)

    def edit_state(self, change):
        path = self.home/'.ai-os/managed-state.json'
        state = json.loads(path.read_text(encoding='utf-8')); change(state)
        path.write_text(json.dumps(state), encoding='utf-8')

    def test_linked_parent_and_pipe_are_not_read(self):
        self.install('claude-code')
        memory = self.home/'.claude/skills/ba-memory/SKILL.md'; memory.unlink()
        if hasattr(os, 'mkfifo'):
            os.mkfifo(memory)
        packs = self.home/'.claude/ba-ai-os/packs'; packs.rename(self.home/'noi-khac'); os.symlink(self.home/'noi-khac', packs)
        files = self.collect()['agents'][0]['files']
        self.assertTrue(files['unknown'] and all('/packs/' in f for f in files['unknown']))
        self.assertIn('.claude/skills/ba-memory/SKILL.md', files['modified'] + files['missing'])

    def test_consent_record_follows_the_tools_rules(self):
        shutil.copytree(ROOT/'packs/tools/habit-to-skill', self.home/'.codex/ba-ai-os/packs/habit-to-skill')
        folder = self.home/'.ai-os/habit-to-skill/codex'; folder.mkdir(parents=True)
        for text in ('{"consent": true}', '{"consent": true, "agent": "codex", "decisions": []}'):
            (folder/'state.json').write_text(text, encoding='utf-8')
            data = self.collect()
            self.assertEqual((data['consent'][0]['readable'], data['consent'][0]['on']), (False, False))
            self.assertIn('quyền đọc lịch sử', ' '.join(i['text'] for i in data['attention']))

    def test_lost_record_beside_another_agent(self):
        self.install()
        (self.home/'.ai-os/managed-state.json').unlink()
        data = self.collect()
        self.assertTrue(data['agents'][0]['orphan'])
        self.assertIn('mất sổ', data['attention'][0]['text'])

    def test_record_cannot_point_outside_the_kit(self):
        self.install('claude-code')
        token = self.home/'.kin/token'; token.parent.mkdir(); token.write_text('BI-MAT', encoding='utf-8')
        self.edit_state(lambda s: s['managed_files'].update({'.kin/token': 'x'}))
        self.company([{'label': 'Token', 'path': '~/.kin/token'}])
        (self.home/'.claude/skills/tro-token').mkdir()
        os.symlink(token, self.home/'.claude/skills/tro-token/SKILL.md')
        opened = []; real = io.open; reader = Path.read_bytes
        def spy(path, *args, **kw):
            opened.append(os.path.realpath(path)); return real(path, *args, **kw)
        def spy_bytes(path):
            opened.append(os.path.realpath(path)); return reader(path)
        with patch('builtins.open', spy), patch.object(io, 'open', spy), patch.object(Path, 'read_bytes', spy_bytes):
            data = self.collect()
        self.assertTrue(opened)
        self.assertNotIn(str(token), opened)
        self.assertEqual(data['agents'][0]['files']['unknown'], ['.kin/token'])

    def test_wrong_types_do_not_break_the_page(self):
        self.install('claude-code')
        self.edit_state(lambda s: s.update(skipped_skills={'ba-memory': ['x']}, last_backup_dir=5))
        self.company(5)
        self.assertEqual(self.collect()['tokens'], [])
        self.company([{'path': '~/a', 'used_by': 3}])
        self.assertEqual(self.collect()['tokens'][0]['used_by'], [])
        (self.home/'.claude/ba-ai-os-company/presets/panel.json').write_text('{hỏng', encoding='utf-8')
        self.assertIn('panel.json', ' '.join(i['text'] for i in self.collect()['attention']))
        with patch.object(inventory, 'HERE', self.base/'khong-co'):
            data = self.collect()
        self.assertTrue(data['skills'])
        self.assertIn('danh mục', ' '.join(i['text'] for i in data['attention']))

    @unittest.skipUnless(os.name == 'posix' and os.getuid(), 'quyền file kiểu POSIX')
    def test_inaccessible_folders_stay_on_their_own_row(self):
        self.install('claude-code')
        locked = self.skill('.claude/skills', 'khoa')
        kit = self.home/'.claude/skills/ba-memory/SKILL.md'
        hidden = self.skill('kin', 'xa'); os.symlink(hidden, self.home/'.claude/skills/tro-toi')
        for path in (locked, kit, hidden.parent):
            path.chmod(0); self.addCleanup(path.chmod, 0o700)
        found = {s['name']: s['places'][0]['condition'] for s in self.collect()['skills']}
        self.assertEqual([found[n] for n in ('khoa', 'ba-memory', 'tro-toi')], ['unknown']*3)
        self.assertEqual(found['ba-weekly-status'], 'ok')

    def test_source_comes_from_records_not_from_the_name(self):
        self.install('claude-code')
        self.skill('.claude/skills', 'ba-tu-viet')
        self.skill('.claude/skills', 'viec-lap-lai')
        target = self.skill('kho', 'lien-ket')
        os.symlink(target, self.home/'.claude/skills/lien-ket')
        os.symlink(self.home/'khong-co', self.home/'.claude/skills/hong')
        installed = self.home/'.ai-os/user-skills/.installed'; installed.mkdir(parents=True)
        (installed/'viec-lap-lai.json').write_text('{}', encoding='utf-8')
        found = {s['name']: s for s in self.collect()['skills']}
        self.assertEqual({n: found[n]['source'] for n in ('ba-tu-viet', 'viec-lap-lai', 'lien-ket', 'hong')},
                         {'ba-tu-viet': 'external', 'viec-lap-lai': 'habit', 'lien-ket': 'external', 'hong': 'external'})
        self.assertIsNone(found['ba-tu-viet']['guide'])
        self.assertEqual(found['lien-ket']['places'][0]['link'], '~/kho/lien-ket')
        self.assertEqual((found['hong']['places'][0]['condition'], found['hong']['description']), ('broken', None))

    def test_shared_folder_lists_both_agents(self):
        self.skill('.agents/skills', 'chung')
        self.assertEqual(self.collect()['skills'][0]['places'][0]['agents'], ['Antigravity', 'Codex'])

    def test_frontmatter_forms(self):
        cases = {'---\nname: a\ndescription: "Một dòng: có \\"nháy\\""\n---\n': 'Một dòng: có "nháy"',
                 '---\ndescription: >-\n  Dòng một\n  dòng hai\nlicense: MIT\n---\n': 'Dòng một dòng hai',
                 "---\r\ndescription: 'Kiểu Windows'\r\n---\r\n": 'Kiểu Windows',
                 '---\nname: a\n---\n': None, 'không có phần đầu': None, '---\ndescription: chưa đóng\n': None, '': None}
        for text, expected in cases.items():
            self.assertEqual(inventory.frontmatter(text).get('description'), expected, text)

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'cần ống dẫn')
    def test_special_file_does_not_hang(self):
        path = self.home/'.claude/skills/ong-dan'; path.mkdir(parents=True)
        os.mkfifo(path/'SKILL.md')
        self.assertIsNone(inventory.head(path/'SKILL.md'))

    def company(self, tokens):
        folder = self.home/'.claude/ba-ai-os-company/presets'; folder.mkdir(parents=True, exist_ok=True)
        (folder/'panel.json').write_text(json.dumps({'schema': 1, 'tokens': tokens}), encoding='utf-8')

    def test_token_is_never_opened(self):
        token = self.home/'.kin/token'; token.parent.mkdir()
        token.write_text('BI-MAT-TUYET-DOI', encoding='utf-8'); token.chmod(0o600)
        self.company([{'label': 'Token', 'path': '~/.kin/token', 'used_by': ['x']}, {'path': '~/../ngoai'}, {'path': '/etc/passwd'}, 'sai kiểu'])
        opened = []
        real = open
        def spy(path, *args, **kw):
            opened.append(str(path)); return real(path, *args, **kw)
        with patch('builtins.open', spy), patch.object(io, 'open', spy):
            data = self.collect()
        self.assertEqual(len(data['tokens']), 1)
        self.assertTrue(data['tokens'][0]['exists'])
        self.assertNotIn(str(token), opened)
        self.assertNotIn('BI-MAT', json.dumps(data))

    @unittest.skipUnless(os.name == 'posix', 'quyền file kiểu POSIX')
    def test_token_warnings(self):
        token = self.home/'OneDrive/token'; token.parent.mkdir()
        token.write_text('', encoding='utf-8'); token.chmod(0o644)
        (self.home/'OneDrive/token.txt').write_text('x', encoding='utf-8')
        self.company([{'label': 'Token', 'path': '~/OneDrive/token'}])
        item = self.collect()['tokens'][0]
        self.assertEqual((item['permission'], item['empty'], len(item['warnings'])), ('open', True, 4))

    def test_consent_state_and_blocked_agent(self):
        for base in ('.claude', '.codex'):
            shutil.copytree(ROOT/'packs/tools/habit-to-skill', self.home/base/'ba-ai-os/packs/habit-to-skill')
        folder = self.home/'.ai-os/habit-to-skill/codex'; folder.mkdir(parents=True)
        (folder/'state.json').write_text('{hỏng', encoding='utf-8')
        found = {c['agent']: c for c in self.collect(CLAUDECODE='1')['consent']}
        self.assertEqual(set(found), {'claude-code', 'codex'})
        self.assertIsNone(found['claude-code']['blocked'])
        self.assertTrue(found['codex']['blocked'])
        self.assertEqual((found['codex']['on'], found['codex']['readable']), (False, False))


class ProjectTests(Base):
    def cli(self, project, *args, **env):
        return subprocess.run([sys.executable, '-B', str(MEMORY), str(project), *args], capture_output=True, encoding='utf-8',
                              env=dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), TMPDIR=str(self.base/'tam'), **env))

    def test_memory_use_registers_once(self):
        path = self.base/'Dự án "lạ" & dấu'; path.mkdir()
        self.assertEqual(self.cli(path, 'init').returncode, 0)
        self.assertEqual(self.cli(path, 'add', '--text', 'Một điều', '--source', 'ADR').returncode, 0)
        found = projects.Projects(self.home).list()
        self.assertEqual([(p['name'], p['facts'], p['state']) for p in found], [(path.name, 1, 'ok')])
        self.assertEqual(len(list((self.home/'.ai-os/local-memory/projects').iterdir())), 1)

    def test_temporary_and_internal_projects_are_not_listed(self):
        for path in (self.base/'tam/nhap', self.home/'.ai-os/noi-bo'):
            path.mkdir(parents=True)
            self.assertEqual(self.cli(path, 'init').returncode, 0)
            self.assertEqual(self.cli(path, 'add', '--text', 'x', '--source', 'y').returncode, 0)
        self.assertEqual(projects.Projects(self.home).list(), [])

    def test_registry_failure_does_not_break_memory(self):
        folder = self.home/'.ai-os/local-memory'; folder.mkdir(parents=True)
        (folder/'projects').write_text('không phải thư mục', encoding='utf-8')
        path = self.base/'du-an'; path.mkdir()
        self.assertEqual(self.cli(path, 'init').returncode, 0)

    def test_index_seeds_the_list(self):
        path = self.base/'cu'; path.mkdir()
        self.cli(path, 'add', '--text', 'x', '--source', 'y')
        shutil.rmtree(self.home/'.ai-os/local-memory/projects')
        self.assertEqual([p['name'] for p in projects.Projects(self.home).list()], ['cu'])

    def test_add_forms(self):
        path = self.project(); registry = projects.Projects(self.home)
        for text in (str(path), f'"{path}"', f'  {path}/  ', str(path/'.ba-os')):
            registry.add(text)
        self.assertEqual(len(registry.list()), 1)
        inside = self.home/'nha'; (inside/'.ba-os').mkdir(parents=True)
        registry.add('~/nha')
        self.assertEqual(len(registry.list()), 2)
        for bad in (None, 5, '', ' "" ', 'tuong/doi', str(self.base/'khong-co'), str(self.base), 'a\x00b'):
            with self.assertRaises(projects.ProjectError):
                registry.add(bad)

    def test_hide_survives_later_use(self):
        path = self.project(); registry = projects.Projects(self.home)
        key = registry.add(str(path)); registry.hide(key)
        os.utime(registry.folder/(key+'.json'), (1, 1))
        self.assertEqual(self.cli(path, 'add', '--text', 'x', '--source', 'y').returncode, 0)
        self.assertEqual(registry.list(), [])
        self.assertTrue(path.is_dir())
        registry.add(str(path))
        self.assertEqual(len(registry.list()), 1)

    @unittest.skipUnless(os.name == 'posix' and os.getuid(), 'quyền file kiểu POSIX')
    def test_inaccessible_project_can_still_be_hidden(self):
        outer = self.base/'khoa'; path = outer/'du-an'; (path/'.ba-os').mkdir(parents=True)
        registry = projects.Projects(self.home); key = registry.add(str(path)); registry.add(str(self.project()))
        outer.chmod(0); self.addCleanup(outer.chmod, 0o700)
        self.assertEqual({p['state'] for p in registry.list()}, {'ok', 'unreadable'})
        with self.assertRaises(projects.ProjectError):
            registry.path(key)
        registry.hide(key)
        self.assertEqual(len(registry.list()), 1)

    def test_quotes_in_folder_name(self):
        path = self.project("Dự án 'A'"); registry = projects.Projects(self.home)
        for text in (str(path), f'"{path}"', f"'{path}'"):
            registry.add(text)
        self.assertEqual(len(registry.list()), 1)

    def test_no_home_folder_does_not_break_memory(self):
        with patch.object(sys, 'path', [str(MEMORY.parent), *sys.path]):
            record = module('panel_memory_projects', 'packs/tools/local-memory/memory_projects.py').record
        path = self.project()
        with patch.object(Path, 'home', side_effect=RuntimeError):
            record(type('Memory', (), {'project_root': path, 'root': path/'.ba-os'}))

    def test_damaged_entry_is_repaired_by_next_use(self):
        path = self.project(); registry = projects.Projects(self.home); key = registry.add(str(path))
        (registry.folder/(key+'.json')).write_text('{hỏng', encoding='utf-8')
        self.assertEqual((registry.list(), registry.damaged), ([], 1))
        self.cli(path, 'add', '--text', 'x', '--source', 'y')
        self.assertEqual((len(registry.list()), registry.damaged), (1, 0))

    def test_moved_folder_stays_visible(self):
        path = self.project(); registry = projects.Projects(self.home); key = registry.add(str(path))
        path.rename(self.base/'ten-moi')
        self.assertEqual(registry.list()[0]['state'], 'missing')
        with self.assertRaises(projects.ProjectError):
            registry.path(key)

    def test_damaged_registry_entries_are_skipped(self):
        registry = projects.Projects(self.home); registry.folder.mkdir(parents=True)
        for name, text in (('a'*16, '{hỏng'), ('b'*16, '{"path": 5}'), ('c'*16, '{"path": "tuong/doi"}'), ('../x', '{}')):
            (registry.folder/(Path(name).name+'.json')).write_text(text, encoding='utf-8')
        self.assertEqual(registry.list(), [])


class LauncherTests(Base):
    def test_linux_create_repeat_remove(self):
        made = launcher.create(self.home, 'linux')
        entry = self.home/'.local/share/applications/ba-control-panel.desktop'
        self.assertEqual(made['files'], [str(entry)])
        self.assertIn('/.ai-os/panel/launch.py', entry.read_text(encoding='utf-8'))
        self.assertTrue(launcher.create(self.home, 'linux')['created'])
        self.assertFalse(launcher.remove(self.home, 'linux')['created'])
        self.assertFalse(entry.exists())
        self.assertEqual(list((self.home/'.ai-os/panel').iterdir()), [])

    def test_foreign_icon_is_kept(self):
        entry = self.home/'.local/share/applications/ba-control-panel.desktop'; entry.parent.mkdir(parents=True)
        entry.write_text('của người dùng', encoding='utf-8')
        with self.assertRaises(launcher.LauncherError):
            launcher.create(self.home, 'linux')
        self.assertEqual(entry.read_text(encoding='utf-8'), 'của người dùng')

    def test_damaged_record_does_not_strand_the_icon(self):
        for change in (lambda p: p.write_text('{hỏng', encoding='utf-8'), lambda p: p.unlink()):
            launcher.create(self.home, 'linux')
            change(self.home/'.ai-os/panel/launcher.json')
            self.assertTrue(launcher.status(self.home, 'linux')['created'])
            launcher.create(self.home, 'linux')
            change(self.home/'.ai-os/panel/launcher.json')
            launcher.remove(self.home, 'linux')
            self.assertFalse((self.home/'.local/share/applications/ba-control-panel.desktop').exists())

    def test_replaced_icon_belongs_to_the_user(self):
        entry = Path(launcher.create(self.home, 'linux')['files'][0])
        entry.write_text('của người dùng', encoding='utf-8')
        with self.assertRaises(launcher.LauncherError):
            launcher.create(self.home, 'linux')
        launcher.remove(self.home, 'linux')
        self.assertEqual(entry.read_text(encoding='utf-8'), 'của người dùng')

    def test_links_are_not_followed(self):
        entry = Path(launcher.create(self.home, 'linux')['files'][0])
        other = self.home/'khac.desktop'; entry.rename(other); os.symlink(other, entry); before = other.read_bytes()
        with self.assertRaises(launcher.LauncherError):
            launcher.create(self.home, 'linux')
        self.assertEqual(other.read_bytes(), before)
        entry.unlink(); root = self.home/'.ai-os/panel'; root.rename(self.home/'that'); os.symlink(self.home/'that', root)
        with self.assertRaises(launcher.LauncherError):
            launcher.remove(self.home, 'linux')
        self.assertTrue((self.home/'that/launch.py').exists())

    def test_awkward_home_keeps_ownership(self):
        home = self.base/'nhà a "b" $c 50%'; home.mkdir()
        launcher.create(home, 'linux')
        (home/'.ai-os/panel/launcher.json').unlink()
        self.assertTrue(launcher.status(home, 'linux')['created'])

    def test_windows_icon_is_recognised_without_record(self):
        icon = self.home/'x.lnk'
        icon.write_bytes(b'L\0' + f'-B "{self.home/".ai-os/panel/launch.py"}"'.encode('utf-16-le'))
        self.assertTrue(launcher.own(self.home, icon))
        icon.write_bytes('chương trình khác'.encode('utf-16-le'))
        self.assertFalse(launcher.own(self.home, icon))

    def test_windows_old_python_is_not_chosen(self):
        calls = []
        def writer(path, *args):
            calls.append(args); path.write_text('lnk', encoding='utf-8')
        self.windows(writer, suitable=False)
        self.assertNotIn('pyw.exe', calls[0][0])
        self.assertTrue(calls[0][1].startswith('-B "'))

    def test_remove_ignores_tampered_record(self):
        precious = self.home/'quan-trong.txt'; precious.write_text('x', encoding='utf-8')
        folder = self.home/'.ai-os/panel'; folder.mkdir(parents=True)
        (folder/'launcher.json').write_text(json.dumps({'files': [str(precious), 5, 'tuong/doi']}), encoding='utf-8')
        launcher.remove(self.home, 'linux')
        self.assertTrue(precious.exists())

    def tray_on(self, platform='linux'):
        with patch.object(launcher, 'tray_program', return_value=('/usr/bin/python3', '')), patch.object(launcher.subprocess, 'Popen') as started:
            return launcher.tray_on(self.home, platform), started

    def test_tray_on_and_off(self):
        entry = self.home/'.config/autostart/ba-control-panel-tray.desktop'
        with patch.dict(os.environ, CLAUDECODE='1'):
            made, started = self.tray_on()
        self.assertTrue(made['tray'])
        self.assertFalse(made['created'])
        self.assertIn('launch.py" tray\n', entry.read_text(encoding='utf-8'))
        self.assertEqual(started.call_args[0][0][-1], 'tray')
        self.assertNotIn('CLAUDECODE', started.call_args[1]['env'])
        self.assertFalse(launcher.tray_off(self.home, 'linux')['tray'])
        self.assertFalse(entry.exists())

    def test_tray_keeps_foreign_autostart_entry(self):
        entry = self.home/'.config/autostart/ba-control-panel-tray.desktop'; entry.parent.mkdir(parents=True)
        entry.write_text('của người dùng', encoding='utf-8')
        with self.assertRaises(launcher.LauncherError):
            self.tray_on()
        launcher.tray_off(self.home, 'linux')
        self.assertEqual(entry.read_text(encoding='utf-8'), 'của người dùng')

    def test_removing_the_icon_keeps_the_tray_working(self):
        self.tray_on(); launcher.create(self.home, 'linux')
        launcher.remove(self.home, 'linux')
        self.assertTrue((self.home/'.ai-os/panel/launch.py').exists())
        self.assertTrue(launcher.tray_wanted(self.home, 'linux'))

    def test_tray_without_library_is_explained(self):
        with patch.object(launcher, 'tray_program', return_value=None), self.assertRaisesRegex(launcher.LauncherError, 'thư viện'):
            launcher.tray_on(self.home, 'linux')

    def test_windows_tray_shortcut(self):
        calls = []
        def writer(path, *args):
            calls.append((path.parent.name, *args)); path.write_bytes(args[1].encode('utf-16-le'))
        with patch.object(launcher.subprocess, 'Popen') as started:
            made = self.windows(writer, action='tray_on')
        self.assertTrue(made['tray'])
        self.assertEqual(calls[0][0], 'Startup')
        self.assertTrue(calls[0][2].endswith('launch.py" tray'))
        self.assertEqual(started.call_args[0][0][:3], ['C:\\Windows\\pyw.exe', '-3', '-B'])

    def test_dock_pin_changes_only_our_entry(self):
        sent = []
        def run(command, **kw):
            if command[1] == 'set':
                sent.append(command[-1])
            return subprocess.CompletedProcess(command, 0, stdout=current)
        with patch.dict(os.environ, XDG_CURRENT_DESKTOP='ubuntu:GNOME'), patch.object(launcher.shutil, 'which', return_value='gsettings'), \
                patch.object(launcher.subprocess, 'run', run):
            for current, change, expected in (("['a.desktop']", 'add', "['a.desktop', 'ba-control-panel.desktop']"), ('@as []', 'add', "['ba-control-panel.desktop']"),
                                              ("['ba-control-panel.desktop', 'b.desktop']", 'remove', "['b.desktop']"),
                                              ("['ba-control-panel.desktop']", 'add', None), ("['b.desktop']", 'remove', None), ('hỏng', 'add', None)):
                sent.clear(); launcher.favorites(change)
                self.assertEqual(sent, [expected] if expected else [], (current, change))

    def test_icon_made_from_a_checkout_opens_that_checkout(self):
        launcher.create(self.home, 'linux')
        stable = self.home/'.ai-os/panel'
        with patch.object(launch, 'HOME', str(self.home)), patch.object(launch, 'HERE', str(stable)):
            self.assertEqual(launch.find(), str(PACK))
            self.install('codex')
            self.assertIn('.codex', launch.find())

    def test_app_window_only_with_the_default_browser(self):
        for name, expected in (('com.microsoft.Edge.desktop', '/bin/microsoft-edge'), ('google-chrome.desktop\n', '/bin/google-chrome'), ('firefox_firefox.desktop', None), ('', None)):
            with patch.object(window.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, stdout=name)), \
                    patch.object(window.shutil, 'which', lambda n: '/bin/'+n):
                self.assertEqual(window.app_browser('linux'), expected)

    def test_desktop_entry_quoting(self):
        script = Path('/nhà/a b/50% "x" $HOME/launch.py')
        line = next(l for l in launcher.desktop_entry(self.home, script, 'i').splitlines() if l.startswith('Exec='))
        self.assertIn('50%% \\\\"x\\\\" \\\\$HOME', line)

    def windows(self, writer, real=None, suitable=True, action='create'):
        folders = {'B4BFCC3A-DB2C-424C-B029-7FE99A87C641': self.home/'Desktop', 'A77F5D77-2E2B-44C3-A6A2-ABA601054A51': self.home/'Programs',
                   'B97D20BB-F46A-4C97-BA10-5E3608430854': self.home/'Startup'}
        for folder in folders.values():
            folder.mkdir(exist_ok=True)
        with patch.object(launcher, 'known_folder', folders.get), patch.object(launcher, 'write_shortcut', writer), \
                patch.object(launcher.shutil, 'which', return_value='C:\\Windows\\pyw.exe'), \
                patch.object(launcher, 'suitable', return_value=suitable), \
                patch.object(launcher.os.path, 'realpath', real or (lambda p: str(p))):
            launcher.tray_program.cache_clear(); self.addCleanup(launcher.tray_program.cache_clear)
            return getattr(launcher, action)(self.home, 'win32')

    def test_windows_plan(self):
        calls = []
        def writer(path, *args):
            calls.append((path.parent.name, *args)); path.write_text('lnk', encoding='utf-8')
        made = self.windows(writer)
        self.assertEqual([c[0] for c in calls], ['Desktop', 'Programs'])
        self.assertEqual(calls[0][1], 'C:\\Windows\\pyw.exe')
        self.assertTrue(calls[0][2].startswith('-3 -B "'))
        self.assertIsNone(made['partial'])

    def test_windows_blocked_or_redirected(self):
        def denied(path, *args):
            raise OSError('Windows từ chối')
        with self.assertRaisesRegex(launcher.LauncherError, 'Mở bảng điều khiển'):
            self.windows(denied)
        def writer(path, *args):
            path.write_text('lnk', encoding='utf-8')
        made = self.windows(writer, lambda p: 'C:\\Users\\a\\AppData\\Local\\Packages\\Claude\\LocalCache\\x.lnk' if 'Programs' in str(p) else str(p))
        self.assertEqual([Path(f).parent.name for f in made['files']], ['Desktop'])
        self.assertIn('vùng riêng', made['partial'])

    def test_mac_is_reported_as_unsupported(self):
        self.assertFalse(launcher.status(self.home, 'darwin')['supported'])
        with self.assertRaises(launcher.LauncherError):
            launcher.create(self.home, 'darwin')

    def test_version_order_and_help_page_address(self):
        found = []
        for text in ('1.0-beta.2', '1.0.0', '1.0.1', '1.10'):
            (self.base/'pack.json').write_text(json.dumps({'version': text}), encoding='utf-8')
            found.append(launch.version(str(self.base)))
        self.assertEqual(found, sorted(found))
        odd = self.base/'nhà #1 50%'; odd.mkdir()
        with patch.object(launch, 'HERE', str(odd)), patch.object(launch.webbrowser, 'open', side_effect=launch.webbrowser.Error) as opened:
            launch.explain('lỗi')
        self.assertIn('%231%2050%25', opened.call_args[0][0])

    def test_locked_file_is_retried(self):
        real = os.replace; calls = []
        def busy(*args):
            calls.append(args)
            if len(calls) < 3:
                raise PermissionError
            real(*args)
        with patch.object(launcher.os, 'replace', busy):
            launcher.write(self.base/'a', b'x')
        self.assertEqual((self.base/'a').read_bytes(), b'x')

    def test_launch_picks_newest_copy_and_explains_failure(self):
        for base, version in (('.claude', '1.0.0'), ('.codex', '1.10.0'), ('.gemini', '1.9.0')):
            folder = self.home/base/'ba-ai-os/packs/control-panel'; folder.mkdir(parents=True)
            (folder/'pack.json').write_text(json.dumps({'version': version}), encoding='utf-8')
            for part in launch.PARTS:
                (folder/part).parent.mkdir(exist_ok=True); (folder/part).write_text('x', encoding='utf-8')
            (folder/'panel.py').write_text('import sys; print("chạy", sys.argv)\nsys.exit(0)', encoding='utf-8')
        stable = self.home/'.ai-os/panel'; stable.mkdir(parents=True)
        shutil.copy(PACK/'launch.py', stable)
        with patch.object(launch, 'HOME', str(self.home)), patch.object(launch, 'HERE', str(stable)), patch.object(launch.webbrowser, 'open') as opened:
            self.assertIn('.codex', launch.find())
            (self.home/'.codex/ba-ai-os/packs/control-panel/inventory.py').unlink()
            self.assertIn('.gemini', launch.find())
            for base in ('.claude', '.codex', '.gemini'):
                shutil.rmtree(self.home/base)
            self.assertEqual(launch.main(), 1)
        self.assertTrue(opened.called)
        self.assertIn('Mở', (stable/'khong-mo-duoc.html').read_text(encoding='utf-8'))


    def test_login_start_never_opens_an_error_page(self):
        folder = self.home/'.claude/ba-ai-os/packs/control-panel'; folder.mkdir(parents=True)
        stable = self.home/'.ai-os/panel'; stable.mkdir(parents=True)
        for part in ('pack.json', *launch.PARTS):
            (folder/part).parent.mkdir(exist_ok=True); (folder/part).write_text('{"version": "1.0.0"}', encoding='utf-8')
        with patch.object(launch, 'HOME', str(self.home)), patch.object(launch, 'HERE', str(stable)), \
                patch.object(launch.webbrowser, 'open') as opened, patch.object(sys, 'argv', ['launch.py', 'tray']):
            for code in ('raise SystemExit(3)', 'raise RuntimeError'):
                (folder/'tray.py').write_text(code, encoding='utf-8'); sys.argv = ['launch.py', 'tray']
                self.assertTrue(launch.main())
                self.assertTrue((stable/'panel.log').read_text(encoding='utf-8'))
        self.assertFalse(opened.called); self.assertFalse((stable/'khong-mo-duoc.html').exists())

    @unittest.skipIf(os.name == 'nt', 'Quyền sở hữu kiểu POSIX')
    def test_source_of_another_account_is_not_run(self):
        stable = self.home/'.ai-os/panel'; stable.mkdir(parents=True)
        (stable/'launcher.json').write_text(json.dumps({'source': str(PACK)}), encoding='utf-8')
        with patch.object(launch, 'HERE', str(stable)):
            self.assertEqual(launch.source(), str(PACK))
            with patch.object(launch.os, 'getuid', return_value=os.getuid()+1):
                self.assertIsNone(launch.source())

    def test_foreign_file_keeps_its_dock_pin(self):
        with patch.object(launcher.Path, 'home', return_value=self.home), patch.object(launcher, 'favorites') as dock, \
                patch.dict(os.environ, {'XDG_DATA_HOME': '', 'XDG_CONFIG_HOME': ''}):
            path = launcher.targets(self.home, 'linux')[0]; path.parent.mkdir(parents=True)
            path.write_text('của người dùng', encoding='utf-8')
            launcher.remove(self.home, 'linux'); self.assertNotIn(('remove',), [c.args for c in dock.call_args_list])
            path.unlink(); launcher.remove(self.home, 'linux'); self.assertIn(('remove',), [c.args for c in dock.call_args_list])

    def test_windows_default_browser(self):
        exe = self.base/'msedge.exe'; exe.write_text('x'); chosen = []
        registry = types.SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2, OpenKey=lambda *a: contextlib.nullcontext(),
                                         QueryValueEx=lambda *a: (chosen[-1], 1), QueryValue=lambda *a: '"$BA_THU/msedge.exe" ')
        with patch.dict(sys.modules, {'winreg': registry}), patch.dict(os.environ, {'BA_THU': str(self.base)}):
            for value, found in (('MSEdgeHTM', True), ('MSEdgeHTM.abc', True), ('MSEdgeBHTML', False), ('FirefoxURL-1', False), (7, False)):
                chosen.append(value); self.assertEqual(bool(window.app_browser('win32')), found, value)


class OpenerTests(Base):
    def setUp(self):
        super().setUp()
        self.path = self.base/'Dự án & "nháy" $(x)'; self.path.mkdir()
        self.calls = []

    def start(self, runtime, text='Viết biên bản', schemes=(), programs=(), platform='linux'):
        fake = types.SimpleNamespace(Popen=lambda command, **kw: self.calls.append((command, kw)), DEVNULL=subprocess.DEVNULL, SubprocessError=subprocess.SubprocessError)
        with patch.object(opener, 'subprocess', fake), patch.object(opener, 'registered', lambda scheme, _: scheme in schemes), \
                patch.object(opener, 'command', lambda name, *_: '/bin/'+name if name in programs else None), \
                patch.object(opener, 'terminal', lambda _: [] if platform == 'win32' else ['/usr/bin/term', '-e']), \
                patch.object(opener.os, 'startfile', lambda url: self.calls.append(([url], {})), create=True):
            return opener.start(runtime, self.home, self.path, text, platform)

    def test_links_carry_the_sentence_and_folder(self):
        from urllib.parse import parse_qs, urlsplit
        text = 'Khách đổi ý: "A & B" #1 100%\nxem $(rm) giúp tôi'
        for runtime, scheme, prompt, folder in (('claude-code', 'claude', 'q', 'folder'), ('claude-code', 'claude-cli', 'q', 'cwd'), ('codex', 'codex', 'prompt', 'path')):
            for platform in ('linux', 'win32'):
                self.assertTrue(self.start(runtime, text, {scheme}, platform=platform)['fills'])
                url = self.calls.pop()[0][-1]
                self.assertEqual(urlsplit(url).scheme, scheme)
                self.assertNotIn('+', url)
                self.assertEqual(parse_qs(urlsplit(url).query), {prompt: [text.replace('\n', ' ')], folder: [str(self.path)]})

    def test_terminal_never_receives_the_sentence(self):
        for runtime, program in opener.COMMANDS.items():
            for platform in ('linux', 'win32'):
                result = self.start(runtime, 'BÍ-MẬT', programs={program}, platform=platform)
                self.assertEqual(result, {'fills': False, 'place': 'terminal'})
                command, options = self.calls.pop()
                self.assertNotIn('BÍ-MẬT', ' '.join(command))
                self.assertEqual((command[-1], options['cwd']), ('/bin/'+program, str(self.path)))
                self.assertNotIn('shell', options)

    @unittest.skipIf(os.name == 'nt', 'chạy bash thật')
    def test_terminal_script_enters_awkward_folder(self):
        program = self.base/'agent giả'; program.write_text('#!/bin/sh\npwd\n', encoding='utf-8'); program.chmod(0o755)
        done = subprocess.run(['/bin/bash', '-c', opener.SCRIPT, '/bin/true', str(self.path), str(program)], capture_output=True, encoding='utf-8', cwd=self.base)
        self.assertEqual(done.stdout.strip(), str(self.path))

    def test_missing_agent_long_text_and_network_folder(self):
        with self.assertRaisesRegex(ValueError, 'Không thấy agent'):
            self.start('codex')
        with self.assertRaisesRegex(ValueError, 'quá dài'):
            self.start('codex', 'a'*5000, {'codex'})
        self.path = '\\\\may-chu\\chung'
        with self.assertRaisesRegex(ValueError, 'thư mục mạng'):
            self.start('codex', schemes={'codex'})
        self.assertEqual(self.calls, [])

    def test_marks_of_the_calling_agent_are_dropped(self):
        inside = {'CLAUDECODE': '1', 'CLAUDE_CODE_SESSION_ID': 'x', 'CODEX_THREAD_ID': 'y', 'CLAUDE_CONFIG_DIR': 'giữ', 'CLAUDE_CODE_USE_VERTEX': '1', 'PATH': 'p'}
        self.assertEqual(set(inventory.own_environ(inside)), {'CLAUDE_CONFIG_DIR', 'CLAUDE_CODE_USE_VERTEX', 'PATH'})
        self.assertEqual(inventory.own_environ({'CLAUDE_CODE_MAX_OUTPUT_TOKENS': '9'}), {'CLAUDE_CODE_MAX_OUTPUT_TOKENS': '9'})

    def test_program_outside_path_is_found_but_not_in_current_folder(self):
        folder = self.home/'.local/bin'; folder.mkdir(parents=True)
        name = 'agy.exe' if os.name == 'nt' else 'agy'
        (folder/name).write_text('', encoding='utf-8'); (folder/name).chmod(0o755)
        with patch.dict(os.environ, {'PATH': '.'}):
            self.assertEqual(Path(opener.command('agy', self.home)), folder/name)
            self.assertIsNone(opener.command('agy', self.base))


class ReportTests(Base):
    SECRETS = ('nguoidungmat', 'mayrieng', 'duanmat', 'skillmat', 'congtymat', 'khoamat', 'loimat', 'filemat', 'phienbanmat', 'congcumat', 'hammat', 'lopmat')

    def setUp(self):
        super().setUp()
        self.home = self.base/'nguoidungmat'; self.home.mkdir()

    def text(self, faults=()):
        with patch.object(opener, 'ways', return_value={}):
            return report.build(self.home, faults)

    def log(self, content):
        folder = self.home/'.ai-os/panel'; folder.mkdir(parents=True, exist_ok=True)
        (folder/'panel.log').write_text(content, encoding='utf-8')

    def assert_private(self, text):
        for word in (*self.SECRETS, str(self.home), str(self.base), 'Users'):
            self.assertNotIn(word.casefold(), text.casefold())

    def plant(self):
        """Một máy mà mọi chỗ có thể mang thông tin riêng đều có dấu nhận ra được."""
        self.install()
        path = self.home/'.ai-os/managed-state.json'
        state = json.loads(path.read_text(encoding='utf-8'))
        for name in ('.claude/skills/skillmat/SKILL.md', '.claude/skills/ba-memory/references/filemat.md', '.claude/skills/ba-memory/filemat.loimat',
                     '.claude/ba-ai-os/packs/congcumat/x.py', '.claude/ba-ai-os/filemat', '/nguoidungmat/filemat', '../filemat'):
            state['managed_files'][name] = '0'
        state['enabled_packs'].append('congcumat')
        state['skipped_skills'] = {'skillmat': 'collision', 'ba-memory': 'user_edit', 'ba-weekly-status': 'loimat'}
        path.write_text(json.dumps(state), encoding='utf-8')
        path = self.home/'.ai-os/managed-state-codex.json'
        state = json.loads(path.read_text(encoding='utf-8')); state['ba_ai_os_version'] = '1.2.0 phienbanmat'
        path.write_text(json.dumps(state), encoding='utf-8')
        (self.home/'.claude/skills/ba-memory/SKILL.md').write_text('filemat', encoding='utf-8')
        (self.home/'.claude/ba-ai-os/packs/office-docs/pack.json').write_text('{"version": "phienbanmat"}', encoding='utf-8')
        (self.home/'.claude/ba-ai-os/packs/congcumat').mkdir()
        self.skill('.claude/skills', 'skillmat-hai', '---\nname: skillmat\ndescription: congtymat\n---\n')
        os.symlink(self.base/'duanmat-mat', self.home/'.claude/skills/skillmat-ba')
        token = self.home/'.khoamat/token'; token.parent.mkdir(); token.write_text('khoamat', encoding='utf-8')
        folder = self.home/'.claude/ba-ai-os-company/presets'; folder.mkdir(parents=True)
        (folder/'panel.json').write_text(json.dumps({'schema': 1, 'tokens': [{'label': 'congtymat', 'path': '~/.khoamat/token'}], 'packs': [{'name': 'congcumat', 'title': 'congtymat'}]}), encoding='utf-8')
        (self.home/'.ai-os/company-managed-state.json').write_text(json.dumps({'managed_files': {'.claude/ba-ai-os-company/packs/congtymat-crm/x.py': '0'}}), encoding='utf-8')
        projects.Projects(self.home).add(str(self.project('duanmat')))

    def test_nothing_private_reaches_the_report(self):
        self.plant()
        home = self.home.as_posix()
        self.log('2026-12-28 10:11:12 Bảng điều khiển gặp lỗi PermissionError.\nTraceback (most recent call last):\n'
                 f'  File "{home}/.claude/ba-ai-os/packs/control-panel/panel.py", line 41, in hammat\n    loimat = open("{home}/duanmat")\n'
                 f'  File "{home}/duanmat/filemat.py", line 7, in hammat\n    khoamat\n'
                 f'  File "C:\\Users\\nguoidungmat\\inventory.py", line 9, in x\n'
                 f"PermissionError: [Errno 13] Permission denied: '{home}/duanmat/loimat'\n")
        with patch('platform.node', return_value='mayrieng'), patch('platform.machine', return_value='mayrieng'), \
                patch('platform.freedesktop_os_release', return_value={'ID': 'congtymat', 'VERSION_ID': 'congtymat', 'NAME': 'congtymat'}, create=True), \
                patch.dict(os.environ, {'USER': 'nguoidungmat', 'XDG_CURRENT_DESKTOP': 'congtymat', 'XDG_SESSION_TYPE': 'loimat'}):
            text = self.text()
        self.assert_private(text)
        # Vẫn đủ để tìm lỗi.
        for part in ('PermissionError (Errno 13), tại panel.py:41 > inventory.py:9, 1 dòng ngoài bộ cài', '2026-12-28 10:11', 'ba-memory/SKILL.md', 'office-docs/pack.json',
                     'ba-memory/references (một file .md)', 'ngoài danh mục', 'office-docs chưa rõ', '1 liên kết hỏng', 'Dự án: 1', 'Khóa truy cập: 1 khai báo', 'Codex: bản chưa rõ'):
            self.assertIn(part, text)

    def test_trace_keeps_only_known_names(self):
        for given, wanted in (('lopmat.LopmatError: loimat', 'lỗi loại khác'), ('json.decoder.JSONDecodeError: loimat', 'JSONDecodeError'),
                              ('OSError: [WinError 1920] loimat', 'OSError (WinError 1920)'), ('KeyError', 'KeyError'), ('', 'chưa rõ loại lỗi'),
                              ('loimat duanmat', 'chưa rõ loại lỗi'), ('Traceback (most recent call last):', 'chưa rõ loại lỗi')):
            self.assertEqual(report.trace(given), wanted)
        long = '\n'.join(f'  File "/x/panel.py", line {n}, in hammat' for n in range(1, 40))+'\nRecursionError: loimat'
        self.assertEqual(report.trace(long).count('panel.py'), 8)

    def test_startup_log_forms(self):
        for content, wanted in (('2026-12-28 10:11:12 Máy đang dùng Python 3.9. Bảng điều khiển cần Python 3.11 trở lên.\n', '2026-12-28 10:11, Máy đang dùng Python 3.9, cần 3.11 trở lên'),
                                ('2026-12-28 10:11:12 Khay hệ thống: PermissionError\n', '2026-12-28 10:11, Khay hệ thống; PermissionError'),
                                ('2026-12-28 10:11:12 Khay hệ thống: Không thấy /duanmat\n', '2026-12-28 10:11, Khay hệ thống'),
                                ('2026-12-28 10:11:12 Khay hệ thống: không mở được trình duyệt mặc định.\n', '2026-12-28 10:11, Khay hệ thống: không mở được trình duyệt mặc định'),
                                ('loimat duanmat', 'chưa rõ, nội dung không nhận ra'), ('', 'không có'), ('\x00\xff', 'chưa rõ, nội dung không nhận ra')):
            self.log(content)
            self.assertEqual(report.startup_log(self.home), wanted)

    def test_every_logged_reason_is_recognised(self):
        code = (PACK/'launch.py').read_text(encoding='utf-8') + (PACK/'panel.py').read_text(encoding='utf-8') + (PACK/'tray.py').read_text(encoding='utf-8')
        found = re.findall(r"(?:explain\(|launcher\.log\([\w.]+, )'([^']+)'", code)
        self.assertGreaterEqual(len(found), 6)
        for reason in found:
            self.assertTrue(reason.startswith('Máy đang dùng Python') or any(r in reason or reason.startswith(r) for r in report.REASONS), reason)

    def test_program_names_match_the_pack(self):
        self.assertLessEqual({p.name for p in PACK.glob('*.py')}, report.PROGRAMS)
        self.assertLessEqual({p for p in launch.PARTS if '/' not in p and p.endswith('.py')}, report.PROGRAMS)
        self.assertLessEqual({p.name for p in PACK.glob('*.py')} - {'launch.py'}, set(launch.PARTS))

    def test_report_works_on_empty_and_damaged_machines(self):
        self.assertIn('Claude Code: chưa cài', self.text())
        (self.home/'.ai-os').mkdir(exist_ok=True); (self.home/'.ai-os/managed-state.json').write_text('{loimat', encoding='utf-8')
        with patch.object(inventory, 'HERE', self.base):
            text = self.text([('10:00:00', '/api/projects', 'OSError')])
        self.assertIn('Claude Code: không đọc được sổ cài đặt', text)
        self.assertIn('Danh mục của bảng: không đọc được', text)
        self.assertIn('10:00:00, /api/projects: OSError', text)
        self.assert_private(text)

    def test_command_prints_the_same_report(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(opener, 'ways', return_value={}):
            self.assertEqual(panel.main(['report', '--home', str(self.home)]), 0)
        self.assertTrue(out.getvalue().startswith('BÁO LỖI BỘ CÀI BA-AI-OS\n'))


class ServerTests(Base):
    def setUp(self):
        super().setUp()
        self.server = panel.Server(self.home, 60)
        self.thread = threading.Thread(target=self.server.serve); self.thread.start()
        self.addCleanup(self.finish)
        status, data = self.call('POST', '/api/session', {'key': self.server.key}, token=None)
        self.assertEqual(status, 200)
        self.token = data['token']

    def finish(self):
        self.server.closing = True
        for memory, _ in list(self.server.opened.values()):
            memory.closing = True
        self.thread.join(20)
        self.assertFalse(self.thread.is_alive())

    def call(self, method, path, body=None, token='', host=None, **headers):
        host = host or self.server.host
        sent = {'Host': host}
        if method == 'POST':
            sent.update({'Origin': 'http://'+host, 'Content-Type': 'application/json'})
        if token is not None:
            sent['X-Panel-Token'] = token or self.token
        sent.update({k.replace('_', '-'): v for k, v in headers.items()})
        connection = HTTPConnection('127.0.0.1', self.server.server_address[1], timeout=30)
        try:
            connection.request(method, path, None if body is None else json.dumps(body), sent)
            response = connection.getresponse(); raw = response.read()
            return response.status, json.loads(raw) if response.headers.get_content_type() == 'application/json' else raw
        finally:
            connection.close()

    def test_doors_are_closed(self):
        self.assertEqual(self.call('POST', '/api/session', {'key': 'sai'}, token=None)[0], 403)
        self.assertEqual(self.call('GET', '/api/inventory', token=None)[0], 403)
        self.assertEqual(self.call('GET', '/api/inventory', token='sai')[0], 403)
        self.assertEqual(self.call('GET', '/api/inventory', host='evil.example')[0], 403)
        self.assertEqual(self.call('GET', '/api/inventory', Sec_Fetch_Site='cross-site')[0], 403)
        self.assertEqual(self.call('POST', '/api/projects/add', {'path': 'x'}, Origin='http://evil.example')[0], 403)
        self.assertEqual(self.call('POST', '/api/projects/add', {'path': 'x'}, Content_Type='text/plain')[0], 400)
        for path in ('/../panel.py', '/catalog.json', '/%2e%2e/panel.py', '/khong'):
            self.assertEqual(self.call('GET', path)[0], 404, path)
        self.assertEqual(self.call('GET', '/')[0], 200)

    def test_app_address_serves_the_page_but_not_the_api(self):
        self.assertIn('/ba-control-panel/#k=', self.server.url)
        for name in ('', 'app.js', 'style.css', 'icon.svg'):
            self.assertEqual(self.call('GET', '/ba-control-panel/'+name)[0], 200)
        for name in ('api/inventory', 'panel.py', '../panel.py'):
            self.assertEqual(self.call('GET', '/ba-control-panel/'+name)[0], 404)

    def test_tray_reuses_one_server_and_opens_projects(self):
        key = projects.Projects(self.home).add(str(self.project()))
        item = tray.Tray(self.home, 60); seen = []
        with patch.object(window, 'show', lambda url: seen.append(url) or True):
            item.launch(); first = item.server; item.launch(); item.launch(key); item.launch('f'*16)
            self.assertIs(item.server, first)
            self.assertEqual(len({u.split('/')[2] for u in seen}), 2)
            self.assertEqual(len(set(seen)), 4)  # Dự án không còn thì mở bảng điều khiển.
            item.scan(5); self.assertEqual([p[0] for p in item.projects()], [key])
            first.closing = True; item.thread.join(1); item.launch()
            self.assertIsNot(item.server, first)
        first.close_memory()
        item.close(True)
        self.assertFalse(item.thread.is_alive())

    def test_tray_can_return_while_an_old_page_is_open(self):
        self.tray_state = []
        def closing(item, now):
            again = tray.single(self.home); self.tray_state.append(again is not None); again.close()
        launcher.folder(self.home).mkdir(parents=True)
        with patch.object(launcher, 'tray_wanted', return_value=True), patch.object(tray, 'linux', return_value=False), \
                patch.object(tray, 'windows', return_value=False), patch.object(tray.Tray, 'close', closing):
            tray.main(self.home)
        self.assertEqual(self.tray_state, [True])

    def session(self, url):
        host, key = url.split('/')[2], url.split('#k=')[1]
        connection = HTTPConnection(host, timeout=10)
        connection.request('POST', '/api/session', json.dumps({'key': key}), {'Content-Type': 'application/json', 'Origin': 'http://'+host})
        status = connection.getresponse().status; connection.close()
        return status

    def test_typing_keeps_the_panel_open(self):
        self.assertEqual(self.call('GET', '/api/alive', token=None)[0], 403)
        self.server.touched = before = time.monotonic()-30
        self.assertEqual(self.call('GET', '/api/alive')[0], 200)
        self.assertGreater(self.server.touched, before+20)

    def test_two_quick_opens_both_work_once(self):
        first = self.server.renew(); second = self.server.renew()
        self.assertEqual([self.session(u) for u in (first, second, first, second)], [200, 200, 403, 403])
        for _ in range(9):
            self.server.renew()
        self.assertEqual(len(self.server.keys), 4)

    def test_tray_keeps_one_memory_page_per_project(self):
        key = projects.Projects(self.home).add(str(self.project()))
        item = tray.Tray(self.home, 60); seen = []
        with patch.object(window, 'show', lambda url: seen.append(url) or True):
            item.launch(); item.launch(key)
            self.assertEqual(self.session(seen[0]), 200)  # Mở dự án không làm hỏng mã của bảng vừa mở.
            item.server.closing = True
            item.launch(); item.launch(key)
            self.assertEqual(seen[1].split('/')[2], seen[3].split('/')[2])
            self.assertNotEqual(seen[0].split('/')[2], seen[2].split('/')[2])
            item.close(True)
            self.assertFalse(any(t.is_alive() for t in item.threads)); self.assertEqual(len(item.threads), 2)
            item.launch()
        self.assertEqual(len(seen), 4)  # Đã thoát thì không mở thêm gì.

    def test_no_address_is_given_once_the_server_decided_to_stop(self):
        server = panel.Server(self.home, 60); self.addCleanup(server.server_close)
        server.touched = -10**9
        self.assertTrue(server.finished()); self.assertIsNone(server.renew())

    def test_tray_waits_for_the_previous_one_to_leave(self):
        launcher.folder(self.home).mkdir(parents=True)
        held = tray.single(self.home); threading.Timer(.4, held.close).start(); ran = []
        with patch.object(launcher, 'tray_wanted', return_value=True), patch.object(tray, 'linux', lambda t: ran.append(1)), \
                patch.object(tray, 'windows', lambda t: ran.append(1)):
            tray.main(self.home)
        self.assertEqual(ran, [1])

    def test_only_one_tray(self):
        launcher.folder(self.home).mkdir(parents=True)
        first = tray.single(self.home)
        self.assertIsNone(tray.single(self.home))
        first.close(); again = tray.single(self.home)
        self.assertIsNotNone(again); again.close()

    def test_open_agent_uses_known_project_or_real_folder(self):
        path = self.project(); key = projects.Projects(self.home).add(str(path))
        calls = []
        with patch.object(opener, 'start', lambda runtime, home, folder, text: calls.append((runtime, folder, text)) or {'fills': True, 'place': 'app'}):
            self.assertEqual(self.call('POST', '/api/agents/open', {'agent': 'codex', 'id': key, 'text': 'câu'})[0], 200)
            self.assertEqual(self.call('POST', '/api/agents/open', {'agent': 'codex', 'folder': f'"{self.base}"', 'text': 'câu'})[0], 200)
            for body in ({'id': 'sai'}, {'folder': 'tương/đối'}, {'folder': str(self.base/'không có')}, {'folder': ''}, {'id': key, 'text': ''}):
                self.assertEqual(self.call('POST', '/api/agents/open', {'agent': 'codex', 'text': 'câu', **body})[0], 400, body)
        self.assertEqual(calls, [('codex', path, 'câu'), ('codex', self.base, 'câu')])
        self.assertEqual(self.call('POST', '/api/agents/open', {'agent': 'lạ', 'id': key, 'text': 'câu'})[0], 400)

    def test_report_carries_errors_of_this_session_only_in_short_form(self):
        self.assertEqual(self.call('GET', '/api/report', token='sai')[0], 403)
        with patch.dict(panel.GET, {'/api/projects': lambda *_: open(self.base/'duanmat')}), patch.dict(panel.POST, {'/api/launcher': lambda *_: {}['loimat']}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.call('GET', '/api/projects?khoamat')[0], 500)
            self.assertEqual(self.call('POST', '/api/launcher', {})[0], 500)
        status, data = self.call('GET', '/api/report')
        self.assertEqual(status, 200)
        self.assertRegex(data['text'], r'\d\d:\d\d:\d\d, /api/projects: FileNotFoundError \(Errno 2\), tại panel\.py:\d+')
        self.assertRegex(data['text'], r'/api/launcher: KeyError, tại panel\.py:\d+')
        for word in ('duanmat', 'loimat', 'khoamat', str(self.base)):
            self.assertNotIn(word, data['text'])
        self.assertFalse((self.home/'.ai-os/panel/panel.log').exists())

    def test_accept_needs_a_fresh_list(self):
        self.install(); (self.home/'.codex/ba-ai-os/safety-floor.md').write_text('x', encoding='utf-8')
        self.assertEqual(self.call('POST', '/api/accept', {'part': 'codex/kit', 'on': True})[0], 409)
        self.assertEqual(len(self.call('GET', '/api/inventory')[1]['attention']), 1)
        status, data = self.call('POST', '/api/accept', {'part': 'codex/kit', 'on': True})
        self.assertEqual((status, data['attention']), (200, []))
        self.assertIn('launcher', data)

    def test_open_folder_accepts_only_known_ids(self):
        self.skill('.claude/skills', 'mot')
        _, data = self.call('GET', '/api/inventory')
        place = data['skills'][0]['places'][0]
        with patch.object(panel.subprocess, 'Popen') as opened, patch.object(panel.os, 'startfile', opened, create=True):
            for bad in (str(self.home), '../..', 'f'*16):
                self.assertEqual(self.call('POST', '/api/open-folder', {'id': bad})[0], 404)
            self.assertFalse(opened.called)
            self.assertEqual(self.call('POST', '/api/open-folder', {'id': place['id']})[0], 200)
            self.assertTrue(opened.called)

    def test_projects_get_their_own_origin(self):
        ids = [self.call('POST', '/api/projects/add', {'path': str(self.project(n))})[1]['id'] for n in ('mot', 'hai')]
        urls = [self.call('POST', '/api/projects/open', {'id': i})[1]['url'] for i in ids]
        ports = {u.split('/')[2] for u in urls} | {self.server.host}
        self.assertEqual(len(ports), 3)
        again = self.call('POST', '/api/projects/open', {'id': ids[0]})[1]['url']
        self.assertEqual(again.split('#')[0], urls[0].split('#')[0])
        self.assertNotEqual(again, urls[0])
        memory = self.server.opened[ids[0]][0]
        self.assertNotEqual(memory.token, self.server.token)
        self.assertEqual(self.call('POST', '/api/projects/open', {'id': 'f'*16})[0], 400)

    def test_closed_memory_page_can_be_reopened(self):
        key = self.call('POST', '/api/projects/add', {'path': str(self.project())})[1]['id']
        first = self.call('POST', '/api/projects/open', {'id': key})[1]['url']
        memory, thread = self.server.opened[key]
        memory.closing = True; thread.join(10)
        self.assertNotEqual(self.call('POST', '/api/projects/open', {'id': key})[1]['url'], first)

    def test_reopen_while_the_old_page_is_shutting_down(self):
        key = self.call('POST', '/api/projects/add', {'path': str(self.project())})[1]['id']
        self.call('POST', '/api/projects/open', {'id': key})
        old, thread = self.server.opened[key]
        entered = threading.Event(); release = threading.Event(); close = old.server_close
        def slow():
            entered.set(); release.wait(10); close()
        old.server_close = slow; old.touched = -10**9
        self.assertTrue(entered.wait(10))
        threading.Timer(.3, release.set).start()
        url = self.call('POST', '/api/projects/open', {'id': key})[1]['url']
        self.assertNotIn(old.host, url)
        self.assertFalse(thread.is_alive())

    def test_permanent_gemini_home_does_not_block_consent(self):
        shutil.copytree(ROOT/'packs/tools/habit-to-skill', self.home/'.codex/ba-ai-os/packs/habit-to-skill')
        with patch.dict(os.environ, GEMINI_HOME=str(self.home/'.gemini')):
            self.assertEqual(self.call('POST', '/api/consent', {'agent': 'codex', 'on': True})[0], 200)

    def test_memory_page_keeps_panel_alive_then_both_stop(self):
        key = self.call('POST', '/api/projects/add', {'path': str(self.project())})[1]['id']
        self.call('POST', '/api/projects/open', {'id': key})
        self.server.idle = 0
        self.thread.join(1)
        self.assertTrue(self.thread.is_alive())
        self.server.opened[key][0].closing = True
        self.thread.join(10)
        self.assertFalse(self.thread.is_alive())

    def test_consent_switch(self):
        shutil.copytree(ROOT/'packs/tools/habit-to-skill', self.home/'.codex/ba-ai-os/packs/habit-to-skill')
        status, data = self.call('POST', '/api/consent', {'agent': 'codex', 'on': True})
        self.assertEqual((status, data.get('on')), (200, True), data)
        self.assertEqual(self.call('POST', '/api/consent', {'agent': 'codex', 'on': False})[1]['on'], False)
        for body, code in (({'agent': 'codex', 'on': 'true'}, 400), ({'agent': '../x', 'on': True}, 400), ({'agent': 'claude-code', 'on': True}, 404)):
            self.assertEqual(self.call('POST', '/api/consent', body)[0], code)
        with patch.dict(os.environ, CLAUDECODE='1'):
            self.assertEqual(self.call('POST', '/api/consent', {'agent': 'codex', 'on': True})[0], 409)
        self.assertFalse(inventory.Inventory(self.home).consent('codex')['on'])

    @unittest.skipUnless(os.name == 'posix', 'tín hiệu kiểu POSIX')
    def test_first_interrupt_stops_panel_and_memory(self):
        code = ('import sys,threading,os,signal,time;sys.path.insert(0,sys.argv[1]);import panel;from pathlib import Path;'
                's=panel.Server(Path(sys.argv[2]),60);s.open_project(sys.argv[3]);'
                'threading.Timer(.5,lambda:os.kill(os.getpid(),signal.SIGINT)).start();s.serve()')
        key = self.call('POST', '/api/projects/add', {'path': str(self.project())})[1]['id']
        done = subprocess.run([sys.executable, '-B', '-c', code, str(PACK), str(self.home), key], capture_output=True, timeout=15)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_missing_memory_ui_is_explained(self):
        key = self.call('POST', '/api/projects/add', {'path': str(self.project())})[1]['id']
        loaded = sys.modules.pop('memory_ui', None)
        try:
            with patch.object(panel, 'HERE', self.base/'khong-co'/'control-panel'):
                status, data = self.call('POST', '/api/projects/open', {'id': key})
        finally:
            if loaded:
                sys.modules['memory_ui'] = loaded
        self.assertEqual(status, 409)
        self.assertIn('local-memory', data['error'])


if __name__ == '__main__':
    unittest.main()

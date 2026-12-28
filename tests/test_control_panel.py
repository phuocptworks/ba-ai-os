# SPDX-License-Identifier: MIT
"""Bảng điều khiển: kiểm kê, dự án, biểu tượng và máy chủ, chạy trong thư mục home giả."""
from http.client import HTTPConnection
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from core import engine
from tests.helpers import ROOT, module

PACK = ROOT/'packs/tools/control-panel'
sys.path.insert(0, str(PACK))
import inventory  # noqa: E402
import launch  # noqa: E402
import launcher  # noqa: E402
import panel  # noqa: E402
import projects  # noqa: E402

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

    def test_unreadable_state_is_never_green(self):
        self.install('claude-code')
        for text in ('{hỏng', '[]', '{"managed_files": []}', '{"managed_files": {"../ngoai": "x", "/etc/passwd": "y"}}'):
            (self.home/'.ai-os/managed-state.json').write_text(text, encoding='utf-8')
            data = self.collect(); agent = data['agents'][0]
            self.assertTrue(agent['installed'])
            self.assertTrue(not agent['readable'] or agent['files']['unknown'] == 2, text)
            self.assertIn(data['attention'][0]['level'], ('error', 'warn'), text)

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

    def test_remove_ignores_tampered_record(self):
        precious = self.home/'quan-trong.txt'; precious.write_text('x', encoding='utf-8')
        folder = self.home/'.ai-os/panel'; folder.mkdir(parents=True)
        (folder/'launcher.json').write_text(json.dumps({'files': [str(precious), 5, 'tuong/doi']}), encoding='utf-8')
        launcher.remove(self.home, 'linux')
        self.assertTrue(precious.exists())

    def test_desktop_entry_quoting(self):
        script = Path('/nhà/a b/50% "x" $HOME/launch.py')
        line = next(l for l in launcher.desktop_entry(self.home, script, 'i').splitlines() if l.startswith('Exec='))
        self.assertIn('50%% \\\\"x\\\\" \\\\$HOME', line)

    def windows(self, writer, real=None):
        folders = {'B4BFCC3A-DB2C-424C-B029-7FE99A87C641': self.home/'Desktop', 'A77F5D77-2E2B-44C3-A6A2-ABA601054A51': self.home/'Programs'}
        for folder in folders.values():
            folder.mkdir(exist_ok=True)
        with patch.object(launcher, 'known_folder', folders.get), patch.object(launcher, 'write_shortcut', writer), \
                patch.object(launcher.shutil, 'which', return_value='C:\\Windows\\pyw.exe'), \
                patch.object(launcher.os.path, 'realpath', real or (lambda p: str(p))):
            return launcher.create(self.home, 'win32')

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

    def test_launch_picks_newest_copy_and_explains_failure(self):
        for base, version in (('.claude', '1.0.0'), ('.codex', '1.10.0'), ('.gemini', '1.9.0')):
            folder = self.home/base/'ba-ai-os/packs/control-panel'; folder.mkdir(parents=True)
            (folder/'pack.json').write_text(json.dumps({'version': version}), encoding='utf-8')
            (folder/'panel.py').write_text('import sys; print("chạy", sys.argv)\nsys.exit(0)', encoding='utf-8')
        stable = self.home/'.ai-os/panel'; stable.mkdir(parents=True)
        shutil.copy(PACK/'launch.py', stable)
        with patch.object(launch, 'HOME', str(self.home)), patch.object(launch, 'HERE', str(stable)), patch.object(launch.webbrowser, 'open') as opened:
            self.assertIn('.codex', launch.find())
            for base in ('.claude', '.codex', '.gemini'):
                shutil.rmtree(self.home/base)
            self.assertEqual(launch.main(), 1)
        self.assertTrue(opened.called)
        self.assertIn('Mở', (stable/'khong-mo-duoc.html').read_text(encoding='utf-8'))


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

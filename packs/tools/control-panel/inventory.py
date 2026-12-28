# SPDX-License-Identifier: MIT
"""Kiểm kê bộ cài trên máy. Chỉ đọc; không bao giờ mở file token."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat

HERE = Path(__file__).resolve().parent
# Khớp RUNTIME_LAYOUTS của core/engine.py (có test đối chiếu); engine không được cài kèm.
AGENTS = {
    'claude-code': {'name': 'Claude Code', 'base': '.claude/ba-ai-os', 'skills': '.claude/skills', 'also': (),
                    'state': '.ai-os/managed-state.json', 'company': '.claude/ba-ai-os-company',
                    'company_state': '.ai-os/company-managed-state.json', 'guide': '.claude/CLAUDE.md'},
    'antigravity': {'name': 'Antigravity', 'base': '.gemini/ba-ai-os', 'skills': '.gemini/config/skills', 'also': ('.agents/skills',),
                    'state': '.ai-os/managed-state-antigravity.json', 'company': '.gemini/ba-ai-os-company',
                    'company_state': '.ai-os/company-managed-state-antigravity.json', 'guide': '.gemini/GEMINI.md'},
    'codex': {'name': 'Codex', 'base': '.codex/ba-ai-os', 'skills': '.agents/skills', 'also': ('.codex/skills',),
              'state': '.ai-os/managed-state-codex.json', 'company': '.codex/ba-ai-os-company',
              'company_state': '.ai-os/company-managed-state-codex.json', 'guide': '.codex/AGENTS.md'},
}
# Biến do agent đặt khi tự chạy lệnh; dùng để biết trang được mở từ đâu.
AGENT_ENV = {'claude-code': ('CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT'),
             'codex': ('CODEX_THREAD_ID', 'CODEX_INTERNAL_ORIGINATOR_OVERRIDE'),
             'antigravity': ('ANTIGRAVITY_CONVERSATION_ID',)}
HEAD = 64*1024
MAX_JSON = 8*1024*1024
ACCEPTED = '.ai-os/panel/accepted.json'
SKIPPED = {'symlink': 'là liên kết tới nơi khác', 'collision': 'trùng tên với skill có sẵn của bạn',
           'user_edit': 'đã bị sửa nên bộ cài giữ nguyên'}


def own_environ(environ=None):
    """Môi trường không còn dấu của phiên agent đã mở bảng, cho chương trình sống lâu hơn phiên đó."""
    environ = os.environ if environ is None else environ
    markers = {n for names in AGENT_ENV.values() for n in names} | {'CLAUDE_PID', 'CLAUDE_EFFORT', 'CLAUDE_AGENT_SDK_VERSION'}
    inside = bool(environ.get('CLAUDECODE'))
    return {k: v for k, v in environ.items() if k not in markers and
            not (inside and k.startswith('CLAUDE_CODE_') and not k.startswith('CLAUDE_CODE_USE_'))}


def is_link(path):
    """Symlink hoặc junction của Windows."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(info.st_mode) or getattr(info, 'st_reparse_tag', 0) in (0xA000000C, 0xA0000003)


def head(path, limit=HEAD):
    """Đọc phần đầu của file thường; bỏ qua thiết bị, ống dẫn và file thiếu."""
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            return None
        with open(path, 'rb') as stream:
            return stream.read(limit).decode('utf-8', 'replace').lstrip('\ufeff')
    except OSError:
        return None


def read_json(path):
    """(dữ liệu, trạng thái) với trạng thái ok | missing | unreadable."""
    if not os.path.lexists(path):
        return None, 'missing'
    text = head(path, MAX_JSON)
    try:
        value = json.loads(text) if text is not None else None
    except (ValueError, RecursionError):
        value = None
    return (value, 'ok') if isinstance(value, dict) else (None, 'unreadable')


def as_list(value):
    return value if isinstance(value, list) else []


def moment(value):
    try:
        return datetime.fromtimestamp(value).astimezone().isoformat(timespec='minutes')
    except (OSError, OverflowError, ValueError):
        return None


def modified(path):
    try:
        return moment(os.lstat(path).st_mtime)
    except OSError:
        return None


def accepted(home):
    """File người dùng báo là tự sửa, kèm dấu của đúng bản đó. Sổ hỏng thì coi như trống để cảnh báo hiện lại."""
    data, _ = read_json(Path(home)/ACCEPTED)
    files = (data or {}).get('files')
    return {k: v for k, v in files.items() if isinstance(v, str)} if isinstance(files, dict) else {}


def safe_rel(rel):
    if not isinstance(rel, str) or not rel or '\\' in rel or ':' in rel or any(ord(c) < 32 for c in rel):
        return False
    return not rel.startswith('/') and not {'', '.', '..'} & set(rel.split('/'))


def frontmatter(text):
    """Lấy name và description từ đầu SKILL.md, gồm cả dạng nhiều dòng; không cần thư viện YAML."""
    lines = (text or '').splitlines()
    if not lines or lines[0].strip() != '---':
        return {}
    found = {}; key = None
    for line in lines[1:]:
        if line.strip() == '---':
            return {k: ' '.join(' '.join(v).split()) for k, v in found.items()}
        match = re.match(r'(name|description):(?:\s+(.*))?$', line)
        if match:
            key = match[1]
            value = (match[2] or '').strip()
            if re.fullmatch(r'[>|][+-]?\d?', value):
                value = ''
            elif len(value) > 1 and value[0] == value[-1] and value[0] in '"\'':
                value = value[1:-1].replace('\\"', '"')
            found[key] = [value]
        elif line[:1] in (' ', '\t') and key:
            found[key].append(line.strip())
        elif line.strip():
            key = None
    return {}  # Phần đầu chưa đóng: coi như không đọc được.


class Inventory:
    def __init__(self, home=None, environ=None):
        self.home = Path(home or Path.home()).absolute()
        self.environ = os.environ if environ is None else environ
        self.changed = {}  # Phần của bộ cài -> {file bị sửa: dấu của đúng bản đang thấy}.
        self.accepted = accepted(self.home)
        self.places = {}  # Mã mục -> thư mục; trang chỉ được mở những thư mục này.
        catalog, _ = read_json(HERE/'catalog.json')
        self.catalog = {k: v if isinstance(v, dict) else {} for k in ('skills', 'packs') for v in [(catalog or {}).get(k)]}

    def show(self, path):
        path = Path(path)
        try:
            return ('~/' + path.relative_to(self.home).as_posix()).removesuffix('/.')
        except ValueError:
            return str(path)

    def place(self, path):
        """Đăng ký một vị trí và trả thông tin hiển thị."""
        path = Path(path)
        folder = path if os.path.isdir(path) else path.parent
        key = hashlib.sha256(str(path).encode('utf-8', 'surrogatepass')).hexdigest()[:16]
        if os.path.isdir(folder):
            self.places[key] = folder
        return {'id': key, 'path': self.show(path), 'full': str(path), 'exists': os.path.exists(path), 'openable': os.path.isdir(folder)}

    def check(self, state, roots, part):
        """So từng file với mã băm đã lưu lúc cài. Chỉ mở file trong thư mục của bộ cài, dù sổ ghi gì."""
        files = state.get('managed_files')
        if not isinstance(files, dict) or not files:
            return None
        result = {'total': len(files), 'ok': 0, 'accepted': [], 'modified': [], 'missing': [], 'unknown': []}
        for rel, expected in sorted(files.items()):
            if not safe_rel(rel) or not rel.startswith(tuple(r+'/' for r in roots)):
                result['unknown'].append(rel)
                continue
            path = self.home/rel
            try:
                info = os.lstat(path) if os.path.lexists(path) else None
                if info is None:
                    result['missing'].append(rel)
                elif any(is_link(p) for p in path.parents if self.home in p.parents):
                    result['unknown'].append(rel)
                else:
                    # Liên kết thì chỉ nhớ nó trỏ đi đâu, không đọc nội dung ở đích.
                    seen = ('link:'+os.readlink(path) if is_link(path) else hashlib.sha256(path.read_bytes()).hexdigest() if stat.S_ISREG(info.st_mode) else None)
                    if seen == expected:
                        result['ok'] += 1
                        continue
                    if seen:
                        self.changed.setdefault(part, {})[rel] = seen
                    result['accepted' if seen and self.accepted.get(rel) == seen else 'modified'].append(rel)
            except OSError:
                result['unknown'].append(rel)
        return result

    def pack_version(self, folder):
        data, _ = read_json(folder/'pack.json')
        value = (data or {}).get('version')
        return value if isinstance(value, str) else None

    def agent(self, runtime):
        layout = AGENTS[runtime]
        state, status = read_json(self.home/layout['state'])
        result = {'id': runtime, 'name': layout['name'], 'installed': status != 'missing', 'readable': status == 'ok',
                  'version': None, 'files': None, 'packs': [], 'unmanaged_packs': [], 'skipped': {}, 'installed_at': None,
                  'restore': False, 'company': None, 'orphan': False}
        if status == 'missing':
            result['orphan'] = os.path.lexists(self.home/layout['base']/'safety-floor.md')
            return result, set(), set()
        state = state or {}
        version = state.get('ba_ai_os_version')
        # Sổ thiếu các mục này thì doctor cũng coi là hỏng.
        files = self.check(state, (layout['base'], layout['skills']), runtime+'/kit') if isinstance(version, str) and isinstance(state.get('enabled_packs'), list) else None
        result['readable'] = files is not None
        if files is None:
            return result, set(), set()
        managed = set(state['managed_files'])
        result.update(files=files, version=version,
                      installed_at=modified(self.home/layout['state']))
        skipped = state.get('skipped_skills')
        result['skipped'] = {str(k): SKIPPED.get(str(v), 'chưa rõ lý do') for k, v in skipped.items()} if isinstance(skipped, dict) else {}
        backup = state.get('last_backup_dir')
        result['restore'] = safe_rel(backup) and os.path.isdir(self.home/backup)
        enabled = [n for n in state['enabled_packs'] if isinstance(n, str)]
        root = self.home/layout['base']/'packs'
        result['packs'] = [{'name': n, 'version': self.pack_version(root/n)} for n in enabled if safe_rel(n)]
        try:
            present = sorted(p.name for p in root.iterdir() if os.path.isdir(p) and not p.name.startswith(('.', '__')))
        except OSError:
            present = []
        result['unmanaged_packs'] = [n for n in present if n not in enabled]
        company, company_status = read_json(self.home/layout['company_state'])
        company_managed = set()
        if company_status != 'missing':
            company_files = self.check(company or {}, (layout['company'], layout['skills']), runtime+'/company')
            company_managed = set((company or {}).get('managed_files') or ()) if company_files else set()
            packs = self.home/layout['company']/'packs'
            names = sorted({r.split('/packs/', 1)[1].split('/')[0] for r in company_managed if '/packs/' in r})
            result['company'] = {'readable': company_files is not None, 'files': company_files,
                                 'packs': [{'name': n, 'version': self.pack_version(packs/n)} for n in names]}
        return result, managed, company_managed

    def habits(self):
        """Skill do habit-to-skill tạo, theo sổ riêng của nó."""
        try:
            return {p.stem for p in (self.home/'.ai-os/user-skills/.installed').glob('*.json')}
        except OSError:
            return set()

    def skills(self, managed, company_managed, checks, tokens):
        """Gộp skill theo tên. Nguồn gốc lấy từ sổ quản lý, không suy từ tiền tố ba-."""
        folders = {}
        for runtime, layout in AGENTS.items():
            for folder in (layout['skills'], *layout['also']):
                folders.setdefault(folder, []).append(runtime)
        habits = self.habits()
        secret = {os.path.realpath(self.home/t['path'][2:]) for t in tokens}
        items = {}
        for folder, runtimes in folders.items():
            try:
                entries = sorted((self.home/folder).iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.name.startswith('.'):
                    continue
                link = is_link(entry)
                document = entry/'SKILL.md'
                blocked = False
                try:
                    regular = stat.S_ISREG(os.stat(document).st_mode)
                except (FileNotFoundError, NotADirectoryError):
                    regular = False
                except OSError:
                    regular, blocked = False, True
                if not (link or regular or blocked):
                    continue
                prefix = folder + '/' + entry.name + '/'
                source = ('kit' if any(r.startswith(prefix) for r in managed) else
                          'company' if any(r.startswith(prefix) for r in company_managed) else
                          'habit' if entry.name in habits and not link else 'external')
                place = dict(self.place(entry), agents=[AGENTS[r]['name'] for r in runtimes], source=source, link=None, condition=None)
                if link:
                    try:
                        place['link'] = self.show(entry.resolve()) if os.path.exists(entry) else None
                    except (OSError, RuntimeError):
                        pass
                    place['condition'] = 'unknown' if blocked else 'linked' if os.path.exists(entry) else 'broken'
                elif source in ('kit', 'company'):
                    place['condition'] = next((k for k in ('missing', 'modified', 'unknown', 'accepted') if any(r.startswith(prefix) for r in checks[k])), 'ok')
                elif blocked:
                    place['condition'] = 'unknown'
                item = items.setdefault(entry.name, {'name': entry.name, 'places': [], 'description': None})
                item['places'].append(place)
                if item['description'] is None and os.path.realpath(document) not in secret:
                    item['description'] = frontmatter(head(document)).get('description') or None
        for name, item in items.items():
            sources = {p['source'] for p in item['places']}
            item['source'] = next(s for s in ('kit', 'company', 'habit', 'external') if s in sources)
            item['guide'] = self.catalog['skills'].get(name) if name.startswith('ba-') else None
        guided = list(self.catalog['skills'])
        return sorted(items.values(), key=lambda i: (('kit', 'company', 'habit', 'external').index(i['source']),
                                                     guided.index(i['name']) if i['guide'] else len(guided), i['name']))

    def company(self):
        """Phần khai báo do bộ công ty cài kèm; bộ chung không biết trước nội dung này."""
        broken = {}
        for layout in AGENTS.values():
            data, status = read_json(self.home/layout['company']/'presets/panel.json')
            if status == 'ok' and data.get('schema') == 1:
                return data
            if status != 'missing':
                broken = {'broken': True}
        return broken

    def tokens(self, company):
        result = []
        for spec in as_list(company.get('tokens')):
            path = spec.get('path') if isinstance(spec, dict) else None
            if not isinstance(path, str) or not path.startswith('~/') or not safe_rel(path[2:]):
                continue
            target = self.home/path[2:]
            item = dict(self.place(target), label=str(spec.get('label') or 'Token'), used_by=[str(n) for n in as_list(spec.get('used_by'))],
                        help=str(spec.get('help') or ''), saved=None, empty=None, permission='missing', warnings=[])
            # Chỉ dùng thông tin file. Không có lệnh mở file nào ở đây.
            try:
                info = os.lstat(target)
            except OSError:
                info = None
            item['exists'] = info is not None
            if info is not None:
                item.update(saved=moment(info.st_mtime), empty=info.st_size == 0)
                item['permission'] = ('unknown' if os.name != 'posix' or is_link(target) else
                                      'private' if not info.st_mode & 0o077 else 'open')
                if is_link(target):
                    item['warnings'].append('File token là liên kết tới nơi khác.')
                if item['empty']:
                    item['warnings'].append('File token đang trống.')
                if item['permission'] == 'open':
                    item['warnings'].append('Tài khoản khác trên máy có thể đọc file này.')
            if 'onedrive' in str(target).casefold():
                item['warnings'].append('File nằm trong OneDrive nên có thể bị đồng bộ lên mạng.')
            if os.path.lexists(str(target)+'.txt'):
                item['warnings'].append('Có thêm một file cùng tên đuôi .txt, có thể do Notepad tự thêm đuôi.')
            result.append(item)
        return result

    def consent(self, runtime):
        """Quyền đọc lịch sử chat của habit-to-skill, riêng từng agent."""
        script = self.home/AGENTS[runtime]['base']/'packs/habit-to-skill/habit_scan.py'
        if not os.path.isfile(script):
            return None
        base = self.home/'.ai-os/habit-to-skill'
        path = base/runtime/'state.json'
        if runtime == 'claude-code' and not os.path.lexists(path):
            path = base/'state.json'
        state, status = read_json(path)
        if state and (not isinstance(state.get('decisions', {}), dict) or
                      (state.get('schema') != 1 if path.parent == base else state.get('agent') != runtime)):
            state, status = None, 'unreadable'  # Cùng điều kiện với habit_scan.load_state.
        running = {r for r, names in AGENT_ENV.items() if any(self.environ.get(n) for n in names)}
        blocked = ('Trang đang được mở từ một agent khác. Hãy mở bằng biểu tượng rồi đổi.' if running - {runtime} else None)
        since = (state or {}).get('consent_date')
        return {'agent': runtime, 'name': AGENTS[runtime]['name'], 'readable': status != 'unreadable',
                'on': bool(state and state.get('consent') is True), 'since': since if isinstance(since, str) else None, 'blocked': blocked}

    def locations(self, agents, tokens):
        groups = []
        def group(title, note, rows):
            groups.append({'title': title, 'note': note, 'rows': [dict(self.place(p), label=label) for label, p in rows]})
        on = [a['id'] for a in agents if a['installed']]
        guides = []; readmes = []; states = []; packs = []
        for r in on:
            layout, name = AGENTS[r], AGENTS[r]['name']
            guides.append((f'Quy tắc an toàn · {name}', self.home/layout['base']/'safety-floor.md'))
            company = self.home/layout['company']/'CLAUDE.company.md'
            if os.path.isfile(company):
                guides.append((f'Hướng dẫn của công ty · {name}', company))
            guides.append((f'Thư mục skill · {name}', self.home/layout['skills']))
            packs.append((f'Công cụ · {name}', self.home/layout['base']/'packs'))
            if os.path.isdir(self.home/layout['company']/'packs'):
                packs.append((f'Công cụ của công ty · {name}', self.home/layout['company']/'packs'))
            states.append((f'Sổ cài đặt · {name}', self.home/layout['state']))
        if on:
            root = self.home/AGENTS[on[0]]['base']/'packs'
            try:
                found = sorted(root.glob('*/README.md'))
            except OSError:
                found = []
            readmes = [((self.catalog['packs'].get(p.parent.name) or {}).get('title', p.parent.name), p) for p in found]
        own = [(f'Hướng dẫn riêng · {AGENTS[r]["name"]}', self.home/AGENTS[r]['guide']) for r in AGENTS if os.path.isfile(self.home/AGENTS[r]['guide'])]
        group('Hướng dẫn cho AI', 'File và thư mục hướng dẫn mà AI đọc khi làm việc.', guides)
        group('Tài liệu cho người đọc', 'Cách dùng từng công cụ.', readmes)
        group('File hướng dẫn riêng của bạn', 'Bộ cài không sửa các file này.', own)
        group('Công cụ', 'Các chương trình nhỏ mà skill gọi tới.', packs)
        group('Sổ cài đặt và dữ liệu', 'Ghi lại file nào do bộ cài thêm vào, để gỡ hoặc quay lại đúng.', [
            *states, ('Bản sao lưu, bộ nhớ và dữ liệu khác', self.home/'.ai-os')])
        return [g for g in groups if g['rows']]

    def attention(self, agents, tokens, company, consent):
        """Việc cần xử lý, mỗi việc kèm một bước cụ thể."""
        result = []
        def add(level, text, step, page='setup', **more):
            result.append({'level': level, 'text': text, 'step': step, 'page': page, **more})
        installed = [a for a in agents if a['installed']]
        lost = [a for a in agents if a['orphan']]
        for a in lost:
            add('error', f'{a["name"]}: còn file của bộ cài nhưng mất sổ cài đặt, nên chưa biết tình trạng.', 'Mở thư mục bộ cài bằng agent rồi nhắn: "Kiểm tra bộ cài và cài lại giúp tôi, cho tôi xem trước thay đổi."')
        if not self.catalog['skills']:
            add('error', 'Không đọc được danh mục skill của bảng điều khiển.', 'Mở thư mục bộ cài bằng agent rồi nhắn: "Đồng bộ lại bộ cài, cho tôi xem trước thay đổi."')
        if company.get('broken'):
            add('error', 'Không đọc được phần khai báo của công ty (panel.json) nên trang có thể thiếu token và công cụ.', 'Mở thư mục bộ cài của công ty rồi nhắn agent: "Kiểm tra phần công ty của bộ cài và giải thích kết quả."')
        if not installed and not lost:
            add('error', 'Chưa thấy bộ cài trên agent nào.', 'Mở thư mục bộ cài bằng agent rồi nhắn: "Cài bộ này giúp tôi, cho tôi xem trước những file sẽ thêm."')
        for a in installed:
            if not a['readable']:
                add('error', f'{a["name"]}: không đọc được sổ cài đặt nên chưa biết tình trạng.', f'Mở thư mục bộ cài rồi nhắn agent: "Kiểm tra bộ cài trên {a["name"]} và giải thích kết quả."')
                continue
            for part, label, files in (('kit', '', a['files']), ('company', ' (phần công ty)', (a['company'] or {}).get('files'))):
                if files and files['missing']:
                    add('error', f'{a["name"]}{label}: thiếu {len(files["missing"])} file.', f'Mở thư mục bộ cài rồi nhắn agent: "Đồng bộ lại bộ cài trên {a["name"]}, cho tôi xem trước thay đổi."')
                if files and files['modified']:
                    add('warn', f'{a["name"]}{label}: {len(files["modified"])} file khác với lúc cài.', f'Bạn tự sửa thì bấm bỏ qua, bảng chỉ nhắc lại khi file đổi tiếp. Nếu không, mở thư mục bộ cài bằng agent rồi nhắn: "Kiểm tra file bị sửa trong bộ cài trên {a["name"]}, cho tôi xem trước khi khôi phục."',
                        accept=f'{a["id"]}/{part}', files=files['modified'])
                if files and files['unknown']:
                    add('warn', f'{a["name"]}{label}: {len(files["unknown"])} file chưa kiểm tra được.', 'Kiểm tra quyền đọc thư mục của agent này.')
            if a['company'] and not a['company']['readable']:
                add('error', f'{a["name"]}: không đọc được sổ cài đặt của phần công ty.', 'Mở thư mục bộ cài của công ty rồi nhắn agent: "Kiểm tra phần công ty của bộ cài và giải thích kết quả."')
            for name, reason in a['skipped'].items():
                prefix = AGENTS[a['id']]['skills']+'/'+name+'/'
                own = reason == SKIPPED['user_edit'] and any(r.startswith(prefix) for r in a['files']['accepted']) and not any(r.startswith(prefix) for r in a['files']['modified'])
                add('info' if own else 'warn', f'{a["name"]}: skill {name} chưa được cập nhật vì {reason}.', 'Giữ bản của bạn, hoặc đổi tên nó rồi cài lại để nhận bản mới.')
            for name in a['unmanaged_packs']:
                add('info', f'{a["name"]}: công cụ {name} có trên máy nhưng bộ cài không quản lý.', 'Vẫn dùng được, nhưng bộ cài không kiểm tra và không gỡ công cụ này.')
        versions = {a['version'] for a in installed if a['version']}
        if len(versions) > 1:
            add('warn', 'Các agent đang ở phiên bản khác nhau: ' + ', '.join(f'{a["name"]} {a["version"]}' for a in installed if a['version']) + '.', 'Mở thư mục bộ cài bằng agent rồi nhắn: "Đồng bộ bộ cài cho tất cả agent về cùng một phiên bản, cho tôi xem trước thay đổi."')
        for c in consent:
            if not c['readable']:
                add('error', f'{c["name"]}: không đọc được trạng thái quyền đọc lịch sử chat.', 'Nhắn agent: "Trạng thái của habit-to-skill bị hỏng, tắt quyền, xóa dữ liệu của nó rồi bật lại giúp tôi."')
        for t in tokens:
            if not t['exists']:
                add('info', f'{t["label"]}: chưa có file ở vị trí mặc định.', t['help'] or 'Chỉ cần khi bạn dùng công cụ này.')
            for warning in t['warnings']:
                add('warn', f'{t["label"]}: {warning}', f'Nhắn agent: "Kiểm tra quyền và vị trí của file {t["path"]}, chỉ cho tài khoản của tôi đọc, đừng mở nội dung file."', 'setup/tokens')
        for a in installed:
            if a['company'] and os.path.isfile(self.home/AGENTS[a['id']]['company']/'CLAUDE.company.md'):
                text = head(self.home/AGENTS[a['id']]['guide'], 1024*1024)
                if 'CLAUDE.company.md' not in (text or ''):
                    add('info', f'{a["name"]}: chưa thấy hướng dẫn của công ty trong file hướng dẫn chung.', 'Nếu dự án của bạn cũng chưa nhắc tới, nhắn agent: "Thêm CLAUDE.company.md của bộ cài vào file hướng dẫn chung giúp tôi."')
        order = ('error', 'warn', 'info')
        # Cùng một việc ở nhiều agent thì gộp thành một dòng.
        merged = {}
        for item in result:
            name, sep, rest = item['text'].partition(': ')
            key = (item['level'], rest, item['step']) if sep and name in {a['name'] for a in agents} else (item['level'], item['text'], '')
            if key in merged and key[2]:
                merged[key]['text'] = merged[key]['text'].replace(': ' + rest, ', ' + name + ': ' + rest)
            else:
                merged.setdefault(key, item)
        return sorted(merged.values(), key=lambda i: order.index(i['level']))

    def packs(self, agents, company, skills):
        extra = {p['name']: p for p in as_list(company.get('packs')) if isinstance(p, dict) and isinstance(p.get('name'), str)}
        found = {}
        for a in agents:
            for origin, rows in (('kit', a['packs']), ('external', [{'name': n, 'version': None} for n in a['unmanaged_packs']]),
                                 ('company', (a['company'] or {}).get('packs', []))):
                for row in rows:
                    item = found.setdefault(row['name'], {'name': row['name'], 'origin': origin, 'agents': [], 'versions': []})
                    if a['name'] not in item['agents']:
                        item['agents'].append(a['name'])
                    if row['version'] and row['version'] not in item['versions']:
                        item['versions'].append(row['version'])
        for name, item in found.items():
            about = (extra if item['origin'] == 'company' else self.catalog['packs']).get(name) or {}
            # Thiếu khai báo thì nói chưa rõ, không mặc định là an toàn.
            item.update(title=str(about.get('title') or name), about=str(about.get('about') or ''),
                        **{k: about.get(k) if isinstance(about.get(k), bool) else None for k in ('network', 'history', 'external_write')})
            item['used_by'] = [s['name'] for s in skills if s['guide'] and name in s['guide'].get('packs', ())]
        return sorted(found.values(), key=lambda p: (('kit', 'company', 'external').index(p['origin']), p['title']))

    def collect(self):
        self.places = {}; self.changed = {}
        agents = []; managed = set(); company_managed = set(); checks = {k: set() for k in ('missing', 'modified', 'unknown', 'accepted')}
        for runtime in AGENTS:
            data, own, theirs = self.agent(runtime)
            agents.append(data); managed |= own; company_managed |= theirs
            for files in (data['files'], (data['company'] or {}).get('files')):
                for key in checks:
                    checks[key].update((files or {}).get(key, ()))
        company = self.company()
        tokens = self.tokens(company)
        skills = self.skills(managed, company_managed, checks, tokens)
        consent = [c for c in map(self.consent, AGENTS) if c]
        return {'checked_at': datetime.now().astimezone().isoformat(timespec='seconds'), 'agents': agents, 'skills': skills,
                'packs': self.packs(agents, company, skills), 'tokens': tokens, 'company': bool(company) or any(a['company'] for a in agents),
                'consent': consent, 'locations': self.locations(agents, tokens),
                'attention': self.attention(agents, tokens, company, consent)}

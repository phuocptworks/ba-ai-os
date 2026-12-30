# SPDX-License-Identifier: MIT
"""Cài bằng copy, bảo vệ thay đổi của người dùng và rollback theo snapshot."""
import sys
sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import stat
import sys
import tempfile
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from check_env import check_environment, claude_version, agy_version, codex_version
from core.pack_schema import load_pack

VERSION = '1.2.0'
RUNTIME_LAYOUTS = {
    'claude-code': {
        'base_dir': '.claude/ba-ai-os',
        'skills_dir': '.claude/skills',
        'settings_file': '.claude/settings.json',
        'state_file': '.ai-os/managed-state.json',
        'backups_dir': '.ai-os/backups',
    },
    'antigravity': {
        'base_dir': '.gemini/ba-ai-os',
        'skills_dir': '.gemini/config/skills',
        'settings_file': '.gemini/ba-ai-os/settings.json',
        'state_file': '.ai-os/managed-state-antigravity.json',
        'backups_dir': '.ai-os/backups-antigravity',
    },
    # Codex đọc skill người dùng ở ~/.agents/skills, không phụ thuộc CODEX_HOME.
    # config.toml, hooks.json và AGENTS.md của người dùng không thuộc phạm vi quản lý.
    'codex': {
        'base_dir': '.codex/ba-ai-os',
        'skills_dir': '.agents/skills',
        'settings_file': '.codex/ba-ai-os/settings.json',
        'state_file': '.ai-os/managed-state-codex.json',
        'backups_dir': '.ai-os/backups-codex',
    },
}
# 'both' giữ nghĩa cũ để profile đã có không tự cài thêm runtime mới.
RUNTIME_GROUPS = {
    'both': ('claude-code', 'antigravity'),
    'all': tuple(RUNTIME_LAYOUTS),
}
DEFAULTS = ['local-memory', 'test-data-factory', 'csv-json-tracker', 'office-docs', 'spec-validators', 'control-panel']
MANAGED_KEY = 'ba_ai_os_managed'
CORE_SKILLS = ('ba-requirement-spec', 'ba-work-item-intake', 'ba-backlog-audit',
               'ba-verify-and-demo', 'ba-weekly-status',
               'ba-discovery-and-options', 'ba-meeting-to-action',
               'ba-change-impact', 'ba-api-ui-blueprint', 'ba-memory')


SKILL_PACKS = {
    'ba-memory': ('local-memory',),
    'ba-requirement-spec': ('office-docs', 'spec-validators'),
    'ba-work-item-intake': ('csv-json-tracker',),
    'ba-backlog-audit': ('csv-json-tracker', 'office-docs'),
    'ba-verify-and-demo': ('test-data-factory', 'office-docs', 'spec-validators'),
    'ba-weekly-status': ('local-memory', 'office-docs'),
    'ba-discovery-and-options': ('local-memory', 'office-docs'),
    'ba-meeting-to-action': ('local-memory', 'office-docs'),
    'ba-change-impact': ('office-docs', 'spec-validators'),
    'ba-api-ui-blueprint': ('spec-validators', 'office-docs'),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.ba-os-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def safe_path(root, relative):
    rel = Path(relative)
    if rel.is_absolute() or '..' in rel.parts:
        raise ValueError('Đường dẫn vượt phạm vi quản lý')
    target = root / rel
    # Từ chối cả symlink trong root để tránh ghi đè qua tên khác.
    current = target
    while current != root:
        if current.is_symlink():
            raise ValueError('Không ghi qua symlink: ' + relative)
        current = current.parent
    target.resolve().relative_to(root.resolve())
    return target


def valid_name(name):
    return (isinstance(name, str) and bool(name) and name != '.' and '..' not in name
            and not any(c in name for c in '/\\:') and not any(ord(c) < 33 for c in name))


def names(value, label, local_skill=False):
    if (not isinstance(value, list) or any(not valid_name(n) for n in value)
            or len(value) != len(set(value))):
        raise ValueError(label + ' phải là danh sách tên duy nhất, an toàn và không trùng core skill')
    # Chặn cả alias tên trên filesystem không phân biệt hoa/thường của Windows.
    if local_skill and (any(n.endswith('.') or n.casefold() in CORE_SKILLS for n in value)
                        or len(value) != len({n.casefold() for n in value})):
        raise ValueError(label + ' phải là danh sách tên duy nhất, an toàn và không trùng core skill')
    return value


def runtimes(profile=None, runtime=None):
    profile = profile or {}
    selected = runtime if runtime is not None else profile.get('runtimes', profile.get('runtime', 'claude-code'))
    if isinstance(selected, str):
        selected = list(RUNTIME_GROUPS.get(selected, (selected,)))
    if (not isinstance(selected, list) or not selected or any(not isinstance(r, str) or r not in RUNTIME_LAYOUTS for r in selected)
            or len(selected) != len(set(selected))):
        raise ValueError('Runtime phải là claude-code, antigravity, codex, both hoặc all')
    return selected


def run_independently(selected, action):
    errors = []
    for runtime in selected:
        try:
            action(runtime)
        except Exception as exc:
            errors.append(runtime + ': ' + str(exc))
    if errors:
        raise ValueError('; '.join(errors))


def is_managed_path(relative, runtime='claude-code', managed_local_skills=()):
    if not isinstance(relative, str) or not relative or '\\' in relative or any(ord(c) < 32 for c in relative):
        return False
    parts = relative.split('/')
    if any(p in {'', '.', '..'} or ':' in p for p in parts):
        return False
    layout = RUNTIME_LAYOUTS[runtime]
    if relative == layout['settings_file']:
        return False
    if relative.startswith(layout['base_dir'] + '/'):
        return True
    prefix = layout['skills_dir'] + '/'
    if not relative.startswith(prefix):
        return False
    suffix = relative[len(prefix):].split('/')
    return len(suffix) >= 2 and suffix[0] in (*CORE_SKILLS, *managed_local_skills)


def managed_relative(relative, runtime='claude-code', managed_local_skills=()):
    if not is_managed_path(relative, runtime, managed_local_skills):
        raise ValueError('Target không thuộc phạm vi quản lý ba-ai-os')
    return relative


def skill_name(relative, runtime='claude-code', managed_local_skills=()):
    managed_relative(relative, runtime, managed_local_skills)
    prefix = RUNTIME_LAYOUTS[runtime]['skills_dir'] + '/'
    return relative[len(prefix):].split('/')[0] if relative.startswith(prefix) else None


def prune_managed(home, relatives, runtime='claude-code', managed_local_skills=()):
    layout = RUNTIME_LAYOUTS[runtime]
    for rel in sorted(relatives, reverse=True):
        managed_relative(rel, runtime, managed_local_skills)
        name = skill_name(rel, runtime, managed_local_skills)
        boundary = home / (layout['skills_dir'] + '/' + name if name else layout['base_dir'])
        current = safe_path(home, rel).parent
        while current == boundary or boundary in current.parents:
            try:
                current.rmdir()
            except OSError:
                break
            if current == boundary:
                break
            current = current.parent


def checked_local_skills(state):
    return names(state.get('managed_local_skills', []), 'managed_local_skills', local_skill=True)


def checked_hashes(state, runtime='claude-code'):
    if state.get('runtime', runtime) != runtime:
        raise ValueError('State không thuộc runtime đã chọn')
    local_skills = checked_local_skills(state)
    records = state.get('managed_files', {})
    if not isinstance(records, dict):
        raise ValueError('managed_files phải là object')
    for relative, value in records.items():
        managed_relative(relative, runtime, local_skills)
        if not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
            raise ValueError('Managed hash không hợp lệ')
    return records


def load_json(path, default=None):
    if not path.exists():
        return {} if default is None else default
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError('JSON gốc phải là object: ' + path.name)
    return value


PROFILE_KEYS = {'runtime', 'runtimes', 'enabled_packs', 'sync_mode', 'local_packs', 'local_skills'}


def read_profile(repo, optional=False):
    target = safe_path(repo, 'local/profile.toml')
    if optional and not target.exists():
        return {}
    profile = tomllib.loads(target.read_text(encoding='utf-8'))
    if set(profile) - PROFILE_KEYS:
        raise ValueError('Profile có khóa chưa hỗ trợ; giữ nguyên file')
    return profile


def profile_expression(text, key):
    """Tìm biểu thức TOML ở đầu file; giữ nguyên chuỗi và comment khi nâng cấp."""
    pattern = r'^[ \t]*(?:' + '|'.join(re.escape(k) for k in (key, '"' + key + '"', "'" + key + "'")) + r')[ \t]*=[ \t]*'
    match = re.search(pattern, text, re.MULTILINE)
    if not match:
        return None
    start = match.end()
    depth, quote, escaped, comment = 0, None, False, False
    last = start
    for i in range(start, len(text)):
        c = text[i]
        if comment:
            if c != '\n':
                continue
            comment = False
        elif quote:
            if escaped:
                escaped = False
            elif c == '\\' and quote == '"':
                escaped = True
            elif c == quote:
                quote = None
            last = i + 1
            continue
        elif c == '#':
            comment = True
            if depth == 0:
                break
            continue
        elif c in "\"'":
            quote = c
        elif c in '[{':
            depth += 1
        elif c in ']}':
            depth -= 1
        if c == '\n' and depth == 0:
            break
        if not c.isspace():
            last = i + 1
    return start, last


def update_profile(text, key, value, additions=()):
    span = profile_expression(text, key)
    if span is None:
        if text and not text.endswith('\n'):
            text += '\n'
        return text + key + ' = ' + json.dumps(value, ensure_ascii=False) + '\n'
    start, end = span
    if additions:
        # Chèn trước dấu ] đóng, kể cả khi danh sách có comment và dấu phẩy cuối.
        close = end - 1
        before = text[start + 1:close]
        tokens = [m for m in re.finditer(r'"(?:\\.|[^"\\])*"|\'[^\']*\'|#[^\n]*|[^\s]', before)
                  if not m[0].startswith('#')]
        if tokens and tokens[-1][0] != ',':
            position = start + 1 + tokens[-1].end()
            text = text[:position] + ',' + text[position:]
            close += 1
        rendered = ', '.join(json.dumps(n, ensure_ascii=False) for n in additions)
        if '\n' in before:
            line_start = text.rfind('\n', start, close) + 1
            if text[line_start:close].strip():
                insertion = '\n  ' + rendered + ',\n'
            else:
                close = line_start
                insertion = '  ' + rendered + ',\n'
        else:
            insertion = (' ' if before.strip() else '') + rendered
        return text[:close] + insertion + text[close:]
    return text[:start] + json.dumps(value, ensure_ascii=False) + text[end:]


def init(repo, upgrade_profile=False, runtime=None):
    target = safe_path(repo, 'local/profile.toml')
    exists = target.exists()
    if runtime is not None:
        runtimes(runtime=runtime)
    if not exists:
        profile = {'runtime': runtime or 'claude-code', 'enabled_packs': list(DEFAULTS), 'sync_mode': 'copy',
                   'local_packs': [], 'local_skills': []}
        rendered = ''.join(k + ' = ' + json.dumps(v, ensure_ascii=False) + '\n' for k, v in profile.items())
    else:
        profile = read_profile(repo)
        rendered = target.read_text(encoding='utf-8')
        if upgrade_profile:
            if (not isinstance(profile.get('sync_mode'), str)
                    or 'runtime' in profile and not isinstance(profile['runtime'], str)
                    or not {'runtime', 'runtimes'} & profile.keys()):
                raise ValueError('Profile thiếu hoặc sai kiểu runtime/sync_mode; giữ nguyên file')
            if 'runtimes' in profile:
                runtimes(profile)
            packs = names(profile.get('enabled_packs'), 'enabled_packs')
            for key in ('local_packs', 'local_skills'):
                names(profile.get(key, []), key, local_skill=key == 'local_skills')
            missing = [p for p in DEFAULTS if p not in packs]
            if missing:
                rendered = update_profile(rendered, 'enabled_packs', packs + missing, additions=missing)
        if runtime is not None:
            key = 'runtimes' if 'runtimes' in profile else 'runtime'
            rendered = update_profile(rendered, key, runtimes(runtime=runtime) if key == 'runtimes' else runtime)
            if key == 'runtimes' and 'runtime' in profile:
                rendered = update_profile(rendered, 'runtime', runtime)
    # Parse lại trước khi ghi để lỗi nâng cấp không làm hỏng profile hiện có.
    tomllib.loads(rendered)
    if not exists or upgrade_profile or runtime is not None:
        atomic_write(target, rendered.encode('utf-8'))
    demo = repo / 'sample-project'
    if not demo.exists():
        demo.mkdir()
        atomic_write(demo / 'README.md', '# Dự án mẫu\n\nDùng local-memory để ghi Facts, Assumptions và Recommendations.\n'.encode())
    if not (demo / 'issues.csv').exists():
        atomic_write(demo / 'issues.csv', 'id,title,owner\n1,Kiểm tra dữ liệu,\n'.encode('utf-8-sig'))
    print('OK: profile và sample-project đã sẵn sàng.')


def copy_sources(directory, prefix, files):
    for source in sorted(directory.rglob('*')):
        if source.is_symlink():
            raise ValueError('Nguồn chứa symlink')
        if source.is_file() and '__pycache__' not in source.parts and source.suffix != '.pyc':
            files[prefix + '/' + source.relative_to(directory).as_posix()] = source.read_bytes()


def desired(repo, runtime=None):
    profile = read_profile(repo)
    selected = runtimes(profile, runtime)
    if len(selected) != 1 or profile.get('sync_mode') != 'copy':
        raise ValueError('desired cần một runtime và sync_mode = copy')
    runtime = selected[0]
    profile = dict(profile, runtime=runtime)
    packs = names(profile.get('enabled_packs'), 'enabled_packs')
    local_packs = names(profile.get('local_packs', []), 'local_packs')
    local_skills = names(profile.get('local_skills', []), 'local_skills', local_skill=True)
    profile.update(local_packs=local_packs, local_skills=local_skills)
    layout = RUNTIME_LAYOUTS[runtime]
    files = {layout['base_dir'] + '/safety-floor.md': safe_path(repo, 'core/safety-floor.md').read_bytes()}
    bindings = {}
    for personal, selection in ((False, packs), (True, local_packs)):
        for name in selection:
            directory = safe_path(repo, ('local/packs/' if personal else 'packs/tools/') + name)
            # Kiểm symlink trước khi đọc metadata.
            pack_files = {}
            destination = layout['base_dir'] + ('/local-packs/' if personal else '/packs/') + name
            copy_sources(directory, destination, pack_files)
            validated = load_pack(directory, runtime=runtime, allow_local=personal)
            for warning in validated['warnings']:
                print(warning)
            bindings[('local-packs/' if personal else '') + name] = validated['adapter']
            files.update(pack_files)
            for skill in validated['pack']['skills']:
                if not safe_path(directory, skill).is_file():
                    raise ValueError('Thiếu skill đã khai báo')
    for personal, selection in ((False, CORE_SKILLS), (True, local_skills)):
        for name in selection:
            directory = safe_path(repo, ('local/skills/' if personal else 'core/skills/') + name)
            if not safe_path(directory, 'SKILL.md').is_file():
                raise ValueError('Thiếu skill: ' + name)
            skill_files = {}
            copy_sources(directory, layout['skills_dir'] + '/' + name, skill_files)
            for rel, data in skill_files.items():
                if not personal and runtime != 'claude-code' and rel.endswith('.md'):
                    # Chỉ đổi đường dẫn cài đặt trong bản copy; nguồn routing giữ nguyên.
                    data = data.replace(b'~/.claude/ba-ai-os/', b'~/' + layout['base_dir'].encode() + b'/')
                files[rel] = data
    for rel in files:
        managed_relative(rel, runtime, local_skills)
    return profile, files, bindings


def snapshot(home, paths, runtime='claude-code'):
    base = safe_path(home, RUNTIME_LAYOUTS[runtime]['backups_dir'])
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    directory = base / stamp
    directory.mkdir(parents=True)
    records = {}
    for index, rel in enumerate(sorted(paths)):
        path = safe_path(home, rel)
        if path.exists() and not path.is_file():
            raise ValueError('Target phải là file: ' + rel)
        record = {'existed': path.exists()}
        if path.exists():
            filename = str(index) + '.bin'
            data = path.read_bytes()
            atomic_write(directory / filename, data)
            record.update(blob=filename, sha256=sha(data), mode=stat.S_IMODE(path.stat().st_mode))
        records[rel] = record
    atomic_write(directory / 'snapshot.json', encoded(records))
    return directory


def prune_backups(home, runtime='claude-code'):
    """Giữ năm snapshot mới nhất và snapshot mà state đang trỏ tới."""
    layout = RUNTIME_LAYOUTS[runtime]
    try:
        base = safe_path(home, layout['backups_dir'])
        state = load_json(safe_path(home, layout['state_file']))
        active = state.get('last_backup_dir')
        if not base.is_dir():
            return
        candidates = []
        for p in base.iterdir():
            if p.is_symlink() or not p.is_dir() or not re.fullmatch(r'\d{8}T\d{12}Z', p.name):
                continue
            if not (p / 'snapshot.json').is_file() or any(c.is_symlink() for c in p.rglob('*')):
                continue
            candidates.append(p)
        for p in sorted(candidates, reverse=True)[5:]:
            if p.relative_to(home).as_posix() != active:
                try:
                    shutil.rmtree(p)
                except OSError:
                    continue
    except (OSError, ValueError):
        # Dọn cache là best effort; không làm hỏng sync đã thành công.
        pass


def rollback(home, _recovery_paths=(), runtime=None, repo=None):
    profile = read_profile(repo, optional=True) if repo is not None else {}
    run_independently(runtimes(profile, runtime),
                      lambda rt: rollback_runtime(home, _recovery_paths, rt))


def rollback_runtime(home, _recovery_paths=(), runtime='claude-code'):
    layout = RUNTIME_LAYOUTS[runtime]
    settings_file, state_file = layout['settings_file'], layout['state_file']
    state_path = safe_path(home, state_file)
    state = load_json(state_path)
    relative = state.get('last_backup_dir')
    if not relative or not relative.startswith(layout['backups_dir'] + '/'):
        raise ValueError('Không có backup hợp lệ để rollback')
    directory = safe_path(home, relative)
    records = load_json(directory / 'snapshot.json')
    if not {settings_file, state_file} <= set(records):
        raise ValueError('Backup thiếu snapshot bắt buộc')
    hashes = checked_hashes(state, runtime)
    local_skills = checked_local_skills(state)
    if state.get('ba_ai_os_version', VERSION) not in {VERSION, '1.0.0', '1.1.0'}:
        raise ValueError('Phiên bản state chưa được engine hỗ trợ rollback')
    post = state.get('post_hashes')
    if post is not None:
        if not isinstance(post, dict) or set(post) != set(hashes) | {settings_file}:
            raise ValueError('post_hashes không khớp toàn bộ phạm vi quản lý')
        for rel, expected in post.items():
            if expected is not None and (not isinstance(expected, str) or len(expected) != 64 or any(c not in '0123456789abcdef' for c in expected)):
                raise ValueError('post_hashes chứa hash không hợp lệ')
    else:
        post = hashes
        # Tái dựng byte settings sau sync cũ từ snapshot trước sync và managed key.
        # Không chấp nhận chỉ so managed key: thay đổi key riêng cũng phải được bảo vệ.
        metadata = state.get('managed_settings_keys')
        record = records[settings_file]
        if not isinstance(metadata, dict) or set(metadata) - {MANAGED_KEY}:
            raise ValueError('State cũ thiếu managed settings để xác minh rollback')
        if not isinstance(record, dict) or type(record.get('existed')) is not bool:
            raise ValueError('Backup settings record không hợp lệ')
        before = None
        prior_settings = {}
        if record['existed']:
            before = safe_path(directory, record['blob']).read_bytes()
            if sha(before) != record['sha256']:
                raise ValueError('Backup settings không khớp SHA-256')
            prior_settings = json.loads(before.decode('utf-8-sig'))
            if not isinstance(prior_settings, dict):
                raise ValueError('Backup settings phải là object')
        expected_settings = dict(prior_settings, **metadata)
        expected = encoded(expected_settings) if expected_settings != prior_settings else before
        target = safe_path(home, settings_file)
        actual = target.read_bytes() if target.is_file() else None
        if actual != expected or target.exists() and not target.is_file():
            raise ValueError('Từ chối rollback: settings đã bị người dùng sửa sau sync')
    for rel, expected in post.items():
        target = safe_path(home, rel)
        actual = sha(target.read_bytes()) if target.is_file() else None
        if actual != expected or target.exists() and not target.is_file():
            raise ValueError('Từ chối rollback: file đã bị người dùng sửa sau sync: ' + rel)
    prior_record = records[state_file]
    prior_hashes = {}
    if not isinstance(prior_record, dict) or type(prior_record.get('existed')) is not bool:
        raise ValueError('Backup state record không hợp lệ')
    if prior_record.get('existed'):
        prior_data = safe_path(directory, prior_record['blob']).read_bytes()
        if sha(prior_data) != prior_record['sha256']:
            raise ValueError('Backup state không khớp SHA-256')
        prior_state = json.loads(prior_data)
        if not isinstance(prior_state, dict):
            raise ValueError('Backup state phải là object')
        prior_hashes = checked_hashes(prior_state, runtime)
        local_skills = sorted(set(local_skills) | set(checked_local_skills(prior_state)))
    allowed = set(hashes) | set(prior_hashes) | {settings_file, state_file}
    # Chỉ recovery nội bộ biết các target dự kiến nhưng chưa kịp tạo.
    allowed.update(managed_relative(r, runtime, local_skills) for r in _recovery_paths if is_managed_path(r, runtime, local_skills))
    plan = []
    for rel, record in records.items():
        if not isinstance(record, dict) or type(record.get('existed')) is not bool:
            raise ValueError('Backup record không hợp lệ')
        if rel not in allowed:
            raise ValueError('Backup chứa target ngoài danh sách quản lý')
        if rel not in {settings_file, state_file}:
            managed_relative(rel, runtime, local_skills)
        target = safe_path(home, rel)
        if target.exists() and not target.is_file():
            raise ValueError('Target rollback phải là file: ' + rel)
        if is_managed_path(rel, runtime, local_skills) and rel not in post and target.exists():
            raise ValueError('Từ chối rollback: file đã bị người dùng sửa hoặc tạo sau sync: ' + rel)
        data = None
        if record['existed']:
            data = safe_path(directory, record['blob']).read_bytes()
            if sha(data) != record['sha256']:
                raise ValueError('Backup không khớp SHA-256')
        plan.append((target, data, record.get('mode')))
    # Xác minh toàn bộ snapshot trước khi khôi phục.
    for target, data, mode in plan:
        if data is not None:
            atomic_write(target, data)
            if mode is not None:
                target.chmod(mode)
        elif target.exists():
            target.unlink()
    prune_managed(home, [r for r in records if is_managed_path(r, runtime, local_skills)], runtime, local_skills)
    print('OK: rollback đã khôi phục đúng snapshot trước lần sync gần nhất có thay đổi.')


def collect_post_hashes(home, managed, previous, skipped, runtime='claude-code', local_skills=()):
    result = {}
    for rel in set(managed) | {RUNTIME_LAYOUTS[runtime]['settings_file']}:
        if is_managed_path(rel, runtime, local_skills) and skipped.get(skill_name(rel, runtime, local_skills)) == 'symlink':
            # Giữ hash trước đó; tuyệt đối không đi qua symlink vừa xuất hiện.
            result[rel] = previous.get('post_hashes', {}).get(rel, managed[rel])
            continue
        target = safe_path(home, rel)
        result[rel] = sha(target.read_bytes()) if target.is_file() else None
    return result


def sync(repo, home, dry_run=False, force=False, runtime=None):
    selected = runtimes(read_profile(repo), runtime)
    run_independently(selected, lambda rt: sync_runtime(repo, home, dry_run, force, rt))
    if not dry_run and 'control-panel' in read_profile(repo).get('enabled_packs', []):
        print('Xem bộ cài, skill và dự án: mở Claude Code, Codex hoặc Antigravity rồi nhắn "Mở bảng điều khiển".')


def sync_runtime(repo, home, dry_run=False, force=False, runtime='claude-code'):
    profile, files, bindings = desired(repo, runtime)
    if runtime == 'antigravity':
        print('Safety Floor: thêm @~/.gemini/ba-ai-os/safety-floor.md vào hướng dẫn cá nhân khi cần.')
    elif runtime == 'codex':
        print('Safety Floor: skill đã nhúng sẵn; bản đầy đủ ở ~/.codex/ba-ai-os/safety-floor.md.')
    layout = RUNTIME_LAYOUTS[runtime]
    settings_file, state_file = layout['settings_file'], layout['state_file']
    missing_defaults = [name for name in DEFAULTS if name not in profile['enabled_packs']]
    if missing_defaults:
        print('CẢNH BÁO: profile thiếu pack mặc định: ' + ', '.join(missing_defaults) + '; chạy setup.py init --upgrade-profile.')
    state_path = safe_path(home, state_file)
    settings_path = safe_path(home, settings_file)
    previous = load_json(state_path)
    settings = load_json(settings_path)
    old_hashes = checked_hashes(previous, runtime)
    local_skills = sorted(set(checked_local_skills(previous)) | set(profile['local_skills']))
    managed = dict(old_hashes)
    changes = {}
    removed = set()
    skipped = {}
    skills_root = home / layout['skills_dir']
    for name in (*CORE_SKILLS, *local_skills):
        prefix = layout['skills_dir'] + '/' + name + '/'
        tracked = {r for r in old_hashes if r.startswith(prefix)}
        if any(p.is_symlink() for p in (skills_root, *skills_root.parents) if p != home and home in p.parents):
            skipped[name] = 'symlink'
        elif name in local_skills and (skills_root / name).is_symlink():
            # Link ngoài quyền quản lý có thể trỏ tới vị trí không truy cập được.
            if tracked:
                raise ValueError('Skill đã quản lý bị thay bằng symlink: ' + name)
            skipped[name] = 'symlink'
        else:
            root = skills_root / name
            # Xét ownership từ tên trước khi đọc nội dung của bất kỳ file nào.
            allowed_dirs = {root}
            for rel in tracked:
                allowed_dirs.update((home / rel).parents)
            collision = root.is_symlink() or (root.exists() and not root.is_dir())
            if root.exists() and not tracked:
                collision = True
            if root.is_dir() and not root.is_symlink():
                for target in root.rglob('*'):
                    rel = target.relative_to(home).as_posix()
                    if target.is_symlink() or (target.is_dir() and target not in allowed_dirs) or (not target.is_dir() and rel not in tracked):
                        collision = True
            if collision:
                skipped[name] = 'collision'
            elif not force:
                for rel in tracked:
                    target = safe_path(home, rel)
                    if not target.is_file() or sha(target.read_bytes()) != old_hashes[rel]:
                        skipped[name] = 'user_edit'
                        break
        if name in skipped:
            reason = {'symlink': 'đường dẫn skill là symlink, không kiểm tra đích', 'collision': 'collision với nội dung chưa được quản lý, kể cả --force',
                      'user_edit': 'skill có thay đổi của người dùng'}[skipped[name]]
            print('CẢNH BÁO: bỏ qua toàn bộ skill ' + name + ': ' + reason + '.')
    for rel, content in files.items():
        managed_relative(rel, runtime, local_skills)
        if skill_name(rel, runtime, local_skills) in skipped:
            continue
        path = safe_path(home, rel)
        if path.exists():
            current = sha(path.read_bytes())
            if current != old_hashes.get(rel) and not force:
                print('CẢNH BÁO: file đã có hoặc bị sửa; bỏ qua ' + rel + '; dùng --force để ghi đè.')
                continue
            if current == sha(content):
                managed[rel] = current
                continue
        changes[rel] = content
        managed[rel] = sha(content)
    for rel in old_hashes.keys() - files.keys():
        managed_relative(rel, runtime, local_skills)
        if skill_name(rel, runtime, local_skills) in skipped:
            continue
        target = safe_path(home, rel)
        if not target.exists():
            managed.pop(rel, None)
        elif target.is_file() and sha(target.read_bytes()) == old_hashes[rel]:
            removed.add(rel)
            managed.pop(rel, None)
        else:
            print('CẢNH BÁO: giữ file cũ đã bị người dùng sửa: ' + rel)
    # Claude Code >= 2.1 từ chối tải toàn bộ settings.json nếu thấy khóa
    # PreToolUse/PermissionRequest nằm ngoài top-level "hooks".
    settings_bindings = {
        name: ({k: v for k, v in adapter.items() if k != 'hooks'}
               | ({'opt_in_hook_count': len(adapter['hooks'])} if adapter.get('hooks') else {}))
        for name, adapter in bindings.items()
    }
    metadata = {'version': VERSION, 'runtime': profile['runtime'],
                'enabled_packs': profile['enabled_packs'], 'bindings': settings_bindings}
    if profile['local_packs'] or profile['local_skills']:
        metadata.update(local_packs=profile['local_packs'], local_skills=profile['local_skills'])
    old_metadata = previous.get('managed_settings_keys', {}).get(MANAGED_KEY)
    settings_conflict = MANAGED_KEY in settings and settings[MANAGED_KEY] != old_metadata
    if settings_conflict and not force:
        print('CẢNH BÁO: managed settings bị sửa; giữ nguyên, dùng --force để cập nhật.')
        metadata = old_metadata
    else:
        settings[MANAGED_KEY] = metadata
    retained_local_skills = sorted(n for n in local_skills if n in profile['local_skills'] or any(r.startswith(layout['skills_dir'] + '/' + n + '/') for r in managed))
    skipped = {n: reason for n, reason in skipped.items() if n in (*CORE_SKILLS, *retained_local_skills)}
    settings_changed = settings != load_json(settings_path)
    print(f'Kế hoạch: {len(changes)} file ghi, {len(removed)} file xóa, settings ' + ('có thay đổi.' if settings_changed else 'giữ nguyên.'))
    if dry_run:
        print('OK: dry-run; chưa ghi file hoặc tạo backup.')
        return
    if not changes and not removed and not settings_changed and previous and managed == old_hashes and skipped == previous.get('skipped_skills', {}) and 'post_hashes' in previous and previous.get('ba_ai_os_version') == VERSION:
        prune_backups(home, runtime)
        print('OK: không cần ghi; giữ backup trước đó.')
        return
    paths = set(changes) | removed | {settings_file, state_file}
    backup = snapshot(home, paths, runtime)
    try:
        for rel, content in changes.items():
            atomic_write(safe_path(home, rel), content)
        for rel in removed:
            safe_path(home, rel).unlink()
        prune_managed(home, removed, runtime, local_skills)
        if settings_changed:
            atomic_write(settings_path, encoded(settings))
        state = {'schema_version': 1, 'ba_ai_os_version': VERSION, 'runtime': profile['runtime'],
                 'claude_cli_version': claude_version() if runtime == 'claude-code' else None,
                 'agy_cli_version': agy_version() if runtime == 'antigravity' else None,
                 'codex_cli_version': codex_version() if runtime == 'codex' else None, 'enabled_packs': profile['enabled_packs'],
                 'managed_files': managed,
                 'local_packs': profile['local_packs'],
                 'managed_local_skills': retained_local_skills,
                 'post_hashes': collect_post_hashes(home, managed, previous, skipped, runtime, local_skills),
                 'skipped_skills': skipped, 'managed_settings_keys': {MANAGED_KEY: metadata} if metadata is not None else {},
                 'last_backup_dir': backup.relative_to(home).as_posix()}
        atomic_write(state_path, encoded(state))
    except Exception:
        # Lưu recovery pointer nếu ghi file thất bại trước khi ghi state.
        recovery = {'runtime': runtime, 'managed_local_skills': local_skills, 'managed_files': {r: sha(safe_path(home, r).read_bytes()) for r in paths
                                     if is_managed_path(r, runtime, local_skills) and safe_path(home, r).is_file()},
                    'last_backup_dir': backup.relative_to(home).as_posix()}
        recovery['post_hashes'] = collect_post_hashes(home, recovery['managed_files'], {}, {}, runtime, local_skills)
        atomic_write(state_path, encoded(recovery))
        rollback_runtime(home, _recovery_paths=paths, runtime=runtime)
        raise
    prune_backups(home, runtime)
    print('OK: sync đã lưu managed-state và backup: ' + runtime)


def canary(home, runtime='claude-code'):
    if runtime in RUNTIME_GROUPS:
        failures = []
        for rt in RUNTIME_GROUPS[runtime]:
            try:
                failures.extend(rt + ': ' + f for f in canary(home, rt))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                failures.append(rt + ': ' + str(exc))
        return failures
    layout = RUNTIME_LAYOUTS[runtime]
    failures = []
    state = load_json(safe_path(home, layout['state_file']))
    required = {'schema_version', 'ba_ai_os_version', 'runtime', 'claude_cli_version', 'enabled_packs', 'managed_files', 'managed_settings_keys', 'last_backup_dir'}
    if not required <= set(state) or state.get('schema_version') != 1 or not state.get('managed_files'):
        return ['Thiếu hoặc sai managed-state; chạy python setup.py sync.']
    local_skills = checked_local_skills(state)
    for rel, expected in checked_hashes(state, runtime).items():
        if not is_managed_path(rel, runtime, local_skills):
            failures.append('Target ngoài phạm vi quản lý; kiểm tra managed-state.')
            continue
        path = safe_path(home, rel)
        if not path.is_file() or sha(path.read_bytes()) != expected:
            failures.append('Canary không khớp ' + rel + '; kiểm tra thay đổi rồi chạy python setup.py sync --force.')
    skipped = state.get('skipped_skills', {})
    if not isinstance(skipped, dict) or any(n not in (*CORE_SKILLS, *local_skills) or r not in {'collision', 'symlink', 'user_edit'} for n, r in skipped.items()):
        failures.append('skipped_skills không hợp lệ.')
        skipped = {}
    for name in (*CORE_SKILLS, *local_skills):
        if layout['skills_dir'] + '/' + name + '/SKILL.md' not in state['managed_files'] and skipped.get(name) not in {'collision', 'symlink'}:
            failures.append('Thiếu core skill trong managed_files: ' + name)
    settings = load_json(safe_path(home, layout['settings_file']))
    entries = state['managed_settings_keys']
    if set(entries) != {MANAGED_KEY} or not isinstance(entries.get(MANAGED_KEY), dict):
        failures.append('Thiếu managed settings; chạy python setup.py sync --force.')
    elif settings.get(MANAGED_KEY) != entries[MANAGED_KEY]:
        failures.append('Managed settings không khớp; chạy python setup.py sync --force.')
    return failures


def pack_doctor(home, runtime='claude-code'):
    layout = RUNTIME_LAYOUTS[runtime]
    failures = []
    state = load_json(safe_path(home, RUNTIME_LAYOUTS[runtime]['state_file']))
    packs = state.get('enabled_packs', [])
    if not isinstance(packs, list) or any(not isinstance(n, str) for n in packs):
        return ['enabled_packs không hợp lệ trong state']
    local_packs = names(state.get('local_packs', []), 'local_packs')
    for personal, name in [(False, n) for n in packs] + [(True, n) for n in local_packs]:
        try:
            if not valid_name(name):
                raise ValueError('Tên pack không an toàn')
            prefix = layout['base_dir'] + ('/local-packs/' if personal else '/packs/') + name + '/'
            directory = safe_path(home, prefix.rstrip('/'))
            validated = load_pack(directory, runtime, allow_local=personal)
            tracked = {r for r in checked_hashes(state, runtime) if r.startswith(prefix)}
            if not tracked:
                raise ValueError('Không có file pack trong managed_files')
            for rel in tracked:
                target = safe_path(home, rel)
                if not target.is_file() or sha(target.read_bytes()) != state['managed_files'][rel]:
                    raise ValueError('doctor_checks chưa chạy vì file pack có chỉnh sửa hoặc thiếu: ' + rel)
            for check in validated['pack']['doctor_checks']:
                if check in {'manifest', 'sha256'}:
                    continue
                # Metadata không phải shell script: chỉ cho --help của file Python trong pack.
                tokens = shlex.split(check)
                if len(tokens) != 4 or tokens[:2] != ['python3', '-B'] or tokens[3] != '--help' or not tokens[2].startswith('{pack_dir}/'):
                    raise ValueError('doctor_checks chưa hỗ trợ hoặc không an toàn')
                relative = tokens[2].removeprefix('{pack_dir}/')
                script = safe_path(directory, relative)
                if script.suffix != '.py' or not script.is_file():
                    raise ValueError('Thiếu script doctor_checks')
                if script.relative_to(home).as_posix() not in tracked:
                    raise ValueError('Script doctor_checks chưa được quản lý')
                expected = state['managed_files'][script.relative_to(home).as_posix()]
                if sha(script.read_bytes()) != expected:
                    raise ValueError('Script doctor_checks có chỉnh sửa chưa xác minh')
                result = subprocess.run([sys.executable, '-B', str(script), '--help'], capture_output=True,
                                        encoding='utf-8', timeout=15)
                if result.returncode:
                    raise ValueError('doctor_checks --help thất bại')
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            failures.append('Pack ' + name + ': ' + str(exc))
    return failures


def skill_pack_doctor(home, runtime='claude-code'):
    state = load_json(safe_path(home, RUNTIME_LAYOUTS[runtime]['state_file']))
    enabled = state.get('enabled_packs', [])
    failures = []
    for skill in CORE_SKILLS:
        for pack in SKILL_PACKS[skill]:
            if pack not in enabled:
                print(f'TÙY CHỌN: {skill}: {pack} bị tắt; dùng Markdown, không gọi CLI chưa cài.')
            elif not safe_path(home, RUNTIME_LAYOUTS[runtime]['base_dir'] + f'/packs/{pack}/pack.json').is_file():
                failures.append(f'{skill}: thiếu pack bắt buộc đã bật {pack}')
    return failures


def doctor(home, runtime=None, repo=None):
    profile = read_profile(repo, optional=True) if repo is not None else {}
    results = []
    for rt in runtimes(profile, runtime):
        try:
            results.append(doctor_runtime(home, rt))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print('LỖI: ' + rt + ': ' + str(exc))
            results.append(1)
    return int(any(results))


def doctor_runtime(home, runtime='claude-code'):
    environment = check_environment(home, runtime=runtime)
    failures = canary(home, runtime)
    failures.extend(pack_doctor(home, runtime))
    failures.extend(skill_pack_doctor(home, runtime))
    for check in environment['checks']:
        print(('OK' if check['ok'] else 'TÙY CHỌN' if check['optional'] else 'LỖI') + ': ' + check['message'])
        if not check['ok'] and not check['optional']:
            failures.append(check['message'] + '; khắc phục: ' + check['fix'])
    for failure in failures:
        print('LỖI: ' + failure)
    if environment['it_ticket']:
        print('Mẫu yêu cầu IT: ' + environment['it_ticket'])
    print(f'Canary/doctor: {len(failures)} lỗi; chỉ kiểm tra manifest, bỏ qua skills riêng của người dùng.')
    return int(bool(failures))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--home', default=os.environ.get('BA_AI_OS_HOME', str(Path.home())))
    parser.add_argument('--verbose', action='store_true')
    commands = parser.add_subparsers(dest='command', required=True)
    trace_cmd = commands.add_parser('check-trace')
    trace_cmd.add_argument('--index', type=Path, required=True)
    trace_cmd.add_argument('--trace', type=Path)
    for name in ['init', 'sync', 'doctor', 'rollback']:
        sub = commands.add_parser(name)
        for flag in ['repo', 'home']:
            sub.add_argument('--' + flag, default=argparse.SUPPRESS)
        sub.add_argument('--verbose', action='store_true', default=argparse.SUPPRESS)
        sub.add_argument('--runtime', choices=[*RUNTIME_LAYOUTS, *RUNTIME_GROUPS])
        if name == 'init':
            sub.add_argument('--defaults', action='store_true')
            sub.add_argument('--upgrade-profile', action='store_true')
        if name == 'sync':
            sub.add_argument('--dry-run', action='store_true')
            sub.add_argument('--rollback', action='store_true')
            sub.add_argument('--force', action='store_true')
    args = parser.parse_args(argv)
    if args.command == 'check-trace':
        # Nạp đúng file của checkout; không phụ thuộc pack đã cài hoặc sys.path.
        import importlib.util
        source = Path(__file__).resolve().parents[1] / 'packs/tools/spec-validators/trace_checker.py'
        spec = importlib.util.spec_from_file_location('ba_trace_checker', source)
        checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(checker)
        result = checker.check_trace(args.index, args.trace)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(result['status'] != 'ok')
    try:
        repo, home = Path(args.repo).resolve(), Path(args.home).absolute()
        if home.is_symlink():
            raise ValueError('HOME phải là thư mục thực')
        if args.command == 'init':
            init(repo, args.upgrade_profile, args.runtime)
        elif args.command == 'doctor':
            return doctor(home, args.runtime, repo)
        elif args.command == 'rollback' or args.rollback:
            if getattr(args, 'dry_run', False) or getattr(args, 'force', False):
                raise ValueError('--rollback không kết hợp --dry-run/--force')
            rollback(home, runtime=args.runtime, repo=repo)
        else:
            sync(repo, home, args.dry_run, args.force, args.runtime)
        return 0
    except Exception as exc:
        if args.verbose:
            raise
        print('LỖI: ' + str(exc) + '; kiểm tra cấu hình rồi chạy lại với --verbose nếu cần.')
        return 1

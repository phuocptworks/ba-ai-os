# SPDX-License-Identifier: MIT
"""Cài bằng copy, bảo vệ thay đổi của người dùng và rollback theo snapshot."""
import sys
sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import stat
import sys
import tempfile
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from check_env import check_environment, claude_version
from core.pack_schema import load_pack

VERSION = '1.1.0'
DEFAULTS = ['local-memory', 'test-data-factory', 'csv-json-tracker', 'office-docs', 'spec-validators']
MANAGED_KEY = 'ba_ai_os_managed'
CORE_SKILLS = ('ba-requirement-spec', 'ba-work-item-intake', 'ba-backlog-audit',
               'ba-verify-and-demo', 'ba-weekly-status',
               'ba-discovery-and-options', 'ba-meeting-to-action',
               'ba-change-impact', 'ba-api-ui-blueprint')


SKILL_PACKS = {
    'ba-requirement-spec': ('office-docs',),
    'ba-work-item-intake': ('csv-json-tracker',),
    'ba-backlog-audit': ('csv-json-tracker', 'office-docs'),
    'ba-verify-and-demo': ('test-data-factory', 'office-docs'),
    'ba-weekly-status': ('local-memory', 'office-docs'),
    'ba-discovery-and-options': ('local-memory', 'office-docs'),
    'ba-meeting-to-action': ('local-memory', 'office-docs'),
    'ba-change-impact': ('office-docs',),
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


def is_managed_path(relative):
    if not isinstance(relative, str) or not relative or '\\' in relative or any(ord(c) < 32 for c in relative):
        return False
    parts = relative.split('/')
    if any(p in {'', '.', '..'} or ':' in p for p in parts):
        return False
    return (len(parts) >= 3 and parts[:2] == ['.claude', 'ba-ai-os'] or
            len(parts) >= 4 and parts[:2] == ['.claude', 'skills'] and parts[2] in CORE_SKILLS)


def managed_relative(relative):
    if not is_managed_path(relative):
        raise ValueError('Target không thuộc phạm vi quản lý ba-ai-os')
    return relative


def skill_name(relative):
    managed_relative(relative)
    parts = relative.split('/')
    return parts[2] if parts[1] == 'skills' else None


def prune_managed(home, relatives):
    for rel in sorted(relatives, reverse=True):
        managed_relative(rel)
        parts = rel.split('/')
        boundary = home.joinpath(*parts[:3 if parts[1] == 'skills' else 2])
        current = safe_path(home, rel).parent
        while current == boundary or boundary in current.parents:
            try:
                current.rmdir()
            except OSError:
                break
            if current == boundary:
                break
            current = current.parent


def checked_hashes(state):
    records = state.get('managed_files', {})
    if not isinstance(records, dict):
        raise ValueError('managed_files phải là object')
    for relative, value in records.items():
        managed_relative(relative)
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


def init(repo, upgrade_profile=False):
    target = repo / 'local/profile.toml'
    profile = {'runtime': 'claude-code', 'enabled_packs': list(DEFAULTS), 'sync_mode': 'copy'}
    if target.exists() and upgrade_profile:
        profile = tomllib.loads(target.read_text(encoding='utf-8'))
        packs = profile.get('enabled_packs')
        if not isinstance(packs, list) or any(not isinstance(p, str) for p in packs) or len(packs) != len(set(packs)):
            raise ValueError('enabled_packs phải là danh sách tên duy nhất')
        profile['enabled_packs'] = packs + [p for p in DEFAULTS if p not in packs]
    if not target.exists() or upgrade_profile:
        # Chỉ ba khóa profile được ghi lại; từ chối mất cấu hình mở rộng chưa hỗ trợ.
        if set(profile) != {'runtime', 'enabled_packs', 'sync_mode'} or not all(isinstance(profile[k], str) for k in ('runtime', 'sync_mode')):
            raise ValueError('Profile có khóa hoặc kiểu chưa hỗ trợ; giữ nguyên file')
        rendered = ''.join(k + ' = ' + json.dumps(profile[k], ensure_ascii=False) + '\n'
                           for k in ('runtime', 'enabled_packs', 'sync_mode'))
        atomic_write(target, rendered.encode('utf-8'))
    demo = repo / 'sample-project'
    if not demo.exists():
        demo.mkdir()
        atomic_write(demo / 'README.md', '# Dự án mẫu\n\nDùng local-memory để ghi Facts, Assumptions và Recommendations.\n'.encode())
    if not (demo / 'issues.csv').exists():
        atomic_write(demo / 'issues.csv', 'id,title,owner\n1,Kiểm tra dữ liệu,\n'.encode('utf-8-sig'))
    print('OK: profile và sample-project đã sẵn sàng.')


def desired(repo):
    profile = tomllib.loads((repo / 'local/profile.toml').read_text(encoding='utf-8'))
    runtime = profile['runtime']
    if runtime != 'claude-code' or profile['sync_mode'] != 'copy':
        raise ValueError('P1 chỉ hỗ trợ claude-code với sync_mode = copy')
    packs = profile['enabled_packs']
    if not isinstance(packs, list) or len(set(packs)) != len(packs) or any(not isinstance(p, str) for p in packs):
        raise ValueError('enabled_packs phải là danh sách tên duy nhất')
    files = {'.claude/ba-ai-os/safety-floor.md': (repo / 'core/safety-floor.md').read_bytes()}
    bindings = {}
    for name in packs:
        if Path(name).name != name or name in {'.', '..'} or '\\' in name:
            raise ValueError('Tên pack không hợp lệ')
        directory = safe_path(repo, 'packs/tools/' + name)
        validated = load_pack(directory, runtime)
        for warning in validated['warnings']:
            print(warning)
        bindings[name] = validated['adapter']
        for source in sorted(directory.rglob('*')):
            if source.is_symlink():
                raise ValueError('Pack chứa symlink')
            if source.is_file() and '__pycache__' not in source.parts and source.suffix != '.pyc':
                relative = source.relative_to(directory).as_posix()
                files['.claude/ba-ai-os/packs/' + name + '/' + relative] = source.read_bytes()
        for skill in validated['pack']['skills']:
            if not safe_path(directory, skill).is_file():
                raise ValueError('Thiếu skill đã khai báo')
    for name in CORE_SKILLS:
        directory = safe_path(repo, 'core/skills/' + name)
        if not (directory / 'SKILL.md').is_file():
            raise ValueError('Thiếu core skill: ' + name)
        for source in sorted(directory.rglob('*')):
            if source.is_symlink():
                raise ValueError('Core skill chứa symlink')
            if source.is_file() and '__pycache__' not in source.parts and source.suffix != '.pyc':
                rel = '.claude/skills/' + name + '/' + source.relative_to(directory).as_posix()
                managed_relative(rel)
                files[rel] = source.read_bytes()
    return profile, files, bindings


def snapshot(home, paths):
    base = safe_path(home, '.ai-os/backups')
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


def rollback(home, _recovery_paths=()):
    state_path = safe_path(home, '.ai-os/managed-state.json')
    state = load_json(state_path)
    relative = state.get('last_backup_dir')
    if not relative or not relative.startswith('.ai-os/backups/'):
        raise ValueError('Không có backup hợp lệ để rollback')
    directory = safe_path(home, relative)
    records = load_json(directory / 'snapshot.json')
    if not {'.claude/settings.json', '.ai-os/managed-state.json'} <= set(records):
        raise ValueError('Backup thiếu snapshot bắt buộc')
    hashes = checked_hashes(state)
    if state.get('ba_ai_os_version', VERSION) != VERSION:
        raise ValueError('Rollback một bước cần engine đúng phiên bản đã sync')
    post = state.get('post_hashes')
    if post is not None:
        if not isinstance(post, dict) or set(post) != set(hashes) | {'.claude/settings.json'}:
            raise ValueError('post_hashes không khớp toàn bộ phạm vi quản lý')
        for rel, expected in post.items():
            if expected is not None and (not isinstance(expected, str) or len(expected) != 64 or any(c not in '0123456789abcdef' for c in expected)):
                raise ValueError('post_hashes chứa hash không hợp lệ')
    else:
        post = hashes
        # Tái dựng byte settings sau sync cũ từ snapshot trước sync và managed key.
        # Không chấp nhận chỉ so managed key: thay đổi key riêng cũng phải được bảo vệ.
        metadata = state.get('managed_settings_keys')
        record = records['.claude/settings.json']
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
        target = safe_path(home, '.claude/settings.json')
        actual = target.read_bytes() if target.is_file() else None
        if actual != expected or target.exists() and not target.is_file():
            raise ValueError('Từ chối rollback: settings đã bị người dùng sửa sau sync')
    for rel, expected in post.items():
        target = safe_path(home, rel)
        actual = sha(target.read_bytes()) if target.is_file() else None
        if actual != expected or target.exists() and not target.is_file():
            raise ValueError('Từ chối rollback: file đã bị người dùng sửa sau sync: ' + rel)
    prior_record = records['.ai-os/managed-state.json']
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
        prior_hashes = checked_hashes(prior_state)
    allowed = set(hashes) | set(prior_hashes) | {'.claude/settings.json', '.ai-os/managed-state.json'}
    # Chỉ recovery nội bộ biết các target dự kiến nhưng chưa kịp tạo.
    allowed.update(managed_relative(r) for r in _recovery_paths if is_managed_path(r))
    plan = []
    for rel, record in records.items():
        if not isinstance(record, dict) or type(record.get('existed')) is not bool:
            raise ValueError('Backup record không hợp lệ')
        if rel not in allowed:
            raise ValueError('Backup chứa target ngoài danh sách quản lý')
        if rel not in {'.claude/settings.json', '.ai-os/managed-state.json'}:
            managed_relative(rel)
        target = safe_path(home, rel)
        if target.exists() and not target.is_file():
            raise ValueError('Target rollback phải là file: ' + rel)
        if is_managed_path(rel) and rel not in post and target.exists():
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
    prune_managed(home, [r for r in records if is_managed_path(r)])
    print('OK: rollback đã khôi phục đúng snapshot trước lần sync gần nhất có thay đổi.')


def collect_post_hashes(home, managed, previous, skipped):
    result = {}
    for rel in set(managed) | {'.claude/settings.json'}:
        if is_managed_path(rel) and skipped.get(skill_name(rel)) == 'symlink':
            # Giữ hash trước đó; tuyệt đối không đi qua symlink vừa xuất hiện.
            result[rel] = previous.get('post_hashes', {}).get(rel, managed[rel])
            continue
        target = safe_path(home, rel)
        result[rel] = sha(target.read_bytes()) if target.is_file() else None
    return result


def sync(repo, home, dry_run=False, force=False):
    profile, files, bindings = desired(repo)
    missing_defaults = [name for name in DEFAULTS if name not in profile['enabled_packs']]
    if missing_defaults:
        print('CẢNH BÁO: profile thiếu pack mặc định: ' + ', '.join(missing_defaults) + '; chạy setup.py init --upgrade-profile.')
    state_path = safe_path(home, '.ai-os/managed-state.json')
    settings_path = safe_path(home, '.claude/settings.json')
    previous = load_json(state_path)
    settings = load_json(settings_path)
    old_hashes = checked_hashes(previous)
    managed = dict(old_hashes)
    changes = {}
    removed = set()
    skipped = {}
    skills_root = home / '.claude/skills'
    for name in CORE_SKILLS:
        prefix = '.claude/skills/' + name + '/'
        tracked = {r for r in old_hashes if r.startswith(prefix)}
        if skills_root.is_symlink():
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
            reason = {'symlink': 'thư mục skills là symlink', 'collision': 'collision với nội dung chưa được quản lý, kể cả --force',
                      'user_edit': 'skill có thay đổi của người dùng'}[skipped[name]]
            print('CẢNH BÁO: bỏ qua toàn bộ skill ' + name + ': ' + reason + '.')
    for rel, content in files.items():
        managed_relative(rel)
        if skill_name(rel) in skipped:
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
        managed_relative(rel)
        if skill_name(rel) in skipped:
            continue
        target = safe_path(home, rel)
        if not target.exists():
            managed.pop(rel, None)
        elif target.is_file() and sha(target.read_bytes()) == old_hashes[rel]:
            removed.add(rel)
            managed.pop(rel, None)
        else:
            print('CẢNH BÁO: giữ file cũ đã bị người dùng sửa: ' + rel)
    metadata = {'version': VERSION, 'runtime': profile['runtime'],
                'enabled_packs': profile['enabled_packs'], 'bindings': bindings}
    old_metadata = previous.get('managed_settings_keys', {}).get(MANAGED_KEY)
    settings_conflict = MANAGED_KEY in settings and settings[MANAGED_KEY] != old_metadata
    if settings_conflict and not force:
        print('CẢNH BÁO: managed settings bị sửa; giữ nguyên, dùng --force để cập nhật.')
        metadata = old_metadata
    else:
        settings[MANAGED_KEY] = metadata
    settings_changed = settings != load_json(settings_path)
    print(f'Kế hoạch: {len(changes)} file ghi, {len(removed)} file xóa, settings ' + ('có thay đổi.' if settings_changed else 'giữ nguyên.'))
    if dry_run:
        print('OK: dry-run; chưa ghi file hoặc tạo backup.')
        return
    if not changes and not removed and not settings_changed and previous and managed == old_hashes and skipped == previous.get('skipped_skills', {}) and 'post_hashes' in previous:
        print('OK: không cần ghi; giữ backup trước đó.')
        return
    paths = set(changes) | removed | {'.claude/settings.json', '.ai-os/managed-state.json'}
    backup = snapshot(home, paths)
    try:
        for rel, content in changes.items():
            atomic_write(safe_path(home, rel), content)
        for rel in removed:
            safe_path(home, rel).unlink()
        prune_managed(home, removed)
        if settings_changed:
            atomic_write(settings_path, encoded(settings))
        state = {'schema_version': 1, 'ba_ai_os_version': VERSION, 'runtime': profile['runtime'],
                 'claude_cli_version': claude_version(), 'enabled_packs': profile['enabled_packs'],
                 'managed_files': managed,
                 'post_hashes': collect_post_hashes(home, managed, previous, skipped),
                 'skipped_skills': skipped, 'managed_settings_keys': {MANAGED_KEY: metadata} if metadata is not None else {},
                 'last_backup_dir': backup.relative_to(home).as_posix()}
        atomic_write(state_path, encoded(state))
    except Exception:
        # Lưu recovery pointer nếu ghi file thất bại trước khi ghi state.
        recovery = {'managed_files': {r: sha(safe_path(home, r).read_bytes()) for r in paths
                                     if is_managed_path(r) and safe_path(home, r).is_file()},
                    'last_backup_dir': backup.relative_to(home).as_posix()}
        recovery['post_hashes'] = collect_post_hashes(home, recovery['managed_files'], {}, {})
        atomic_write(state_path, encoded(recovery))
        rollback(home, _recovery_paths=paths)
        raise
    print('OK: sync đã lưu managed-state và backup.')


def canary(home):
    failures = []
    state = load_json(safe_path(home, '.ai-os/managed-state.json'))
    required = {'schema_version', 'ba_ai_os_version', 'runtime', 'claude_cli_version', 'enabled_packs', 'managed_files', 'managed_settings_keys', 'last_backup_dir'}
    if not required <= set(state) or state.get('schema_version') != 1 or not state.get('managed_files'):
        return ['Thiếu hoặc sai managed-state; chạy python setup.py sync.']
    for rel, expected in checked_hashes(state).items():
        if not is_managed_path(rel):
            failures.append('Target ngoài phạm vi quản lý; kiểm tra managed-state.')
            continue
        path = safe_path(home, rel)
        if not path.is_file() or sha(path.read_bytes()) != expected:
            failures.append('Canary không khớp ' + rel + '; kiểm tra thay đổi rồi chạy python setup.py sync --force.')
    skipped = state.get('skipped_skills', {})
    if not isinstance(skipped, dict) or any(n not in CORE_SKILLS or r not in {'collision', 'symlink', 'user_edit'} for n, r in skipped.items()):
        failures.append('skipped_skills không hợp lệ.')
        skipped = {}
    for name in CORE_SKILLS:
        if '.claude/skills/' + name + '/SKILL.md' not in state['managed_files'] and skipped.get(name) not in {'collision', 'symlink'}:
            failures.append('Thiếu core skill trong managed_files: ' + name)
    settings = load_json(safe_path(home, '.claude/settings.json'))
    entries = state['managed_settings_keys']
    if set(entries) != {MANAGED_KEY} or not isinstance(entries.get(MANAGED_KEY), dict):
        failures.append('Thiếu managed settings; chạy python setup.py sync --force.')
    elif settings.get(MANAGED_KEY) != entries[MANAGED_KEY]:
        failures.append('Managed settings không khớp; chạy python setup.py sync --force.')
    return failures


def pack_doctor(home):
    failures = []
    state = load_json(safe_path(home, '.ai-os/managed-state.json'))
    packs = state.get('enabled_packs', [])
    if not isinstance(packs, list) or any(not isinstance(n, str) for n in packs):
        return ['enabled_packs không hợp lệ trong state']
    for name in packs:
        try:
            if Path(name).name != name or name in {'.', '..'} or '\\' in name:
                raise ValueError('Tên pack không an toàn')
            directory = safe_path(home, '.claude/ba-ai-os/packs/' + name)
            validated = load_pack(directory, state.get('runtime', 'claude-code'))
            tracked = {r for r in checked_hashes(state) if r.startswith('.claude/ba-ai-os/packs/' + name + '/')}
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


def skill_pack_doctor(home):
    state = load_json(safe_path(home, '.ai-os/managed-state.json'))
    enabled = state.get('enabled_packs', [])
    failures = []
    for skill in CORE_SKILLS:
        for pack in SKILL_PACKS[skill]:
            if pack not in enabled:
                print(f'TÙY CHỌN: {skill}: {pack} bị tắt; dùng Markdown, không gọi CLI chưa cài.')
            elif not safe_path(home, f'.claude/ba-ai-os/packs/{pack}/pack.json').is_file():
                failures.append(f'{skill}: thiếu pack bắt buộc đã bật {pack}')
    return failures


def doctor(home):
    environment = check_environment(home)
    failures = canary(home)
    failures.extend(pack_doctor(home))
    failures.extend(skill_pack_doctor(home))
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
    for name in ['init', 'sync', 'doctor']:
        sub = commands.add_parser(name)
        for flag in ['repo', 'home']:
            sub.add_argument('--' + flag, default=argparse.SUPPRESS)
        sub.add_argument('--verbose', action='store_true', default=argparse.SUPPRESS)
        if name == 'init':
            sub.add_argument('--defaults', action='store_true')
            sub.add_argument('--upgrade-profile', action='store_true')
        if name == 'sync':
            sub.add_argument('--dry-run', action='store_true')
            sub.add_argument('--rollback', action='store_true')
            sub.add_argument('--force', action='store_true')
    args = parser.parse_args(argv)
    try:
        repo, home = Path(args.repo).resolve(), Path(args.home).absolute()
        if home.is_symlink():
            raise ValueError('HOME phải là thư mục thực')
        if args.command == 'init':
            init(repo, args.upgrade_profile)
        elif args.command == 'doctor':
            return doctor(home)
        elif args.rollback:
            if args.dry_run or args.force:
                raise ValueError('--rollback không kết hợp --dry-run/--force')
            rollback(home)
        else:
            sync(repo, home, args.dry_run, args.force)
        return 0
    except Exception as exc:
        if args.verbose:
            raise
        print('LỖI: ' + str(exc) + '; kiểm tra cấu hình rồi chạy lại với --verbose nếu cần.')
        return 1

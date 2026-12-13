# SPDX-License-Identifier: MIT
"""Cài bằng copy, bảo vệ thay đổi của người dùng và rollback theo snapshot."""
import argparse
import hashlib
import json
import os
import stat
import sys
import tempfile
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from check_env import check_environment, claude_version
from core.pack_schema import load_pack

VERSION = '1.0.0'
DEFAULTS = ['local-memory', 'test-data-factory', 'csv-json-tracker']
MANAGED_KEY = 'ba_ai_os_managed'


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


def managed_relative(relative):
    if not isinstance(relative, str) or not relative.startswith('.claude/ba-ai-os/'):
        raise ValueError('Target không thuộc ba-ai-os')
    rel = Path(relative)
    if '..' in rel.parts or '\\' in relative:
        raise ValueError('Target quản lý không hợp lệ')
    return relative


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


def init(repo):
    target = repo / 'local/profile.toml'
    if not target.exists():
        atomic_write(target, b'runtime = "claude-code"\nenabled_packs = ["local-memory", "test-data-factory", "csv-json-tracker"]\nsync_mode = "copy"\n')
    demo = repo / 'sample-project'
    if not demo.exists():
        demo.mkdir()
        atomic_write(demo / 'README.md', '# Dự án mẫu\n\nDùng local-memory để ghi Facts, Assumptions và Recommendations.\n'.encode())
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


def rollback(home):
    state_path = safe_path(home, '.ai-os/managed-state.json')
    state = load_json(state_path)
    relative = state.get('last_backup_dir')
    if not relative or not relative.startswith('.ai-os/backups/'):
        raise ValueError('Không có backup hợp lệ để rollback')
    directory = safe_path(home, relative)
    records = load_json(directory / 'snapshot.json')
    if not {'.claude/settings.json', '.ai-os/managed-state.json'} <= set(records):
        raise ValueError('Backup thiếu snapshot bắt buộc')
    allowed = set(checked_hashes(state)) | {'.claude/settings.json', '.ai-os/managed-state.json'}
    plan = []
    for rel, record in records.items():
        if not isinstance(record, dict) or type(record.get('existed')) is not bool:
            raise ValueError('Backup record không hợp lệ')
        if rel not in allowed:
            raise ValueError('Backup chứa target ngoài danh sách quản lý')
        target = safe_path(home, rel)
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
    print('OK: rollback đã khôi phục đúng snapshot trước lần sync gần nhất có thay đổi.')


def sync(repo, home, dry_run=False, force=False):
    profile, files, bindings = desired(repo)
    state_path = safe_path(home, '.ai-os/managed-state.json')
    settings_path = safe_path(home, '.claude/settings.json')
    previous = load_json(state_path)
    settings = load_json(settings_path)
    old_hashes = checked_hashes(previous)
    managed = dict(old_hashes)
    changes = {}
    for rel, content in files.items():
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
    print(f'Kế hoạch: {len(changes)} file, settings ' + ('có thay đổi.' if settings_changed else 'giữ nguyên.'))
    if dry_run:
        print('OK: dry-run; chưa ghi file hoặc tạo backup.')
        return
    if not changes and not settings_changed and previous:
        print('OK: không cần ghi; giữ backup trước đó.')
        return
    paths = set(changes) | set(old_hashes) | {'.claude/settings.json', '.ai-os/managed-state.json'}
    backup = snapshot(home, paths)
    try:
        for rel, content in changes.items():
            atomic_write(safe_path(home, rel), content)
        if settings_changed:
            atomic_write(settings_path, encoded(settings))
        state = {'schema_version': 1, 'ba_ai_os_version': VERSION, 'runtime': profile['runtime'],
                 'claude_cli_version': claude_version(), 'enabled_packs': profile['enabled_packs'],
                 'managed_files': managed, 'managed_settings_keys': {MANAGED_KEY: metadata} if metadata is not None else {},
                 'last_backup_dir': backup.relative_to(home).as_posix()}
        atomic_write(state_path, encoded(state))
    except Exception:
        # Lưu recovery pointer nếu ghi file thất bại trước khi ghi state.
        recovery = {'managed_files': {r: sha(c) for r, c in files.items()},
                    'last_backup_dir': backup.relative_to(home).as_posix()}
        atomic_write(state_path, encoded(recovery))
        rollback(home)
        raise
    print('OK: sync đã lưu managed-state và backup.')


def canary(home):
    failures = []
    state = load_json(safe_path(home, '.ai-os/managed-state.json'))
    required = {'schema_version', 'ba_ai_os_version', 'runtime', 'claude_cli_version', 'enabled_packs', 'managed_files', 'managed_settings_keys', 'last_backup_dir'}
    if not required <= set(state) or state.get('schema_version') != 1 or not state.get('managed_files'):
        return ['Thiếu hoặc sai managed-state; chạy python setup.py sync.']
    for rel, expected in checked_hashes(state).items():
        if not rel.startswith('.claude/ba-ai-os/'):
            failures.append('Target ngoài phạm vi quản lý; kiểm tra managed-state.')
            continue
        path = safe_path(home, rel)
        if not path.is_file() or sha(path.read_bytes()) != expected:
            failures.append('Canary không khớp ' + rel + '; kiểm tra thay đổi rồi chạy python setup.py sync --force.')
    settings = load_json(safe_path(home, '.claude/settings.json'))
    entries = state['managed_settings_keys']
    if set(entries) != {MANAGED_KEY} or not isinstance(entries.get(MANAGED_KEY), dict):
        failures.append('Thiếu managed settings; chạy python setup.py sync --force.')
    elif settings.get(MANAGED_KEY) != entries[MANAGED_KEY]:
        failures.append('Managed settings không khớp; chạy python setup.py sync --force.')
    return failures


def doctor(home):
    environment = check_environment(home)
    failures = canary(home)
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
            init(repo)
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

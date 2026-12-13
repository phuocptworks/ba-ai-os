# SPDX-License-Identifier: MIT
"""Quét byte trong working tree và mọi Git blob trong lịch sử."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

DEFAULT_EMAIL = '361538302+phuocptworks@users.noreply.github.com'
EXCLUDED = {'.git', '.agents', '.codex', '.aws', '__pycache__', '.venv', '.pytest_cache'}

def detectors(denylist=None):
    patterns = [r'-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----',
                r'(?:ghp|github_pat|sk-ant|sk-proj|xoxb)[_-][A-Za-z0-9_-]{8,}',
                r'/' + 'home' + r'/[^/\s]+/', r'[A-Za-z]:\\Users\\[^\\\s]+\\',
                r'[Dd]:\\Edge[^\s]*']
    denylist = {} if denylist is None else denylist
    if not isinstance(denylist, dict):
        raise ValueError('Denylist phải là JSON object')
    if set(denylist) - {'literals', 'word_boundary_case_sensitive', 'regexes'}:
        raise ValueError('Khóa denylist không hợp lệ')
    for values in denylist.values():
        if not isinstance(values, list) or any(not isinstance(v, str) or not v for v in values):
            raise ValueError('Mỗi mục denylist phải là danh sách chuỗi không rỗng')
    patterns += [re.escape(s) for s in denylist.get('literals', [])]
    patterns += [r'(?<![A-Za-z0-9_])' + re.escape(s) + r'(?![A-Za-z0-9_])'
                 for s in denylist.get('word_boundary_case_sensitive', [])]
    patterns += denylist.get('regexes', [])
    return [re.compile(p) for p in patterns]

def scan(root, commits=False, allowed_emails=None, denylist=None):
    rules = detectors(denylist)
    findings = []
    def inspect(label, data):
        value = data.decode('utf-8', errors='replace')
        if any(rule.search(value) for rule in rules):
            findings.append(f'Nội dung bị cấm: {label}')
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root)
        if set(rel.parts) & EXCLUDED:
            continue
        if path.is_symlink():
            findings.append(f'Symlink không được quét: {rel.as_posix()}')
        elif path.is_file():
            inspect(rel.as_posix(), path.read_bytes())
    if commits:
        def git(*args):
            result = subprocess.run(['git', '-C', str(root), *args], capture_output=True)
            if result.returncode:
                raise ValueError('Không đọc được Git history; cần repository Git hợp lệ.')
            return result.stdout
        allowed = set(allowed_emails or [DEFAULT_EMAIL])
        emails = git('log', '--all', '--format=%ae %ce').decode().split()
        for email in sorted(set(emails) - allowed):
            findings.append('Email tác giả/committer không được phép')
        seen = set()
        for commit in git('rev-list', '--all').decode().splitlines():
            for entry in git('ls-tree', '-r', '-z', commit).split(b'\0'):
                if not entry:
                    continue
                meta, path = entry.split(b'\t', 1)
                mode, kind, oid = meta.split()
                if kind == b'commit':
                    findings.append('Submodule chưa được xác minh')
                elif oid not in seen:
                    seen.add(oid)
                    inspect(f'{commit[:12]}:{path.decode(errors="replace")}', git('cat-file', 'blob', oid.decode()))
    return findings

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--commits', action='store_true')
    parser.add_argument('--denylist', default=os.environ.get('CLEANROOM_DENYLIST_FILE'))
    parser.add_argument('--allow-email', action='append')
    args = parser.parse_args()
    try:
        deny = json.loads(Path(args.denylist).read_text(encoding='utf-8')) if args.denylist else None
        allowed = args.allow_email or [x.strip() for x in os.environ.get('CLEANROOM_ALLOWED_EMAILS', DEFAULT_EMAIL).split(',') if x.strip()]
        findings = scan(args.root, args.commits, allowed, deny)
        for finding in findings:
            print(finding)
        print(f'Clean-room: {len(findings)} vi phạm.')
        return int(bool(findings))
    except (OSError, ValueError, re.error) as exc:
        print(f'LỖI clean-room: {exc}')
        return 1

if __name__ == '__main__':
    raise SystemExit(main())

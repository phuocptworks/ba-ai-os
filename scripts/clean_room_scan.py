# SPDX-License-Identifier: MIT
"""Quét byte trong working tree và mọi Git blob trong lịch sử."""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path
from xml.parsers import expat
from xml.etree import ElementTree as ET

DEFAULT_EMAIL = '361538302+phuocptworks@users.noreply.github.com'
ARCHIVES = {'.zip', '.docx', '.xlsx', '.pptx'}
TEXT_MEMBERS = {'.xml', '.rels', '.txt', '.md', '.json', '.csv', '.toml', '.yaml', '.yml', '.html', '.svg', '.py', '.js', '.css'}
MAX_ENTRIES = 2000
MAX_BYTES = 50 * 1024 * 1024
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
    def inspect_text(label, data, xml_member=False):
        encoding = 'utf-8'
        if data.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')):
            encoding = 'utf-32'
        elif data.startswith((b'\xff\xfe', b'\xfe\xff')):
            encoding = 'utf-16'
        elif data.startswith((b'\x00\x00\x00<', b'<\x00\x00\x00')):
            encoding = 'utf-32-be' if data[0] == 0 else 'utf-32-le'
        elif data.startswith((b'\x00<', b'<\x00')):
            encoding = 'utf-16-be' if data[0] == 0 else 'utf-16-le'
        value = unicodedata.normalize('NFC', data.decode(encoding, errors='replace'))
        if xml_member:
            parser = expat.ParserCreate()
            def blocked(*args):
                raise ValueError('DTD/ENTITY bị chặn')
            parser.StartDoctypeDeclHandler = blocked
            parser.EntityDeclHandler = blocked
            parser.UnparsedEntityDeclHandler = blocked
            parser.NotationDeclHandler = blocked
            depth = 0
            def start(*args):
                nonlocal depth
                depth += 1
                if depth > 64:
                    raise ValueError('XML vượt độ sâu 64')
            def end(*args):
                nonlocal depth
                depth -= 1
            parser.StartElementHandler, parser.EndElementHandler = start, end
            try:
                parser.Parse(value, True)
                node = ET.fromstring(value)
                value += '\n' + ''.join(node.itertext()) + '\n' + '\n'.join(v for n in node.iter() for v in n.attrib.values())
            except (expat.ExpatError, ET.ParseError) as exc:
                raise ValueError('XML member không hợp lệ') from exc
        if any(rule.search(value) for rule in rules):
            findings.append(f'Nội dung bị cấm: {label}')
    def inspect_archive(label, source):
        try:
            with zipfile.ZipFile(source) as archive:
                infos = archive.infolist()
                if len(infos) > MAX_ENTRIES:
                    raise ValueError('Quá nhiều ZIP entry')
                names = set()
                for info in infos:
                    name = info.filename
                    parts = name.rstrip('/').split('/')
                    normalized = unicodedata.normalize('NFC', name.rstrip('/')).casefold()
                    if (info.orig_filename != name or not name or name.startswith('/') or '\\' in name or
                            any(p in {'', '.', '..'} or ':' in p or any(ord(c) < 32 for c in p) for p in parts) or
                            ((info.external_attr >> 16) & 0o170000) == 0o120000 or normalized in names):
                        raise ValueError('ZIP chứa đường dẫn, symlink hoặc collision không an toàn')
                    names.add(normalized)
                total = 0
                for info in infos:
                    actual, chunks = 0, []
                    text_member = Path(info.filename).suffix.lower() in TEXT_MEMBERS
                    with archive.open(info) as stream:
                        while chunk := stream.read(64 * 1024):
                            actual += len(chunk)
                            total += len(chunk)
                            if total > MAX_BYTES or actual > 1024 * 1024 and actual / max(1, info.compress_size) > 100:
                                raise ValueError('ZIP vượt giới hạn byte hoặc compression ratio')
                            if text_member:
                                chunks.append(chunk)
                    if text_member:
                        inspect_text(label + '!' + info.filename, b''.join(chunks), Path(info.filename).suffix.lower() in {'.xml', '.rels', '.svg'})
        except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile) as exc:
            findings.append(f'Archive không quét an toàn: {label}: {exc}')
    def inspect(label, data):
        if Path(label).suffix.lower() in ARCHIVES:
            inspect_archive(label, io.BytesIO(data))
        else:
            inspect_text(label, data)
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root)
        if set(rel.parts) & EXCLUDED:
            continue
        if path.is_symlink():
            findings.append(f'Symlink không được quét: {rel.as_posix()}')
        elif path.is_file():
            if path.suffix.lower() in ARCHIVES:
                inspect_archive(rel.as_posix(), path)
            else:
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
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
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

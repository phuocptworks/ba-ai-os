# SPDX-License-Identifier: MIT
"""Danh sách dự án có bộ nhớ. Nguồn: sổ do local-memory ghi, chỉ mục cũ và đường dẫn người dùng dán."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from inventory import is_link, moment, read_json
from launcher import write

KEY = re.compile(r'[0-9a-f]{16}')


class ProjectError(ValueError):
    pass


def key_of(path):
    return hashlib.sha256(os.path.normcase(str(path)).encode('utf-8', 'surrogatepass')).hexdigest()[:16]


class Projects:
    def __init__(self, home=None, memory_home=None):
        self.home = Path(home or Path.home()).resolve()
        self.memory = Path(memory_home or os.environ.get('BA_MEMORY_HOME') or self.home/'.ai-os/local-memory').expanduser().absolute()
        self.folder = self.memory/'projects'

    def show(self, path):
        try:
            return '~/' + Path(path).relative_to(self.home).as_posix()
        except ValueError:
            return str(path)

    def entries(self):
        found = {}; self.damaged = 0
        # Chỉ mục có từ trước khi có sổ này; chỉ mở ở chế độ đọc.
        for path in self.files(self.memory/'index', '.sqlite'):
            try:
                connection = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.05)
                try:
                    row = connection.execute("select value from meta where key='project'").fetchone()
                finally:
                    connection.close()
                if row and isinstance(row[0], str) and not self.internal(Path(row[0])):
                    found[path.stem] = {'path': row[0], 'hidden': False, 'used': path.stat().st_mtime}
            except (OSError, sqlite3.Error):
                continue
        for path in self.files(self.folder, '.json'):
            data, status = read_json(path)
            if status == 'ok' and isinstance(data.get('path'), str) and Path(data['path']).is_absolute():
                try:
                    used = max(path.stat().st_mtime, found.get(path.stem, {}).get('used', 0))
                except OSError:
                    continue
                found[path.stem] = {'path': data['path'], 'hidden': data.get('hidden') is True, 'used': used}
            elif status != 'missing':
                self.damaged += 1
        return found

    def files(self, folder, suffix):
        try:
            return sorted(p for p in folder.iterdir() if p.suffix == suffix and KEY.fullmatch(p.stem) and not is_link(p))
        except OSError:
            return []

    def internal(self, path):
        roots = (self.home/'.ai-os', Path(tempfile.gettempdir()).resolve())
        return any(path == r or r in path.parents for r in roots)

    def list(self):
        result = []
        for key, entry in self.entries().items():
            if entry['hidden']:
                continue
            path = Path(entry['path'])
            memory = path/'.ba-os'
            state = self.state(path, memory)
            count = 0
            if state == 'ok':
                try:
                    with os.scandir(memory/'memory/facts') as items:
                        count = sum(i.name.endswith('.md') for i in items)
                except OSError:
                    pass
            result.append({'id': key, 'name': path.name or str(path), 'path': self.show(path), 'state': state,
                           'facts': count, 'used': moment(entry['used']), 'order': entry['used']})
        result.sort(key=lambda p: (p['state'] != 'ok', -p.pop('order')))
        return result

    def state(self, path, memory):
        """Một thư mục không vào được chỉ ảnh hưởng dòng của nó, không làm hỏng cả trang."""
        try:
            os.stat(path)
            os.stat(memory/'.')
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError:
            return 'unreadable'
        return 'missing' if not os.path.isdir(path) else 'empty' if is_link(memory) or not os.path.isdir(memory) else 'ok'

    def path(self, key):
        entry = self.entries().get(key) if isinstance(key, str) else None
        if not entry:
            raise ProjectError('Không có dự án này trong danh sách.')
        path = Path(entry['path'])
        if self.state(path, path/'.ba-os') == 'unreadable':
            raise ProjectError('Không vào được thư mục dự án. Hãy kiểm tra quyền truy cập hoặc ổ đĩa mạng.')
        if not os.path.isdir(path):
            raise ProjectError('Không tìm thấy thư mục dự án. Có thể thư mục đã được chuyển hoặc đổi tên.')
        if is_link(path/'.ba-os') or not os.path.isdir(path/'.ba-os'):
            raise ProjectError('Thư mục này không còn bộ nhớ (.ba-os).')
        return path

    def save(self, path, hidden, key=None):
        if is_link(self.folder) or is_link(self.memory):
            raise ProjectError('Không ghi danh sách dự án qua liên kết.')
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = self.folder/((key or key_of(path))+'.json')
        write(target, json.dumps({'schema': 1, 'path': str(path), 'hidden': hidden}, ensure_ascii=False).encode())
        return target.stem

    def folder_from(self, value):
        """Thư mục có thật từ đường dẫn người dùng dán."""
        text = value.strip() if isinstance(value, str) else ''
        # "Copy as path" của Windows kèm một cặp nháy; nháy lẻ có thể là một phần của tên.
        if len(text) > 1 and text[0] == text[-1] and text[0] in '"\'':
            text = text[1:-1].strip()
        if not text or '\x00' in text:
            raise ProjectError('Hãy dán đường dẫn thư mục dự án.')
        if text == '~' or text.startswith(('~/', '~\\')):
            text = str(self.home) + text[1:]
        path = Path(text)
        if not path.is_absolute():
            raise ProjectError('Cần đường dẫn đầy đủ, ví dụ C:\\DuAn\\DatLich hoặc ~/DuAn/DatLich.')
        path = path.resolve()
        if path.name == '.ba-os':
            path = path.parent
        if not os.path.isdir(path):
            raise ProjectError('Không tìm thấy hoặc không vào được thư mục này.')
        return path

    def add(self, value):
        path = self.folder_from(value)
        if is_link(path/'.ba-os') or not os.path.isdir(path/'.ba-os'):
            raise ProjectError('Thư mục này chưa có bộ nhớ. Mở nó bằng agent rồi nhắn: "Khởi tạo bộ nhớ cho dự án này."')
        return self.save(path, False)

    def hide(self, key):
        entry = self.entries().get(key) if isinstance(key, str) else None
        if not entry:
            raise ProjectError('Không có dự án này trong danh sách.')
        self.save(Path(entry['path']), True, key)

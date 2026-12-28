# SPDX-License-Identifier: MIT
"""Ghi nhận dự án đã dùng bộ nhớ, để bảng điều khiển liệt kê được. Chỉ lưu đường dẫn, không lưu fact."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

from memory_store import private_directory

REFRESH = 3600  # Mỗi dự án ghi lại nhiều nhất một lần mỗi giờ.


def record(memory):
    """Mỗi dự án một file, nên hai agent ghi cùng lúc không đụng nhau. Lỗi ở đây không được chặn lệnh chính."""
    temporary = None
    try:
        root = memory.project_root
        if not memory.root.is_dir():
            return
        custom = os.environ.get('BA_MEMORY_HOME')
        home = Path(custom or str(Path.home()/'.ai-os/local-memory')).expanduser().absolute()
        ignored = [Path.home().resolve()/'.ai-os'] + ([] if custom else [Path(tempfile.gettempdir()).resolve()])
        if any(root == p or p in root.parents for p in ignored):
            return
        folder = home/'projects'
        key = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:16]
        target = folder/(key+'.json')
        if target.is_symlink():
            return
        if target.is_file():
            if time.time()-target.stat().st_mtime < REFRESH:
                return
            os.utime(target)  # Giữ nguyên nội dung, gồm cả lựa chọn bỏ khỏi danh sách.
            return
        private_directory(home, home)
        private_directory(folder, home)
        handle, temporary = tempfile.mkstemp(prefix='.'+key, dir=folder)
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump({'schema': 1, 'path': str(root), 'hidden': False}, stream, ensure_ascii=False)
        os.replace(temporary, target); temporary = None
    except (OSError, ValueError):
        pass
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass

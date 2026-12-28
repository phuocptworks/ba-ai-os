# SPDX-License-Identifier: MIT
"""Điểm mở cố định của Bảng điều khiển BA, được chép vào ~/.ai-os/panel.

Biểu tượng trỏ vào file này thay vì vào một agent, nên gỡ hoặc cập nhật một agent
không làm hỏng biểu tượng. File chọn bản control-panel mới nhất còn trên máy.
"""
import html
import io
import json
import os
from pathlib import Path
import re
import runpy
import sys
import time
import traceback
import webbrowser

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.dirname(os.path.dirname(HERE))
# Bằng phiên bản thì theo thứ tự này.
PARTS = ('panel.py', 'inventory.py', 'projects.py', 'launcher.py', 'window.py', 'opener.py', 'report.py', 'tray.py', 'catalog.json', 'ui/index.html', 'ui/app.js', 'ui/style.css')
BASES = ('.claude/ba-ai-os', '.gemini/ba-ai-os', '.codex/ba-ai-os')


def version(folder):
    try:
        with open(os.path.join(folder, 'pack.json'), encoding='utf-8') as stream:
            value = json.load(stream)['version']
        match = re.match(r'(\d+(?:\.\d+)*)(-?)', value)
        # Cùng số thì bản thử (có hậu tố -) đứng sau bản chính thức.
        return [*map(int, match[1].split('.')), 0, 0][:3], not match[2]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def usable(folder):
    # Bản cài dở thiếu file thì bỏ qua, dùng bản đủ của agent khác.
    return version(folder) if all(os.path.isfile(os.path.join(folder, *p.split('/'))) for p in PARTS) else None


def source():
    """Thư mục đã tạo biểu tượng khi chạy thẳng từ bản tải về; chỉ dùng khi chưa agent nào có bảng điều khiển."""
    try:
        with open(os.path.join(HERE, 'launcher.json'), encoding='utf-8') as stream:
            folder = json.load(stream)['source']
        # Thư mục tạm có thể bị tài khoản khác dựng lại, nên chỉ chạy mã của chính người dùng.
        mine = os.name == 'nt' or all(os.stat(p).st_uid == os.getuid() for p in (folder, os.path.join(folder, 'panel.py'), os.path.join(folder, 'tray.py')))
        return folder if os.path.isabs(folder) and mine and usable(folder) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def find():
    best = None
    for base in BASES:
        folder = os.path.join(HOME, *base.split('/'), 'packs', 'control-panel')
        found = usable(folder)
        if found and (best is None or found > best[0]):
            best = found, folder
    return best[1] if best else source()


def explain(reason, detail='', page_wanted=True):
    """Mở từ biểu tượng thì không có cửa sổ lệnh, nên lỗi phải hiện thành trang. Khay tự chạy thì chỉ ghi lại."""
    try:
        with open(os.path.join(HERE, 'panel.log'), 'w', encoding='utf-8') as stream:
            stream.write(time.strftime('%Y-%m-%d %H:%M:%S ') + reason + '\n' + detail)
        if not page_wanted:
            return
        page = os.path.join(HERE, 'khong-mo-duoc.html')
        with open(page, 'w', encoding='utf-8') as stream:
            stream.write('<!doctype html><html lang="vi"><meta charset="utf-8"><title>Chưa mở được Bảng điều khiển BA</title>'
                         '<body style="font:16px/1.6 system-ui,sans-serif;max-width:38em;margin:12vh auto;padding:0 1.5em;color:#17202e">'
                         '<h1 style="font-size:1.5em">Chưa mở được Bảng điều khiển BA</h1><p>' + html.escape(reason) + '</p>'
                         '<p>Mở thư mục bộ cài bằng Claude Code, Codex hoặc Antigravity rồi nhắn: '
                         '<b>“Kiểm tra bộ cài ba-ai-os và mở bảng điều khiển giúp tôi.”</b></p></body></html>')
        webbrowser.open(Path(page).as_uri())
    except (OSError, ValueError, webbrowser.Error):
        pass


def main():
    tray = sys.argv[1:] == ['tray']
    if sys.version_info < (3, 11):
        explain('Máy đang dùng Python %d.%d. Bảng điều khiển cần Python 3.11 trở lên.' % sys.version_info[:2], page_wanted=not tray)
        return 1
    folder = find()
    if not folder and tray:
        return 1  # Tự chạy lúc đăng nhập: không bật trang lỗi khi người dùng chưa bấm gì.
    if not folder:
        explain('Không tìm thấy bảng điều khiển trong bộ cài. Có thể bộ cài đã được gỡ hoặc quay về bản cũ.')
        return 1
    sys.path.insert(0, folder)
    sys.argv = [os.path.join(folder, 'tray.py')] if tray else [os.path.join(folder, 'panel.py'), 'open', *sys.argv[1:]]
    errors = None
    if sys.stderr is None:  # pythonw không có nơi in lỗi; giữ lại để ghi vào panel.log.
        errors = sys.stderr = io.StringIO()
    try:
        runpy.run_path(sys.argv[0], run_name='__main__')
    except SystemExit as exc:
        if exc.code:
            explain('Bảng điều khiển dừng với lỗi. Hãy thử mở lại.', errors.getvalue() if errors else '', page_wanted=not tray)
        return exc.code or 0
    except Exception as exc:
        explain('Bảng điều khiển gặp lỗi ' + type(exc).__name__ + '.', traceback.format_exc(), page_wanted=not tray)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

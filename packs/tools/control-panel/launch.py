# SPDX-License-Identifier: MIT
"""Điểm mở cố định của Bảng điều khiển BA, được chép vào ~/.ai-os/panel.

Biểu tượng trỏ vào file này thay vì vào một agent, nên gỡ hoặc cập nhật một agent
không làm hỏng biểu tượng. File chọn bản control-panel mới nhất còn trên máy.
"""
import html
import json
import os
import re
import runpy
import sys
import time
import webbrowser

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.dirname(os.path.dirname(HERE))
# Bằng phiên bản thì theo thứ tự này.
BASES = ('.claude/ba-ai-os', '.gemini/ba-ai-os', '.codex/ba-ai-os')


def version(folder):
    try:
        with open(os.path.join(folder, 'pack.json'), encoding='utf-8') as stream:
            value = json.load(stream)['version']
        return tuple(int(n) for n in re.findall(r'\d+', value)[:3])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def find():
    best = None
    for base in BASES:
        folder = os.path.join(HOME, *base.split('/'), 'packs', 'control-panel')
        found = version(folder) if os.path.isfile(os.path.join(folder, 'panel.py')) else None
        if found and (best is None or found > best[0]):
            best = found, folder
    return best and best[1]


def explain(reason):
    """Mở từ biểu tượng thì không có cửa sổ lệnh, nên lỗi phải hiện thành trang."""
    try:
        with open(os.path.join(HERE, 'panel.log'), 'w', encoding='utf-8') as stream:
            stream.write(time.strftime('%Y-%m-%d %H:%M:%S ') + reason + '\n')
        page = os.path.join(HERE, 'khong-mo-duoc.html')
        with open(page, 'w', encoding='utf-8') as stream:
            stream.write('<!doctype html><html lang="vi"><meta charset="utf-8"><title>Chưa mở được Bảng điều khiển BA</title>'
                         '<body style="font:16px/1.6 system-ui,sans-serif;max-width:38em;margin:12vh auto;padding:0 1.5em;color:#17202e">'
                         '<h1 style="font-size:1.5em">Chưa mở được Bảng điều khiển BA</h1><p>' + html.escape(reason) + '</p>'
                         '<p>Mở thư mục bộ cài bằng Claude Code, Codex hoặc Antigravity rồi nhắn: '
                         '<b>“Kiểm tra bộ cài ba-ai-os và mở bảng điều khiển giúp tôi.”</b></p></body></html>')
        webbrowser.open('file:///' + page.replace(os.sep, '/').lstrip('/'))
    except OSError:
        pass


def main():
    if sys.version_info < (3, 11):
        explain('Máy đang dùng Python %d.%d. Bảng điều khiển cần Python 3.11 trở lên.' % sys.version_info[:2])
        return 1
    folder = find()
    if not folder:
        explain('Không tìm thấy bảng điều khiển trong bộ cài. Có thể bộ cài đã được gỡ hoặc quay về bản cũ.')
        return 1
    sys.path.insert(0, folder)
    sys.argv = [os.path.join(folder, 'panel.py'), 'open', *sys.argv[1:]]
    try:
        runpy.run_path(sys.argv[0], run_name='__main__')
    except SystemExit as exc:
        if exc.code:
            explain('Bảng điều khiển dừng với lỗi. Hãy thử mở lại.')
        return exc.code or 0
    except Exception as exc:
        explain('Bảng điều khiển gặp lỗi ' + type(exc).__name__ + '.')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

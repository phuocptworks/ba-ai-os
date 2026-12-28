# SPDX-License-Identifier: MIT
"""Mở agent đúng thư mục với câu đã soạn. Không bao giờ gửi thay người dùng và không đưa câu vào dòng lệnh."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import quote, urlencode

from inventory import AGENTS, own_environ

MAX_TEXT = 4000  # claude-cli:// nhận tối đa 5.000 ký tự.
# Liên kết có tài liệu chính thức: (giao thức, địa chỉ, tên tham số câu, tên tham số thư mục, nơi mở).
LINKS = {'claude-code': (('claude', 'claude://code/new', 'q', 'folder', 'app'), ('claude-cli', 'claude-cli://open', 'q', 'cwd', 'terminal')),
         'codex': (('codex', 'codex://new', 'prompt', 'path', 'app'),)}
# Antigravity chỉ có cờ chạy câu ngay (-i), nên mở trống để người dùng tự dán và gửi.
COMMANDS = {'claude-code': 'claude', 'antigravity': 'agy', 'codex': 'codex'}
TERMINALS = (('x-terminal-emulator', '-e'), ('gnome-terminal', '--'), ('konsole', '-e'), ('xfce4-terminal', '-x'), ('xterm', '-e'))
# Vào thư mục sau khi shell nạp xong cấu hình; agent thoát thì cửa sổ còn lại để đọc được lỗi.
SCRIPT = 'cd -- "$1" && "$2"; exec "$0"'


class OpenError(ValueError):
    pass


def registered(scheme, platform=sys.platform):
    """Máy có chương trình nhận loại liên kết này không."""
    try:
        if platform == 'win32':
            import winreg
            for root, name in ((winreg.HKEY_CLASSES_ROOT, scheme+r'\shell\open\command'),
                               (winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\Shell\Associations\UrlAssociations'+'\\'+scheme)):
                try:
                    winreg.OpenKey(root, name).Close()
                    return True
                except OSError:
                    continue
        elif platform.startswith('linux'):
            return bool(subprocess.run(['xdg-mime', 'query', 'default', 'x-scheme-handler/'+scheme], capture_output=True, stdin=subprocess.DEVNULL, timeout=5).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def command(name, home, platform=sys.platform):
    # Mở từ biểu tượng thì PATH thường thiếu các thư mục riêng của người dùng.
    folders = [*os.environ.get('PATH', '').split(os.pathsep), str(Path(home)/'.local/bin')]
    if platform == 'win32' and os.environ.get('APPDATA'):
        folders.append(os.path.join(os.environ['APPDATA'], 'npm'))
    # Tự duyệt từng thư mục, vì shutil.which trên Windows tìm cả ở thư mục đang đứng.
    return next((p for f in folders if os.path.isabs(f) for p in [shutil.which(os.path.join(f, name))] if p), None)


def terminal(platform=sys.platform):
    if platform == 'win32':
        return []
    if platform.startswith('linux') and (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        return next(([p, flag] for name, flag in TERMINALS for p in [shutil.which(name)] if p), None)
    return None


def way(runtime, home, platform=sys.platform):
    """Cách mở tốt nhất trên máy này: ưu tiên điền sẵn câu, rồi tới mở trống trong terminal. None khi không mở được."""
    for scheme, address, prompt, folder, place in LINKS.get(runtime, ()):
        if registered(scheme, platform):
            return {'fills': True, 'place': place, 'link': (address, prompt, folder)}
    program = command(COMMANDS[runtime], home, platform)
    window = terminal(platform)
    return {'fills': False, 'place': 'terminal', 'command': program, 'window': window} if program and window is not None else None


def ways(home):
    found = {r: way(r, home) for r in AGENTS}
    return {r: {'fills': w['fills'], 'place': w['place']} for r, w in found.items() if w}


def start(runtime, home, path, text, platform=sys.platform):
    text = ' '.join(''.join(c if c.isprintable() else ' ' for c in text).split())
    if len(text) > MAX_TEXT:
        raise OpenError('Câu này quá dài để điền sẵn. Hãy bấm Sao chép rồi tự dán vào agent.')
    if str(path).startswith(('\\\\', '//')):
        raise OpenError('Chưa mở được agent trong thư mục mạng. Hãy dùng thư mục trên máy.')
    found = way(runtime, home, platform) if runtime in AGENTS else None
    if not found:
        raise OpenError('Không thấy agent này trên máy. Hãy bấm Sao chép rồi tự mở agent.')
    options = {'env': own_environ(), 'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL}
    try:
        if 'link' in found:
            address, prompt, folder = found['link']
            url = address + '?' + urlencode({prompt: text, folder: str(path)}, quote_via=quote)
            if platform == 'win32':
                os.startfile(url)
            else:
                subprocess.Popen(['xdg-open', url], start_new_session=True, **options)
        elif platform == 'win32':
            # Cửa sổ lệnh mới cần bàn phím và màn hình riêng, nên không chuyển hướng gì.
            subprocess.Popen([found['command']], cwd=str(path), env=options['env'], creationflags=0x10)
        else:
            shell = os.environ.get('SHELL', '')
            shell = shell if os.path.basename(shell) in ('bash', 'zsh') and os.path.isfile(shell) else '/bin/bash'
            subprocess.Popen([*found['window'], shell, '-lic', SCRIPT, shell, str(path), found['command']], cwd=str(path), start_new_session=True, **options)
    except OSError:
        raise OpenError('Chưa mở được agent. Hãy bấm Sao chép rồi tự mở agent.') from None
    return {'fills': found['fills'], 'place': found['place']}

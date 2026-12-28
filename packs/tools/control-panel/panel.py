# SPDX-License-Identifier: MIT
"""Bảng điều khiển BA: máy chủ chạy theo lệnh, chỉ nghe 127.0.0.1, tự tắt khi không dùng."""
import sys
sys.dont_write_bytecode = True

import argparse
from collections import deque
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import threading
import time
import traceback
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from inventory import ACCEPTED, AGENTS, Inventory, accepted, is_link, read_json  # noqa: E402
import launcher  # noqa: E402
import opener  # noqa: E402
from projects import Projects  # noqa: E402
import report  # noqa: E402
import window  # noqa: E402

UI = HERE/'ui'
PREFIX = '/ba-control-panel'  # Thành tên cửa sổ dạng ứng dụng, để dock nhận đúng biểu tượng.
FILES = {'/': ('index.html', 'text/html'), '/index.html': ('index.html', 'text/html'),
         '/app.js': ('app.js', 'text/javascript'), '/style.css': ('style.css', 'text/css'), '/icon.svg': ('icon.svg', 'image/svg+xml')}
HEADERS = {'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
           'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff'}
MAX_BODY = 64*1024
NO_WINDOW = {'creationflags': 0x08000000} if os.name == 'nt' else {}


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def memory_module(home):
    """Nạp giao diện bộ nhớ: bản nằm cạnh trước, rồi tới bản mới nhất của agent khác."""
    if 'memory_ui' in sys.modules:
        return sys.modules['memory_ui']
    def version(folder):
        data, _ = read_json(folder/'pack.json')
        return tuple(int(n) if n.isdigit() else 0 for n in str((data or {}).get('version', '0')).split('.')[:3])
    others = sorted((Path(home)/a['base']/'packs/local-memory' for a in AGENTS.values()), key=version, reverse=True)
    for folder in (HERE.parent/'local-memory', *others):
        if (folder/'memory_ui.py').is_file():
            sys.path.insert(0, str(folder))
            import memory_ui
            return memory_ui
    raise Refused(409, 'Chưa có giao diện bộ nhớ trên máy. Hãy bật công cụ local-memory và cài bản mới của bộ này.')


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, home=None, idle_seconds=900):
        self.home = Path(home or Path.home()).absolute()
        self.idle = idle_seconds
        self.keys = [secrets.token_urlsafe(32)]  # Bấm mở hai lần liền thì cả hai trang đều vào được.
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.touched = time.monotonic()
        self.closing = False
        self.state = threading.Condition()
        self.active = 0
        self.stopped = False
        self.places = {}
        self.changed = {}
        self.faults = deque(maxlen=10)  # Lỗi của lần mở này, đã rút gọn; chỉ nằm trong bộ nhớ.
        self.opened = {}  # Mỗi dự án một máy chủ và một cổng riêng, để trang bộ nhớ không gọi được chức năng của bảng.
        super().__init__(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:%d' % self.server_address[1]
        self.url = f'http://{self.host}{PREFIX}/#k={self.key}'
        self.timeout = .2

    @property
    def key(self):
        """Mã mở phiên mới nhất chưa dùng."""
        return self.keys[-1] if self.keys else None

    @contextmanager
    def working(self):
        with self.state:
            if self.stopped:
                raise Refused(403, 'Bảng điều khiển đang đóng.')
            self.active += 1
        try:
            yield
        finally:
            with self.state:
                self.active -= 1
                self.touched = time.monotonic()
                self.state.notify_all()

    def renew(self):
        """Đường dẫn mới cho máy chủ đang chạy; None khi nó đang đóng."""
        with self.lock, self.state:
            if self.closing or self.stopped:
                return None
            self.keys = [*self.keys[-3:], secrets.token_urlsafe(32)]
            self.touched = time.monotonic()
            return f'http://{self.host}{PREFIX}/#k={self.key}'

    def finished(self):
        """Quyết định dừng và đánh dấu đã dừng trong cùng một khóa, để renew() không trả địa chỉ sắp tắt."""
        with self.state:
            self.stopped = self.closing or not (self.active or self.memory_open() or time.monotonic()-self.touched < self.idle)
            return self.stopped

    def memory_open(self):
        return any(thread.is_alive() for _, thread in list(self.opened.values()))

    def serve(self):
        try:
            # Còn trang bộ nhớ đang mở thì bảng cũng còn, để quay lại được.
            while not self.finished():
                self.handle_request()
        except KeyboardInterrupt:
            self.close_memory()
        finally:
            with self.state:
                self.stopped = True
            self.server_close()
            with self.state:
                self.state.wait_for(lambda: not self.active)
            # Đóng bảng không cắt ngang trang bộ nhớ; tiến trình chờ các trang đó tự tắt.
            for _, thread in list(self.opened.values()):
                while thread.is_alive():
                    thread.join(.5)  # Có hạn chờ thì Windows mới nhận được Ctrl+C.

    def close_memory(self):
        for memory, _ in list(self.opened.values()):
            memory.closing = True

    def handle_error(self, request, client_address):
        pass

    def open_project(self, key):
        path = Projects(self.home).path(key)
        module = memory_module(self.home)
        server, thread = self.opened.get(key, (None, None))
        if server and thread.is_alive():
            url = server.renew()
            if url:
                return url
            thread.join()  # Trang cũ đang đóng: chờ lượt ghi cuối xong rồi mới mở trang mới.
        server = module.Server(path)
        thread = threading.Thread(target=server.serve, args=(self.idle,))
        thread.start()
        self.opened[key] = server, thread
        return server.url


def text(body, name):
    value = body.get(name)
    if not isinstance(value, str) or not value.strip():
        raise Refused(400, 'Thiếu trường '+name+'.')
    return value


def inventory(server, body=None):
    found = Inventory(server.home)
    data = found.collect()
    server.places = found.places
    server.changed = found.changed
    data['openers'] = opener.ways(server.home)
    data['launcher'] = launcher.status(server.home)
    data['catalog'] = {k: v for k, v in found.catalog['skills'].items()}
    data['notice'] = (found.catalog['packs'].get('habit-to-skill') or {}).get('notice')
    return data


def make_report(server, body=None):
    return {'text': report.build(server.home, list(server.faults))}


def list_projects(server, body=None):
    projects = Projects(server.home)
    return {'projects': projects.list(), 'damaged': projects.damaged}


def add_project(server, body):
    return dict(id=Projects(server.home).add(body.get('path')), **list_projects(server))


def hide_project(server, body):
    Projects(server.home).hide(text(body, 'id'))
    return list_projects(server)


def open_project(server, body):
    return {'url': server.open_project(text(body, 'id'))}


def open_folder(server, body):
    # Chỉ nhận mã của vị trí đã kiểm kê, không nhận đường dẫn; chỉ mở thư mục, không chạy file.
    path = server.places.get(text(body, 'id'))
    if not path or not path.is_dir():
        raise Refused(404, 'Không còn thư mục này. Hãy bấm Kiểm tra lại.')
    if sys.platform == 'win32':
        # Dấu gạch cuối giữ Windows không chọn nhầm chương trình trùng tên thư mục, ví dụ X.exe cạnh X.
        os.startfile(str(path)+os.sep)
    else:
        command = 'open' if sys.platform == 'darwin' else 'xdg-open'
        try:
            subprocess.Popen([command, str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            raise Refused(409, 'Máy không có trình mở thư mục. Hãy dùng nút Sao chép đường dẫn.') from None
    return {}


def set_consent(server, body):
    runtime = text(body, 'agent')
    on = body.get('on')
    if runtime not in AGENTS or not isinstance(on, bool):
        raise Refused(400, 'Yêu cầu không hợp lệ.')
    found = Inventory(server.home).consent(runtime)
    if not found:
        raise Refused(404, 'Agent này chưa có công cụ tìm việc lặp lại.')
    if found['blocked']:
        raise Refused(409, found['blocked'])
    if on and not (Inventory(server.home).catalog['packs'].get('habit-to-skill') or {}).get('notice'):
        raise Refused(409, 'Không đọc được thông báo riêng tư nên chưa bật được quyền này.')
    # GEMINI_HOME có thể là cấu hình thường trực, không phải dấu hiệu đang chạy trong Antigravity.
    environ = {k: v for k, v in os.environ.items() if k != 'GEMINI_HOME'}
    script = server.home/AGENTS[runtime]['base']/'packs/habit-to-skill/habit_scan.py'
    try:
        done = subprocess.run([sys.executable, '-B', str(script), 'consent', 'on' if on else 'off', '--home', str(server.home)],
                              capture_output=True, encoding='utf-8', errors='replace', timeout=30, stdin=subprocess.DEVNULL, env=environ, **NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise Refused(500, 'Công cụ không trả lời. Quyền có thể chưa đổi, hãy bấm Kiểm tra lại.') from None
    if done.returncode:
        lines = done.stderr.strip().splitlines()
        raise Refused(409, lines[-1].removeprefix('LỖI: ') if lines and lines[-1].startswith('LỖI: ') else 'Chưa đổi được quyền.')
    return Inventory(server.home).consent(runtime)


def accept(server, body):
    """Nhớ hoặc quên đúng bản file bị sửa mà trang đang hiện; file đổi tiếp thì dấu không còn khớp."""
    part, on = text(body, 'part'), body.get('on')
    if not isinstance(on, bool) or part not in {f'{a}/{p}' for a in AGENTS for p in ('kit', 'company')}:
        raise Refused(400, 'Yêu cầu không hợp lệ.')
    shown = server.changed.get(part)
    if not shown:
        raise Refused(409, 'Danh sách file đã đổi. Hãy bấm Kiểm tra lại.')
    path = server.home/ACCEPTED
    if is_link(path.parent) or is_link(path.parent.parent):
        raise Refused(409, 'Không ghi qua thư mục là liên kết: ~/.ai-os.')
    files = {k: v for k, v in accepted(server.home).items() if k not in shown}
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    launcher.write(path, json.dumps({'schema': 1, 'files': {**files, **shown} if on else files}, ensure_ascii=False, indent=1).encode())
    return inventory(server)


def open_agent(server, body):
    projects = Projects(server.home)
    path = projects.path(text(body, 'id')) if body.get('id') else projects.folder_from(body.get('folder'))
    return opener.start(text(body, 'agent'), server.home, path, text(body, 'text'))


def set_launcher(server, body):
    action = body.get('action')
    if action not in ('create', 'remove', 'tray_on', 'tray_off'):
        raise Refused(400, 'Yêu cầu không hợp lệ.')
    return getattr(launcher, action)(server.home)


GET = {'/api/alive': lambda server, _: {},  # Đang gõ thì không tự tắt.
       '/api/inventory': inventory, '/api/projects': list_projects, '/api/report': make_report}
POST = {'/api/projects/add': add_project, '/api/projects/hide': hide_project, '/api/projects/open': open_project,
        '/api/open-folder': open_folder, '/api/consent': set_consent, '/api/accept': accept, '/api/agents/open': open_agent, '/api/launcher': set_launcher}


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def version_string(self):
        return 'control-panel'

    def end_headers(self):
        for name, value in HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def reply(self, status, data, kind='application/json'):
        if kind == 'application/json':
            data = json.dumps(data, ensure_ascii=False).encode('utf-8', 'replace')
        self.send_response(status)
        self.send_header('Content-Type', kind+('' if kind.startswith('image/') else '; charset=utf-8'))
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_error(self, code, message=None, explain=None):
        self.reply(400 if code < 500 or code == 501 else 500, {'error': 'Yêu cầu không hợp lệ.'})

    def header(self, name):
        values = self.headers.get_all(name, [])
        return values[0] if len(values) == 1 else None

    def body(self):
        length = self.header('Content-Length') or ''
        if not (length.isascii() and length.isdigit()) or self.headers.get('Transfer-Encoding') or int(length) > MAX_BODY:
            raise Refused(400, 'Độ dài nội dung không hợp lệ.')
        if (self.header('Content-Type') or '').split(';')[0].strip().lower() != 'application/json':
            raise Refused(400, 'Chỉ nhận application/json.')
        try:
            value = json.loads(self.rfile.read(int(length)).decode('utf-8'))
        except (ValueError, RecursionError, TimeoutError):
            raise Refused(400, 'JSON không hợp lệ.') from None
        if not isinstance(value, dict):
            raise Refused(400, 'JSON không hợp lệ.')
        return value

    def route(self, method):
        server = self.server
        # Chặn trang web khác trỏ tên miền về máy này.
        if self.header('Host') != server.host:
            raise Refused(403, 'Địa chỉ truy cập không được phép.')
        path = urlsplit(self.path).path
        if not path.startswith('/api/'):
            path = path.removeprefix(PREFIX) if path.startswith(PREFIX+'/') else path
            if method != 'GET' or path not in FILES:
                raise Refused(404, 'Không có trang này.')
            name, kind = FILES[path]
            if (UI/name).is_symlink() or not (UI/name).is_file():
                raise Refused(404, 'Thiếu file giao diện.')
            return self.reply(200, (UI/name).read_bytes(), kind)
        if any(v not in ('same-origin', 'none') for v in self.headers.get_all('Sec-Fetch-Site', [])):
            raise Refused(403, 'Yêu cầu từ trang khác bị từ chối.')
        if method == 'POST' and self.header('Origin') != 'http://'+server.host:
            raise Refused(403, 'Yêu cầu từ trang khác bị từ chối.')
        if method == 'POST' and path == '/api/session':
            key = self.body().get('key')
            with server.lock:
                known = [k for k in server.keys if isinstance(key, str) and secrets.compare_digest(key.encode('utf-8', 'replace'), k.encode())]
                if not known:
                    raise Refused(403, 'Đường dẫn này đã được dùng.')
                server.keys.remove(known[0])
                server.touched = time.monotonic()
            return self.reply(200, {'token': server.token})
        token = (self.header('X-Panel-Token') or '').encode('utf-8', 'replace')
        if not secrets.compare_digest(token, server.token.encode()):
            raise Refused(403, 'Phiên không hợp lệ hoặc đã hết hạn.')
        server.touched = time.monotonic()
        if method == 'POST' and path == '/api/close':
            self.body()
            with server.working():
                server.closing = True
                self.reply(200, {})
            return
        action = (GET if method == 'GET' else POST).get(path)
        if not action:
            raise Refused(404, 'Không có chức năng này.')
        argument = None if method == 'GET' else self.body()
        with server.working():
            with server.lock:
                result = action(server, argument)
        self.reply(200, result)

    def handle_method(self, method):
        try:
            self.route(method)
        except Refused as exc:
            self.reply(exc.status, {'error': str(exc)})
        except ValueError as exc:
            self.reply(400, {'error': str(exc)})
        except OSError:
            self.remember()
            self.reply(500, {'error': 'Không đọc hoặc ghi được dữ liệu. Kiểm tra quyền truy cập rồi thử lại.'})
        except Exception as exc:
            self.remember()
            print('CẢNH BÁO: lỗi bảng điều khiển: '+type(exc).__name__, file=sys.stderr)
            self.reply(500, {'error': 'Bảng điều khiển gặp lỗi. Hãy thử lại.'})

    def remember(self):
        """Giữ lỗi vừa gặp cho báo cáo lỗi. Địa chỉ lạ không được chép lại."""
        path = urlsplit(self.path).path
        self.server.faults.append((time.strftime('%H:%M:%S'), path if path in GET or path in POST else 'trang', report.trace(traceback.format_exc())))

    def do_GET(self):
        self.handle_method('GET')

    def do_POST(self):
        self.handle_method('POST')


def run(open_browser=True, idle_minutes=15, home=None):
    if not idle_minutes > 0:
        raise ValueError('--idle-minutes phải lớn hơn 0')
    server = Server(home, idle_minutes*60)

    def browse():
        if not window.show(server.url):
            print('Không mở được trình duyệt; hãy tự mở địa chỉ trên.', flush=True)
            if sys.stdout is None:  # Mở từ biểu tượng Windows: không có cửa sổ để in.
                launcher.log(server.home, 'Không mở được trình duyệt mặc định.')

    print('Bảng điều khiển BA: '+server.url, flush=True)
    print(f'Tự tắt sau {idle_minutes:g} phút không dùng, hoặc bấm Đóng trên trang.', flush=True)
    if open_browser:
        threading.Thread(target=browse, daemon=True).start()
    try:
        server.serve()
    except KeyboardInterrupt:
        server.close_memory()
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description='Bảng điều khiển BA: tình trạng bộ cài, skill, dự án và bộ nhớ')
    parser.add_argument('action', nargs='?', default='open', choices=['open', 'inventory', 'report', 'launcher'])
    parser.add_argument('change', nargs='?', choices=['status', 'create', 'remove', 'tray_on', 'tray_off'], default='status', help='Dùng với launcher')
    parser.add_argument('--home', type=Path, help='Thư mục home thay thế (dùng khi kiểm thử)')
    parser.add_argument('--no-open', action='store_true')
    parser.add_argument('--idle-minutes', type=float, default=15)
    args = parser.parse_args(argv)
    home = (args.home or Path.home()).absolute()
    try:
        if args.action == 'open':
            return run(not args.no_open, args.idle_minutes, home)
        if args.action == 'report':
            print(report.build(home), end='')
            return 0
        result = Inventory(home).collect() if args.action == 'inventory' else getattr(launcher, args.change)(home)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError) as exc:
        print('LỖI: ' + (str(exc) if isinstance(exc, ValueError) else 'Không đọc hoặc ghi được file.'), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

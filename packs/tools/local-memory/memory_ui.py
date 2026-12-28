# SPDX-License-Identifier: MIT
"""Máy chủ giao diện chạy theo lệnh, chỉ nghe 127.0.0.1, phục vụ đúng một dự án."""
from contextlib import contextmanager
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import combinations
import json
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser

from local_memory import LocalMemory
from memory_store import ID, IndexDirty, PartialDelete, Stale, Store, clean, fold, validate, warn

UI = Path(__file__).resolve().parent/'ui'
# Danh sách cố định: đường dẫn khác, kể cả có .., đều trả 404.
FILES = {'/': ('index.html', 'text/html'), '/index.html': ('index.html', 'text/html'),
         '/app.js': ('app.js', 'text/javascript'), '/style.css': ('style.css', 'text/css'),
         '/vendor/force-graph.min.js': ('vendor/force-graph.min.js', 'text/javascript'),
         '/vendor/3d-force-graph.min.js': ('vendor/3d-force-graph.min.js', 'text/javascript')}
HEADERS = {'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
           'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff'}
MAX_BODY = 256*1024


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def fact(store, r, replaced):
    today = date.today().isoformat()
    replaced_from = store.superseded_from.get(r['id'], '9999-12-31')
    # Fact bị thay ngay từ ngày bắt đầu sẽ không bao giờ có hiệu lực.
    status = ('superseded' if replaced_from <= max(today, r['valid_from']) else
              'future' if r['valid_from'] > today else 'active' if store.active(r) else 'expired')
    keys = ('id', 'text', 'source', 'author', 'valid_from', 'created', 'tags', 'entities', 'relations', 'supersedes')
    return dict({k: r[k] for k in keys}, status=status, effective_to=store.ends[r['id']],
                superseded_by=sorted(replaced.get(r['id'], [])))


def all_facts(store):
    replaced = {}
    for r in store.facts.values():
        for target in r['supersedes']:
            replaced.setdefault(target, []).append(r['id'])
    return [fact(store, r, replaced) for r in store.facts.values()]


def overview(store):
    facts = all_facts(store)
    counts = dict.fromkeys(('active', 'superseded', 'expired', 'future'), 0)
    entities = set(); relations = set(); unlinked = 0
    for f in facts:
        counts[f['status']] += 1
        entities.update(map(fold, f['entities']))
        for a, verb, b in f['relations']:
            entities.update((fold(a), fold(b)))
            relations.add((fold(a), fold(verb), fold(b)))
        unlinked += not (f['entities'] or f['relations'] or f['supersedes'] or f['superseded_by'])
    counts.update(entities=len(entities), relations=len(relations), unlinked=unlinked)
    pairs = sorted({pair for ids in store.conflicts.values() for pair in combinations(ids, 2)})
    return {'project': store.local.project_root.name, 'path': str(store.local.project_root), 'counts': counts,
            'conflicts': pairs, 'bytes': store.fact_bytes, 'rev': store.rev()}


def field(body, name, kind=str):
    value = body.get(name)
    if not isinstance(value, kind) or kind is str and not value.strip():
        raise Refused(400, 'Thiếu hoặc sai trường '+name+'.')
    return value


def target(store, body):
    """Kiểm rev trước rồi mới tìm ID: fact vừa bị agent xóa phải báo 409."""
    store.check_rev(field(body, 'rev'))
    fid = field(body, 'id')
    if not ID.fullmatch(fid) or fid not in store.facts:
        raise Refused(404, 'Không có fact này.')
    return fid


def replace_fact(store, body):
    fid = target(store, body)
    old = store.facts[fid]
    if any(fid in r['supersedes'] for r in store.facts.values()):
        raise Refused(409, 'Fact này đã được thay bằng bản khác. Hãy mở bản mới nhất rồi sửa.')
    start = max(date.today().isoformat(), old['valid_from'])
    value = {k: body.get(k, old[k]) for k in ('text', 'source', 'entities', 'relations', 'tags')}
    value.update(supersedes=[fid], valid_from=start)
    if value['source'] == '':
        value['source'] = 'chưa rõ'
    new = validate(value)
    if all(new[k] == old[k] for k in ('text', 'source', 'entities', 'relations', 'tags')):
        raise Refused(400, 'Chưa có thay đổi nào để lưu.')
    # Giữ ngày hết hiệu lực đã hẹn trước, để sửa chữ không kéo dài quy định. Fact tới đây chưa có
    # bản thay nào, nên ends chỉ gồm valid_to và sự kiện expire, không lẫn ngày của bản hẹn trước.
    end = store.ends[fid]
    if end and end > start:
        value['valid_to'] = end
    if body.get('reason'):
        value['reason'] = body['reason']
    return {'id': store.add([value], rev=body['rev'])[0]['id']}


def expire_fact(store, body):
    fid = target(store, body)
    reason = body.get('reason')
    if not isinstance(reason, str) or not reason.strip():
        raise Refused(400, 'Cần nhập lý do hết hiệu lực.')
    return {'id': store.expire(fid, field(body, 'date'), reason, rev=body['rev'])[0]['id']}


def delete_fact(store, body):
    mode = body.get('mode')
    if mode not in ('single', 'with_history', 'restore_previous'):
        raise Refused(400, 'Cách xóa không hợp lệ.')
    preview = field(body, 'preview', bool)
    flags = mode == 'with_history', mode == 'restore_previous'
    if preview:
        with store.writer():
            ids, revived = store.delete_plan(target(store, body), *flags)
        return {'delete': ids, 'becomes_active': revived}
    fid = target(store, body)
    try:
        return {'deleted': store.delete(fid, *flags, rev=body['rev']), 'index_clean': True}
    except IndexDirty as exc:
        return {'deleted': exc.ids, 'index_clean': False}


def search(store, query):
    q = parse_qs(query).get('q', [''])[0]
    return {'hits': [{k: h[k] for k in ('id', 'score', 'weak')} for h in store.search([q], limit=30, history=True)]}


GET = {'/api/overview': lambda store, query: overview(store),
       '/api/facts': lambda store, query: {'rev': store.rev(), 'facts': all_facts(store)},
       '/api/search': search}
POST = {'/api/replace': replace_fact, '/api/expire': expire_fact, '/api/delete': delete_fact}


class Server(ThreadingHTTPServer):
    # Kết nối mở sẵn hoặc gửi nhỏ giọt không được giữ tiến trình; việc đang chạy được đếm riêng.
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, project_root):
        self.project_root = Path(project_root).resolve()
        self.keys = [secrets.token_urlsafe(32)]  # Bấm mở hai lần liền thì cả hai trang đều vào được.
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()  # Mỗi lúc một Store, tránh tranh chỉ mục.
        self.touched = time.monotonic()
        self.closing = False
        self.state = threading.Condition()
        self.active = 0
        self.stopped = False
        super().__init__(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:%d' % self.server_address[1]
        self.url = f'http://{self.host}/#k={self.key}'
        self.timeout = .2

    @property
    def key(self):
        """Mã mở phiên mới nhất chưa dùng."""
        return self.keys[-1] if self.keys else None

    @contextmanager
    def working(self):
        with self.state:
            if self.stopped:
                raise Refused(403, 'Máy chủ đang đóng.')
            self.active += 1
        try:
            yield
        finally:
            with self.state:
                self.active -= 1
                self.touched = time.monotonic()
                self.state.notify_all()

    def renew(self):
        """Cấp mã mở phiên mới cho trang đang chạy; trả None khi trang đang tự đóng."""
        with self.lock, self.state:
            if self.closing or self.stopped:
                return None
            self.keys = [*self.keys[-3:], secrets.token_urlsafe(32)]
            self.touched = time.monotonic()
            return f'http://{self.host}/#k={self.key}'

    def finished(self, idle_seconds):
        """Quyết định dừng và đánh dấu đã dừng trong cùng một khóa, để renew() không trả địa chỉ sắp tắt."""
        with self.state:
            self.stopped = self.closing or not (self.active or time.monotonic()-self.touched < idle_seconds)
            return self.stopped

    def serve(self, idle_seconds):
        try:
            while not self.finished(idle_seconds):
                self.handle_request()
        finally:
            with self.state:
                self.stopped = True
            self.server_close()
            # Chờ lượt đang chạy xong và không nhận thêm, rồi mới cho tiến trình thoát.
            with self.state:
                self.state.wait_for(lambda: not self.active)

    def handle_error(self, request, client_address):
        pass  # Trình duyệt ngắt kết nối; không in traceback có thể chứa dữ liệu.


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def version_string(self):
        return 'local-memory'

    def end_headers(self):
        for name, value in HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def reply(self, status, data, kind='application/json'):
        if kind == 'application/json':
            data = json.dumps(data, ensure_ascii=False).encode('utf-8', 'replace')
        self.send_response(status)
        self.send_header('Content-Type', kind+'; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_error(self, code, message=None, explain=None):
        # Lỗi do http.server tự phát (phương thức lạ, dòng yêu cầu hỏng) cũng không lặp lại nội dung.
        self.reply(400 if code < 500 or code == 501 else 500, {'error': 'Yêu cầu không hợp lệ.'})

    def header(self, name):
        values = self.headers.get_all(name, [])
        return values[0] if len(values) == 1 else None

    def body(self):
        length = self.header('Content-Length') or ''
        if not (length.isascii() and length.isdigit()) or self.headers.get('Transfer-Encoding'):
            raise Refused(400, 'Thiếu độ dài nội dung.')
        length = int(length)
        if length > MAX_BODY:
            # Đọc bỏ phần vừa phải để trình duyệt nhận được câu trả lời.
            if length <= 8*MAX_BODY:
                try:
                    self.rfile.read(length)
                except TimeoutError:
                    pass
            raise Refused(400, 'Nội dung gửi lên quá lớn (tối đa 256 KB).')
        try:
            raw = self.rfile.read(length)
        except TimeoutError:
            raw = b''
        if len(raw) != length:
            raise Refused(400, 'Nội dung gửi lên không đủ độ dài.')
        if (self.header('Content-Type') or '').split(';')[0].strip().lower() != 'application/json':
            raise Refused(400, 'Chỉ nhận application/json.')
        try:
            value = json.loads(raw.decode('utf-8'))
        except (ValueError, RecursionError):
            raise Refused(400, 'JSON không hợp lệ.') from None
        if not isinstance(value, dict):
            raise Refused(400, 'JSON không hợp lệ.')
        return value

    def route(self, method):
        server = self.server
        if self.header('Host') != server.host:
            raise Refused(403, 'Địa chỉ truy cập không được phép.')
        url = urlsplit(self.path)
        if not url.path.startswith('/api/'):
            if method != 'GET' or url.path not in FILES:
                raise Refused(404, 'Không có trang này.')
            name, kind = FILES[url.path]
            path = UI/name
            if path.is_symlink() or not path.is_file():
                raise Refused(404, 'Thiếu file giao diện.')
            return self.reply(200, path.read_bytes(), kind)
        if any(v not in ('same-origin', 'none') for v in self.headers.get_all('Sec-Fetch-Site', [])):
            raise Refused(403, 'Yêu cầu từ trang khác bị từ chối.')
        if method == 'POST' and self.header('Origin') != 'http://'+server.host:
            raise Refused(403, 'Yêu cầu từ trang khác bị từ chối.')
        if method == 'POST' and url.path == '/api/session':
            key = self.body().get('key')
            with server.lock:
                known = [k for k in server.keys if isinstance(key, str) and secrets.compare_digest(key.encode('utf-8', 'replace'), k.encode())]
                if not known:
                    raise Refused(403, 'Mã mở phiên sai hoặc đã dùng. Hãy mở lại từ Bảng điều khiển BA hoặc chạy lại lệnh mở giao diện.')
                server.keys.remove(known[0])
                server.touched = time.monotonic()
            return self.reply(200, {'token': server.token, 'project': server.project_root.name, 'path': str(server.project_root)})
        token = (self.header('X-Memory-Token') or '').encode('utf-8', 'replace')
        if not secrets.compare_digest(token, server.token.encode()):
            raise Refused(403, 'Phiên không hợp lệ hoặc đã hết hạn.')
        server.touched = time.monotonic()
        if method == 'POST' and url.path == '/api/close':
            self.body()
            with server.working():
                server.closing = True  # Đặt trước: trang có thể đã đóng, gửi trả lời sẽ lỗi.
                self.reply(200, {})
            return
        action = (GET if method == 'GET' else POST).get(url.path)
        if not action:
            raise Refused(404, 'Không có chức năng này.')
        argument = url.query if method == 'GET' else self.body()
        with server.working():
            with server.lock:
                store = Store(LocalMemory(server.project_root))
                try:
                    result = clean(action(store, argument))
                finally:
                    store.close()
            if method == 'POST':
                return self.reply(200, result)
        self.reply(200, result)  # Tải dữ liệu chậm không được giữ máy chủ khi đóng.

    def handle_method(self, method):
        try:
            self.route(method)
        except Refused as exc:
            self.reply(exc.status, {'error': str(exc)})
        except Stale as exc:
            self.reply(409, {'error': str(exc)})
        except PartialDelete as exc:
            self.reply(500, {'error': str(exc)})
        except UnicodeError:
            self.reply(400, {'error': 'Nội dung có ký tự không hợp lệ.'})
        except ValueError as exc:
            # ValueError của kho là câu tiếng Việt, không lặp lại nội dung fact.
            self.reply(400, {'error': str(exc)})
        except OSError:
            self.reply(500, {'error': 'Không đọc hoặc ghi được dữ liệu. Kiểm tra quyền truy cập rồi thử lại.'})
        except Exception as exc:
            warn('Lỗi máy chủ giao diện: '+type(exc).__name__)
            self.reply(500, {'error': 'Máy chủ gặp lỗi. Hãy thử lại.'})

    def do_GET(self):
        self.handle_method('GET')

    def do_POST(self):
        self.handle_method('POST')


def run(project_root, open_browser=True, idle_minutes=15):
    if not Path(project_root).is_dir():
        raise ValueError('Không có thư mục dự án')
    if not idle_minutes > 0:
        raise ValueError('--idle-minutes phải lớn hơn 0')
    server = Server(project_root)

    def browse():
        try:
            opened = webbrowser.open(server.url)
        except (webbrowser.Error, OSError):
            opened = False
        if not opened:
            print('Không mở được trình duyệt; hãy tự mở địa chỉ trên.', flush=True)

    try:
        print('Giao diện bộ nhớ: '+server.url, flush=True)
        print(f'Tắt bằng nút Đóng, Ctrl+C, hoặc tự tắt sau {idle_minutes:g} phút không dùng.', flush=True)
        if open_browser:
            # Trình duyệt dòng lệnh chặn tới khi thoát, nên mở ở luồng riêng trong lúc máy chủ phục vụ.
            threading.Thread(target=browse, daemon=True).start()
        server.serve(idle_minutes*60)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print('Đã đóng giao diện.', flush=True)
    return 0

# SPDX-License-Identifier: MIT
"""Máy chủ giao diện local-memory, kiểm qua HTTP thật trên 127.0.0.1."""
from http.client import HTTPConnection
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
import webbrowser
from pathlib import Path
from unittest.mock import patch

from core.engine import copy_sources
from scripts import allowlist_tool
from tests import test_memory_v2 as base
from tests.helpers import ROOT

ms, CLI = base.ms, base.CLI
import memory_ui  # noqa: E402  (đường dẫn pack được test_memory_v2 nạp)

SCRIPT = '<script>alert(1)</script> & "nháy" </script>'


class MemoryUiTests(unittest.TestCase):
    add = base.MemoryV2Tests.add
    cli = base.MemoryV2Tests.cli

    def setUp(self):
        base.MemoryV2Tests.setUp(self)
        self.project.mkdir(exist_ok=True)
        # File giao diện giả: test không phụ thuộc phần front end.
        ui = self.base/'ui'; (ui/'vendor').mkdir(parents=True)
        for name, _ in memory_ui.FILES.values():
            (ui/name).write_text('giả '+name, encoding='utf-8')
        (self.base/'bi-mat.txt').write_text('ngoài danh sách', encoding='utf-8')
        fake = patch.object(memory_ui, 'UI', ui); fake.start(); self.addCleanup(fake.stop)
        self.server, self.token = self.start(self.project)

    def start(self, project, login=True, idle=60):
        server = memory_ui.Server(project)
        thread = threading.Thread(target=server.serve, args=(idle,))
        thread.start()

        def stop():
            server.closing = True
            thread.join(20)
            self.assertFalse(thread.is_alive())

        self.addCleanup(stop)
        self.thread = thread
        if not login:
            return server, None
        status, data, _ = self.request('POST', '/api/session', {'key': server.key}, server=server, token=None)
        self.assertEqual(status, 200)
        return server, data['token']

    def request(self, method, path, body=None, server=None, token='', headers=None, raw=None):
        server = server or self.server
        sent = {'Host': server.host}
        if method == 'POST':
            sent.update({'Origin': 'http://'+server.host, 'Content-Type': 'application/json'})
        if token == '':
            token = self.token
        if token:
            sent['X-Memory-Token'] = token
        for name, value in (headers or {}).items():
            sent.pop(name, None)
            if value is not None:
                sent[name] = value
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        connection = HTTPConnection('127.0.0.1', server.server_address[1], timeout=20)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for name, value in sent.items():
                connection.putheader(name, value)
            if data is not None:
                connection.putheader('Content-Length', str(len(data)))
            connection.endheaders(data)
            response = connection.getresponse()
            content = response.read()
            if response.headers.get_content_type() == 'application/json':
                content = json.loads(content)
            return response.status, content, response.headers
        finally:
            connection.close()

    def get(self, path, status=200, **kw):
        got, data, _ = self.request('GET', path, **kw)
        self.assertEqual(got, status, data)
        return data

    def post(self, path, body, status=200, **kw):
        got, data, _ = self.request('POST', path, body, **kw)
        self.assertEqual(got, status, data)
        return data

    def rev(self):
        return self.get('/api/overview')['rev']

    def facts(self):
        return {f['id']: f for f in self.get('/api/facts')['facts']}

    def test_key_is_single_use(self):
        server, _ = self.start(self.project, login=False)
        self.assertRegex(server.url, r'^http://127\.0\.0\.1:\d+/#k=[\w-]{32,}$')
        key = server.key
        for wrong in ('sai', 'khóa', None, 1):
            self.post('/api/session', {'key': wrong}, 403, server=server, token=None)
        data = self.post('/api/session', {'key': key}, server=server, token=None)
        self.assertEqual((data['project'], data['path']), (self.project.name, str(self.project.resolve())))
        again = self.post('/api/session', {'key': key}, 403, server=server, token=None)
        self.assertIn('đã dùng', again['error'])

    def test_missing_or_wrong_token(self):
        for token in (None, 'sai', self.token+'x'):
            for path in ('/api/overview', '/api/facts', '/api/search?q=a'):
                self.get(path, 403, token=token)
            for path in ('/api/replace', '/api/expire', '/api/delete', '/api/close'):
                self.post(path, {}, 403, token=token)
        self.assertFalse(self.server.closing)

    def test_foreign_host_origin_and_fetch_site(self):
        port = self.server.server_address[1]
        for host in ('evil.example:%d' % port, 'localhost:%d' % port, '127.0.0.1', None):
            self.get('/api/overview', 403, headers={'Host': host})
            self.get('/', 403, headers={'Host': host})
        for origin in ('http://evil.example', 'null', None, 'http://127.0.0.1:1'):
            self.post('/api/close', {}, 403, headers={'Origin': origin})
        for site in ('cross-site', 'same-site'):
            self.get('/api/overview', 403, headers={'Sec-Fetch-Site': site})
        for site in ('same-origin', 'none'):
            self.get('/api/overview', headers={'Sec-Fetch-Site': site})
        self.assertFalse(self.server.closing)

    def test_body_limits_and_content_type(self):
        self.post('/api/expire', None, 400, raw=b'{"a":"'+b'x'*(memory_ui.MAX_BODY)+b'"}')
        for kind in ('text/plain', 'application/x-www-form-urlencoded', None):
            self.post('/api/close', {}, 400, headers={'Content-Type': kind})
        for raw in (b'{', b'[]', b'\xff', b'['*100000):
            self.post('/api/expire', None, 400, raw=raw)
        self.post('/api/expire', None, 400)  # không có Content-Length
        self.assertFalse(self.server.closing)

    def test_fixed_files_headers_and_traversal(self):
        for path, (name, kind) in memory_ui.FILES.items():
            status, content, headers = self.request('GET', path, token=None)
            self.assertEqual((status, content.decode()), (200, 'giả '+name))
            self.assertEqual(headers.get_content_type(), kind)
        for path in ('/../bi-mat.txt', '/vendor/../../bi-mat.txt', '/%2e%2e/bi-mat.txt', '//etc/passwd',
                     '/vendor/NOTICES.txt', '/app.js/', '/api/../app.js'):
            status, content, _ = self.request('GET', path)
            self.assertEqual(status, 404, path)
            self.assertNotIn('ngoài danh sách', json.dumps(content, ensure_ascii=False))
        for method, path in (('GET', '/'), ('GET', '/api/nothing'), ('OPTIONS', '/api/facts'), ('PUT', '/api/facts')):
            status, _, headers = self.request(method, path)
            self.assertLess(status, 500)
            for name, value in memory_ui.HEADERS.items():
                self.assertEqual(headers[name], value)
            self.assertIsNone(headers['Access-Control-Allow-Origin'])
        self.assertIn("default-src 'none'; script-src 'self';", memory_ui.HEADERS['Content-Security-Policy'])

    def test_overview_facts_and_search(self):
        self.assertEqual(self.get('/api/overview')['counts'],
                         dict.fromkeys(('active', 'superseded', 'expired', 'future', 'entities', 'relations', 'unlinked'), 0))
        old = self.add('Bảo hành 6 tháng', valid_from='2026-01-01')
        left = self.add('Bảo hành 12 tháng', valid_from='2026-02-01', supersedes=[old])
        right = self.add('Bảo hành 18 tháng', valid_from='2026-03-01', supersedes=[old])
        gone = self.add('Đổi trả trong 7 ngày', valid_to='2026-02-01', valid_from='2026-01-01')
        later = self.add(SCRIPT, valid_from='2999-01-01', entities=['Booking'], relations=[['Booking', 'dùng', 'OTP']], tags=['x'])
        data = self.get('/api/overview')
        self.assertEqual(data['counts'], {'active': 2, 'superseded': 1, 'expired': 1, 'future': 1,
                                          'entities': 2, 'relations': 1, 'unlinked': 1})
        self.assertEqual(data['conflicts'], [sorted([left, right])])
        self.assertGreater(data['bytes'], 0)
        facts = self.facts()
        self.assertEqual({i: f['status'] for i, f in facts.items()},
                         {old: 'superseded', left: 'active', right: 'active', gone: 'expired', later: 'future'})
        self.assertEqual(facts[old]['superseded_by'], sorted([left, right]))
        self.assertEqual(facts[old]['effective_to'], '2026-02-01')
        self.assertEqual(set(facts[later]), {'id', 'text', 'source', 'author', 'status', 'valid_from', 'effective_to',
                                             'created', 'tags', 'entities', 'relations', 'supersedes', 'superseded_by'})
        # Nội dung có thẻ HTML được trả nguyên dạng JSON.
        self.assertEqual(facts[later]['text'], SCRIPT)
        hits = self.get('/api/search?q=b%E1%BA%A3o+h%C3%A0nh')['hits']
        self.assertIn(old, {h['id'] for h in hits})
        self.assertEqual(set(hits[0]), {'id', 'score', 'weak'})
        self.assertEqual(self.get('/api/search?q=')['hits'], [])
        for i in range(35):
            self.add(f'Bảo hành gói {i}')
        self.assertEqual(len(self.get('/api/search?q=b%E1%BA%A3o+h%C3%A0nh')['hits']), 30)

    def test_replace_metadata_expire_and_errors(self):
        fid = self.add('Giữ chỗ 15 phút', entities=['Booking'], valid_to='2999-01-01')
        new = self.post('/api/replace', {'id': fid, 'rev': self.rev(), 'text': 'Giữ chỗ 15 phút', 'source': 'ADR-009',
                                         'entities': ['Booking'], 'relations': [], 'tags': [], 'reason': 'Bổ sung nguồn'})['id']
        facts = self.facts()
        self.assertEqual((facts[new]['source'], facts[new]['supersedes'], facts[new]['status']), ('ADR-009', [fid], 'active'))
        self.assertEqual((facts[fid]['source'], facts[fid]['status']), ('ADR-001', 'superseded'))
        self.assertEqual(facts[new]['effective_to'], '2999-01-01')
        self.assertIn('Bổ sung nguồn', self.cli('show', new).stdout.decode())
        for body in ({'date': 'hôm nay', 'reason': 'x'}, {'date': '2026-01-01', 'reason': ' '}, {'reason': 'x'}):
            error = self.post('/api/expire', dict(body, id=new, rev=self.rev()), 400)['error']
            self.assertNotIn('Invalid', error)
        secret = self.post('/api/replace', {'id': new, 'rev': self.rev(), 'text': 'password=S3cret!9x'}, 400)
        self.assertNotIn('S3cret', secret['error'])
        self.assertEqual(self.post('/api/expire', {'id': new, 'rev': self.rev(), 'date': '2026-01-01', 'reason': ''}, 400),
                         {'error': 'Cần nhập lý do hết hiệu lực.'})
        blank = self.post('/api/replace', {'id': new, 'rev': self.rev(), 'source': ''})['id']
        self.assertEqual(self.facts()[blank]['source'], 'chưa rõ')
        new = blank
        for path in ('/api/replace', '/api/expire'):
            self.post(path, {'id': '20260101-00000000', 'rev': self.rev()}, 404)
            self.post(path, {'id': '../../x', 'rev': self.rev()}, 404)
            self.post(path, {'id': new}, 400)
        self.post('/api/delete', {'id': new, 'rev': self.rev(), 'mode': 'all', 'preview': True}, 400)
        self.post('/api/delete', {'id': new, 'rev': self.rev(), 'mode': 'single'}, 400)
        self.post('/api/delete', {'id': new, 'rev': self.rev(), 'mode': 'single', 'preview': True}, 400)
        event = self.post('/api/expire', {'id': new, 'rev': self.rev(), 'date': '2026-01-01', 'reason': 'Ngừng'})['id']
        self.assertNotIn(event, self.facts())
        self.assertEqual(self.facts()[new]['status'], 'expired')

    def test_stale_rev_after_cli_write(self):
        fid = self.add()
        rev = self.rev()
        self.assertEqual(self.cli('add', '--text', 'CLI ghi xen', '--source', 'test').returncode, 0)
        for path, body in (('/api/replace', {'text': 'mới'}), ('/api/expire', {'date': '2026-01-01', 'reason': 'x'}),
                           ('/api/delete', {'mode': 'single', 'preview': True}),
                           ('/api/delete', {'mode': 'single', 'preview': False})):
            error = self.post(path, dict(body, id=fid, rev=rev), 409)['error']
            self.assertEqual(error, 'Bộ nhớ vừa được agent khác cập nhật. Hãy xem lại rồi thử lại.')
        self.assertEqual(len(self.facts()), 2)

    def test_rev_is_checked_under_write_lock(self):
        fid = self.add()
        rev = self.rev()
        writer = ms.Store.writer
        injected = []

        def racing(store):
            if not injected:
                injected.append(True)  # CLI chen vào sau lần kiểm đầu, trước khi lấy khóa.
                self.assertEqual(self.cli('add', '--text', 'Chen ngang', '--source', 'test').returncode, 0)
            return writer(store)

        for path, body in (('/api/replace', {'text': 'mới'}), ('/api/expire', {'date': '2026-01-01', 'reason': 'x'}),
                           ('/api/delete', {'mode': 'single', 'preview': False})):
            injected.clear()
            rev = self.rev()
            with patch.object(ms.Store, 'writer', racing):
                self.post(path, dict(body, id=fid, rev=rev), 409)
            for extra in [i for i, f in self.facts().items() if f['text'] == 'Chen ngang']:
                self.s.refresh(); self.s.delete(extra)
        self.assertEqual({i: f['status'] for i, f in self.facts().items()}, {fid: 'active'})

    def test_delete_preview_then_delete(self):
        old = self.add('Bảo hành 6 tháng', valid_from='2026-01-01')
        new = self.add('Bảo hành 12 tháng', valid_from='2026-02-01', supersedes=[old])
        body = {'id': new, 'rev': self.rev(), 'mode': 'restore_previous', 'preview': True}
        self.assertEqual(self.post('/api/delete', body), {'delete': [new], 'becomes_active': [old]})
        self.assertEqual(self.post('/api/delete', dict(body, mode='with_history')),
                         {'delete': sorted([old, new]), 'becomes_active': []})
        self.assertEqual(len(self.facts()), 2)
        self.assertEqual(self.post('/api/delete', dict(body, preview=False)), {'deleted': [new], 'index_clean': True})
        self.assertEqual({i: f['status'] for i, f in self.facts().items()}, {old: 'active'})

    def test_delete_reports_dirty_index(self):
        fid = self.add()
        rev = self.rev()

        def fail(store):
            raise ValueError('Chỉ mục chưa được dọn sạch')

        with patch.object(ms.Store, 'reindex', fail):
            data = self.post('/api/delete', {'id': fid, 'rev': rev, 'mode': 'single', 'preview': False})
        self.assertEqual(data, {'deleted': [fid], 'index_clean': False})
        self.assertEqual(self.facts(), {})

    def test_two_projects_at_once(self):
        other = self.base/'Dự án khác'; other.mkdir()
        second, token = self.start(other)
        self.add('Chỉ có ở dự án một')
        self.assertEqual(len(self.facts()), 1)
        self.assertEqual(self.get('/api/facts', server=second, token=token)['facts'], [])
        self.assertNotEqual(self.server.server_address[1], second.server_address[1])
        self.get('/api/facts', 403, server=second, token=self.token)
        self.get('/api/facts', 403, headers={'Host': second.host})

    def test_close_stops_server(self):
        server, token = self.start(self.project)
        thread = self.thread
        self.assertEqual(self.post('/api/close', {}, server=server, token=token), {})
        thread.join(15)
        self.assertFalse(thread.is_alive())
        with self.assertRaises(OSError):
            self.request('GET', '/', server=server)

    def test_errors_do_not_log_content_or_keys(self):
        with patch.object(memory_ui, 'all_facts', side_effect=RuntimeError('nội dung nhạy cảm')), \
                patch.object(memory_ui, 'warn') as logged:
            self.get('/api/facts', 500)
        logged.assert_called_once_with('Lỗi máy chủ giao diện: RuntimeError')

    def test_command_prints_address_and_stops_when_idle(self):
        process = subprocess.Popen([sys.executable, '-B', str(CLI), str(self.project), 'ui', '--no-open',
                                    '--idle-minutes', '0.03'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(process.kill)
        out, err = process.communicate(timeout=30)
        self.assertEqual(process.returncode, 0, err.decode())
        self.assertRegex(out.decode(), r'http://127\.0\.0\.1:\d+/#k=[\w-]+')
        self.assertIn('Đã đóng giao diện.', out.decode())
        self.assertEqual(err, b'')

    @unittest.skipIf(os.name == 'nt', 'SIGINT cho tiến trình con chỉ kiểm trên POSIX')
    def test_command_ctrl_c_and_real_session(self):
        process = subprocess.Popen([sys.executable, '-B', str(CLI), str(self.project), 'ui', '--no-open'],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(process.kill)
        line = process.stdout.readline().decode()
        port, key = re.search(r':(\d+)/#k=([\w-]+)', line).groups()
        server = type('Address', (), {'host': '127.0.0.1:'+port, 'server_address': ('127.0.0.1', int(port))})
        token = self.post('/api/session', {'key': key}, server=server, token=None)['token']
        self.get('/api/overview', server=server, token=token)
        process.send_signal(2)
        _, err = process.communicate(timeout=30)
        self.assertEqual((process.returncode, err), (0, b''))

    def test_command_rejects_bad_arguments(self):
        for args in (['ui', '--no-open', '--idle-minutes', '0'],):
            done = self.cli(*args)
            self.assertNotEqual(done.returncode, 0)
        done = subprocess.run([sys.executable, '-B', str(CLI), str(self.base/'không có'), 'ui', '--no-open'],
                              capture_output=True, timeout=20)
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse((self.base/'không có').exists())

    def raw_post(self, path, body, length, half_close=True):
        """Gửi Content-Length tùy ý để giả thân bị cắt hoặc treo."""
        head = (f'POST {path} HTTP/1.1\r\nHost: {self.server.host}\r\nOrigin: http://{self.server.host}\r\n'
                f'X-Memory-Token: {self.token}\r\nContent-Type: application/json\r\nContent-Length: {length}\r\n\r\n')
        with socket.create_connection(self.server.server_address, timeout=20) as client:
            client.sendall(head.encode()+body)
            if half_close:
                client.shutdown(socket.SHUT_WR)
            answer = b''
            while chunk := client.recv(4096):
                answer += chunk
        return int(answer.split()[1])

    def test_truncated_body_is_not_executed(self):
        fid = self.add()
        body = json.dumps({'id': fid, 'rev': self.rev(), 'mode': 'single', 'preview': False}).encode()
        self.assertEqual(self.raw_post('/api/delete', body, len(body)+50), 400)
        self.assertEqual(list(self.facts()), [fid])

    def test_stalled_body_is_a_client_error(self):
        with patch.object(memory_ui.Handler, 'timeout', .5):
            for length in (100, memory_ui.MAX_BODY*4):
                self.assertEqual(self.raw_post('/api/expire', b'{"a":1', length, half_close=False), 400)

    def test_close_happens_even_if_the_page_is_gone(self):
        with patch.object(memory_ui.Handler, 'reply', side_effect=BrokenPipeError):
            with self.assertRaises(OSError):
                self.request('POST', '/api/close', {})
        self.thread.join(3)
        self.assertFalse(self.thread.is_alive())

    def test_idle_connections_do_not_delay_close(self):
        idle = socket.create_connection(self.server.server_address); self.addCleanup(idle.close)
        half = socket.create_connection(self.server.server_address); self.addCleanup(half.close)
        half.sendall(b'GET / HTTP/1.1\r\n')
        time.sleep(.5)
        started = time.monotonic()
        self.post('/api/close', {})
        self.thread.join(20)
        self.assertLess(time.monotonic()-started, 2)

    def slow_write(self, seconds):
        fid = self.add()
        original = ms.Store.expire
        running = threading.Event()

        def slow(store, *args, **kwargs):
            running.set()
            time.sleep(seconds)
            return original(store, *args, **kwargs)

        fake = patch.object(ms.Store, 'expire', slow); fake.start(); self.addCleanup(fake.stop)
        body = {'id': fid, 'rev': self.rev(), 'date': '2999-01-01', 'reason': 'x'}
        return body, running

    def test_close_waits_for_a_running_write(self):
        body, running = self.slow_write(2.5)
        result = []
        writer = threading.Thread(target=lambda: result.append(self.request('POST', '/api/expire', body)))
        writer.start()
        self.assertTrue(running.wait(10))
        self.post('/api/close', {})
        self.thread.join(20)
        # Máy chủ dừng rồi thì sự kiện hết hiệu lực đã phải nằm trên đĩa.
        self.assertEqual(len(list((self.project/'.ba-os/memory/facts').glob('*.md'))), 2)
        writer.join(20)
        self.assertEqual(result[0][0], 200)

    def test_idle_timeout_does_not_close_during_a_write(self):
        self.server, self.token = self.start(self.project, idle=1)
        body, running = self.slow_write(3)
        result = []
        writer = threading.Thread(target=lambda: result.append(self.request('POST', '/api/expire', body)))
        writer.start()
        self.assertTrue(running.wait(10))
        time.sleep(2)
        self.assertEqual(self.request('GET', '/', token=None)[0], 200)
        writer.join(20)
        self.assertEqual(result[0][0], 200)

    def test_exclusive_port_and_every_fetch_site_value(self):
        self.assertEqual(self.server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR), 0)
        connection = HTTPConnection(*self.server.server_address, timeout=20)
        self.addCleanup(connection.close)
        connection.putrequest('GET', '/api/overview', skip_host=True)
        for name, value in (('Host', self.server.host), ('X-Memory-Token', self.token),
                            ('Sec-Fetch-Site', 'none'), ('Sec-Fetch-Site', 'cross-site')):
            connection.putheader(name, value)
        connection.endheaders()
        self.assertEqual(connection.getresponse().status, 403)

    def test_replace_without_changes_is_refused(self):
        fid = self.add('Giữ chỗ 15 phút', entities=['Booking'])
        same = {'id': fid, 'rev': self.rev(), 'text': 'Giữ chỗ 15 phút', 'source': 'ADR-001',
                'entities': ['Booking'], 'relations': [], 'tags': [], 'reason': 'chỉ đổi lý do'}
        self.assertEqual(self.post('/api/replace', same, 400), {'error': 'Chưa có thay đổi nào để lưu.'})
        self.assertEqual(list(self.facts()), [fid])

    def test_replace_of_a_replaced_fact_is_refused(self):
        old = self.add('Bảo hành 6 tháng', valid_from='2026-01-01')
        scheduled = self.add('Bảo hành 24 tháng', valid_from='2999-01-01', supersedes=[old])
        for _ in range(2):
            error = self.post('/api/replace', {'id': old, 'rev': self.rev(), 'text': 'mới'}, 409)['error']
            self.assertIn('bản mới nhất', error)
            self.assertEqual(set(self.facts()), {old, scheduled})
            self.s.refresh(); self.s.delete(scheduled, restore_previous=True)
            scheduled = self.add('Bảo hành 12 tháng', valid_from='2026-02-01', supersedes=[old])

    def test_future_fact_replaced_from_its_start_is_superseded(self):
        old = self.add('Giá mới', valid_from='2999-01-01')
        new = self.post('/api/replace', {'id': old, 'rev': self.rev(), 'text': 'Giá mới hơn'})['id']
        facts = self.facts()
        self.assertEqual((facts[old]['status'], facts[new]['status']), ('superseded', 'future'))

    def run_command(self, opener):
        servers = []

        class Recorded(memory_ui.Server):
            def __init__(server, root):
                super().__init__(root)
                servers.append(server)

        with patch.object(memory_ui, 'Server', Recorded), patch.object(memory_ui.webbrowser, 'open', opener), \
                patch('builtins.print'):
            self.assertEqual(memory_ui.run(self.project, True, .03), 0)
        self.assertEqual(servers[0].socket.fileno(), -1)

    def test_browser_that_blocks_can_already_reach_the_server(self):
        seen = []

        def console_browser(url):
            port = int(url.split(':')[2].split('/')[0])
            connection = HTTPConnection('127.0.0.1', port, timeout=3)
            try:
                connection.request('GET', '/')
                seen.append(connection.getresponse().status)
            except OSError as exc:
                seen.append(type(exc).__name__)
            finally:
                connection.close()
            return True

        self.run_command(console_browser)
        self.assertEqual(seen, [200])

    def test_browser_error_still_closes_the_server(self):
        def broken(url):
            raise webbrowser.Error('không có trình duyệt')

        self.run_command(broken)


class MemoryUiPackagingTests(unittest.TestCase):
    PACK = ROOT/'packs/tools/local-memory'

    def test_installer_copies_ui_folder(self):
        files = {}
        copy_sources(self.PACK, 'packs/local-memory', files)
        for name in ('memory_ui.py', 'ui/vendor/force-graph.min.js', 'ui/vendor/3d-force-graph.min.js', 'ui/vendor/NOTICES.txt'):
            self.assertEqual(files['packs/local-memory/'+name], (self.PACK/name).read_bytes(), name)

    def test_vendor_files_are_third_party_with_combined_license(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in allowlist_tool.THIRD_PARTY:
                (root/name).parent.mkdir(parents=True, exist_ok=True)
                (root/name).write_bytes(b'x')
            allowlist_tool.generate(root)
            manifest = root/'allowlist.toml'
            entries = tomllib.loads(manifest.read_text(encoding='utf-8'))['files']
            for name in ('force-graph.min.js', '3d-force-graph.min.js', 'NOTICES.txt'):
                record = entries['packs/tools/local-memory/ui/vendor/'+name]
                self.assertEqual((record['provenance'], record['license']),
                                 ('third-party', 'MIT AND ISC AND BSD-3-Clause AND Apache-2.0'))
            self.assertEqual(entries['packs/tools/local-memory/memory_model.bin']['license'], 'MIT')
            self.assertEqual(allowlist_tool.verify(root), 5)
            manifest.write_text(manifest.read_text(encoding='utf-8').replace(' AND Apache-2.0', ''), encoding='utf-8')
            with self.assertRaises(ValueError):
                allowlist_tool.verify(root)


class MemoryUiGraphLogicTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Máy không có Node.js')
    def test_graph_3d_logic(self):
        run = subprocess.run(['node', str(ROOT / 'tests' / 'ui_3d.test.cjs')],
                             capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()

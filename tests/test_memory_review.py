# SPDX-License-Identifier: MIT
"""Hồi quy cho các lỗi review T-010, không dùng dữ liệu chấm cuối."""
from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from tests import test_memory_v2 as base

ms, lm, CLI = base.ms, base.lm, base.CLI


class MemoryReviewTests(unittest.TestCase):
    setUp = base.MemoryV2Tests.setUp
    add = base.MemoryV2Tests.add
    cli = base.MemoryV2Tests.cli

    def test_secret_false_positives(self):
        for text in ('task-decomposition-plan', 'risk-mitigation-plan', 'desk-check-2026-12',
                     'API dùng Bearer token để xác thực', 'Trường password: bắt buộc, tối thiểu 8 ký tự'):
            with self.subTest(text=text):
                self.add(text)

    def test_secret_real_credentials(self):
        for text in ('sk-'+'Z'*30, 'ghp_'+'A'*30, 'AKIA'+'A'*16, 'eyJabc.def.ghi',
                     'Bearer '+'a'*30, 'password=S3cret!9x', 'redis://:secret@host'):
            with self.subTest(prefix=text[:8]), self.assertRaises(ValueError):
                self.add(text)

    def test_expire_reason_duplicate_and_no_source_warning(self):
        target = self.add('Quy trình cũ')
        self.add('Đã thay bằng quy trình mới')
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.s.expire(target, '2026-01-01', 'Đã thay bằng quy trình mới')
        self.assertFalse(self.s.active(self.s.facts[target]))
        self.assertNotIn('Thiếu nguồn', stderr.getvalue())

    def test_expire_rechecks_target_under_lock(self):
        fid = self.add()
        self.s.local.path('memory/facts/'+fid+'.md').unlink()
        with self.assertRaises(ValueError):
            self.s.expire(fid, '2026-01-01', 'Đã hết hạn')
        self.assertFalse(self.s.dangling)

    def test_history_preserves_return_to_old_text(self):
        a = self.add('Bảo hành 6 tháng', valid_from='2026-01-01')
        b = self.add('Bảo hành 12 tháng', valid_from='2026-02-01', supersedes=[a])
        c = self.add('Bảo hành 6 tháng', valid_from='2026-03-01', supersedes=[b])
        self.assertEqual({self.s.records[i]['id'] for i in self.s.select(history=True)}, {a, b, c})

    def test_corrupt_index_rebuilt_on_disk(self):
        fid = self.add(); self.s.close()
        self.s.index_path.write_bytes(b'not a database')
        self.s = ms.Store(lm.LocalMemory(self.project))
        self.assertFalse(self.s.fallback)
        self.assertIn(fid, self.s.facts)
        with sqlite3.connect(self.s.index_path) as c:
            self.assertEqual(c.execute('pragma quick_check').fetchone()[0], 'ok')

    def test_quick_check_result_triggers_rebuild(self):
        self.add(); self.s.close()
        original = ms.sqlite3.connect
        class BadCheck:
            def __init__(self, c): self.c = c
            def execute(self, q, *args):
                if q == 'pragma quick_check':
                    class Result:
                        def fetchone(self): return ('B-tree broken',)
                    return Result()
                return self.c.execute(q, *args)
            def __getattr__(self, name): return getattr(self.c, name)
        calls = 0
        def connect(*args, **kwargs):
            nonlocal calls
            calls += 1
            c = original(*args, **kwargs)
            return BadCheck(c) if calls == 1 else c
        with patch.object(ms.sqlite3, 'connect', side_effect=connect):
            self.s = ms.Store(lm.LocalMemory(self.project))
        self.assertGreater(calls, 1)
        self.assertFalse(self.s.fallback)

    def test_read_unchanged_does_not_write(self):
        self.add(); self.s.close()
        original = ms.sqlite3.connect; statements = []
        def connect(*a, **kw):
            c = original(*a, **kw); c.set_trace_callback(statements.append); return c
        with patch.object(ms.sqlite3, 'connect', side_effect=connect):
            self.s = ms.Store(lm.LocalMemory(self.project))
            self.s.search(['API']); self.s.stats()
        self.assertFalse([q for q in statements if q.lower().startswith(('begin immediate', 'insert', 'delete', 'create', 'drop', 'update'))], statements)

    def test_secure_delete_manual_removal(self):
        fid = self.add('SCRUBMARKER Nội dung cần xóa')
        self.assertEqual(self.s.c.execute('pragma secure_delete').fetchone()[0], 1)
        self.s.local.path('memory/facts/'+fid+'.md').unlink(); self.s.refresh()
        self.assertNotIn(b'SCRUBMARKER', self.s.index_path.read_bytes())

    @unittest.skipUnless(os.name == 'posix', 'Quyền POSIX')
    def test_private_modes(self):
        fid = self.add()
        for p in (self.home, self.s.index_dir, self.home/'locks'):
            self.assertEqual(p.stat().st_mode & 0o777, 0o700, str(p))
        for p in (self.s.index_path, self.home/'locks'/(self.s.key+'.sqlite'), self.s.local.path('memory/facts/'+fid+'.md')):
            self.assertEqual(p.stat().st_mode & 0o777, 0o600, str(p))

    def test_index_symlinks_never_touch_target(self):
        self.s.close()
        self.s.index_path.unlink()
        outside = self.base/'outside'; outside.write_bytes(b'keep')
        stamp = outside.stat().st_mtime_ns
        self.s.index_path.symlink_to(outside)
        with redirect_stderr(io.StringIO()): self.s = ms.Store(lm.LocalMemory(self.project))
        self.assertEqual(outside.read_bytes(), b'keep')
        self.assertEqual(outside.stat().st_mtime_ns, stamp)
        self.assertTrue(self.s.index_path.is_symlink())

    def test_lock_symlinks_rejected(self):
        outside = self.base/'outside'; outside.mkdir()
        (self.home/'locks').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError): self.add()
        self.assertEqual(list(outside.iterdir()), [])

    def test_save_never_exposes_empty_target(self):
        original = ms.replace
        def check(source, target):
            self.assertFalse(target.exists())
            self.assertTrue(source.read_bytes().startswith(b'---\n'))
            return original(source, target)
        with patch.object(ms, 'replace', side_effect=check): self.add()

    def test_batch_lexical_and_failure_refresh(self):
        original = self.s.save; count = 0
        def save(v):
            nonlocal count
            count += 1
            if count == 2:
                self.assertTrue(self.s.lexical('zebramarker'))
                raise OSError('disk full')
            return original(v)
        with patch.object(self.s, 'save', side_effect=save), self.assertRaises(OSError):
            self.s.add([{'text': 'zebramarker alpha'}, {'text': 'zebramarker beta'}])
        self.assertEqual(self.s.stats()['facts'], 1)
        self.assertTrue(self.s.lexical('zebramarker'))

    def test_write_aliases_guard(self):
        self.s.local.write('facts.md', 'Giữ dòng cũ')
        for path in ('./memory/facts/test.md', 'MEMORY/facts/test.md', './facts.md'):
            with self.subTest(path=path):
                self.assertNotEqual(self.cli('write', '--path', path, '--text', 'Thay hết').returncode, 0)
        self.s.local.write('FACTS.MD', 'Giữ dòng cũ')
        self.assertNotEqual(self.cli('write', '--path', 'FACTS.MD', '--text', 'Thay hết').returncode, 0)

    def test_cli_root_equals_and_literal_option_text(self):
        r = subprocess.run([sys.executable, '-B', str(CLI), '--project-root='+str(self.project), 'stats', '--json'], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.cli('add', '--text', '--project-root', '--source', 'test')
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_stdin_utf8_under_cp1252(self):
        text = 'Bắt buộc kiểm đếm tiếng Việt'
        for args in (('add', '--stdin', '--source', 'test'), ('write', '--path', 'STATUS.md', '--stdin')):
            r = subprocess.run([sys.executable, '-B', str(CLI), str(self.project), *args], input=text.encode(), capture_output=True, env=dict(os.environ, PYTHONIOENCODING='cp1252'))
            self.assertEqual(r.returncode, 0, r.stderr)
        self.s.refresh()
        self.assertIn(text, [r['text'] for r in self.s.facts.values()])
        self.assertEqual(self.s.local.read('STATUS.md'), text)

    def test_clean_c1_bidi(self):
        self.assertEqual(ms.clean('a\x9b\u202e\u2066b'), 'ab')

    def test_context_json_and_export_facts_only(self):
        self.add(); self.s.local.write('STATUS.md', '# API\nAPI trả lỗi 409 khi trùng lịch')
        r = self.cli('context', 'API', '--json'); self.assertEqual(r.returncode, 0, r.stderr)
        obj = json.loads(r.stdout); self.assertIsInstance(obj, dict)
        self.assertIn('notice', obj); self.assertIsInstance(obj['items'], list)
        r = self.cli('export'); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(all(json.loads(line)['kind'] != 'doc' for line in r.stdout.splitlines()))

    def test_weak_label_both_conditions(self):
        self.add('API trả lỗi 409 khi trùng lịch')
        with patch.object(ms, 'cosine', return_value=.3):
            hit = self.s.search(['API zebra unknown omega'])[0]
            self.assertTrue(hit['weak'])
            self.assertIn('Khớp yếu, có thể không có đáp án', self.s.context(['API zebra unknown omega']))
            self.assertFalse(self.s.search(['API trùng lịch'])[0]['weak'])
        with patch.object(ms, 'cosine', return_value=.6):
            self.assertFalse(self.s.search(['API zebra unknown omega'])[0]['weak'])

    def test_context_previous_then_newest_five_linked(self):
        old = self.add('Quy tắc cũ', valid_from='2026-01-01')
        new = self.add('Quy tắc mới', valid_from='2026-02-01', supersedes=[old], entities=['Booking'])
        linked = [self.add(f'Thông tin nối {i}', entities=['Booking']) for i in range(8)]
        with patch.object(self.s, 'search', side_effect=lambda *a, **kw: [] if kw.get('kind') == 'doc' else [self.s.view(self.s.facts[new])]):
            rows = [json.loads(line) for line in self.s.context(['Quy tắc'], 10000).splitlines()[1:]]
        expected = sorted((self.s.facts[i] for i in linked), key=lambda r: (r['created'], r['id']), reverse=True)[:5]
        self.assertEqual([r['id'] for r in rows], [new, old]+[r['id'] for r in expected])

    def test_stats_no_rescan_resets_and_custom_model_size(self):
        facts = self.s.local.path('memory/facts'); facts.mkdir(parents=True)
        bad = facts/'bad.txt'; bad.write_text('bad'); self.s.refresh()
        with patch.object(self.s, 'sources', side_effect=AssertionError('rescan')): self.s.stats()
        bad.unlink(); self.s.refresh(); self.assertEqual(self.s.bad, [])
        self.assertEqual(self.s.stats()['fact_bytes'], 0)
        self.s.close()
        model = self.base/'custom.bin'; model.write_bytes(CLI.with_name('memory_model.bin').read_bytes())
        self.s = ms.Store(lm.LocalMemory(self.project), model_path=model)
        with patch.object(ms.Path, 'stat', side_effect=AssertionError('model stat after load')):
            self.assertEqual(self.s.model.size, model.read_bytes().__len__())

    def test_punctuation_unaccented_and_fallback_partial(self):
        m = self.s.model
        self.assertEqual(m.tokens('bao cao?!!')[:2], m.tokens('bao cao')[:2])
        self.add('API trả lỗi 409 khi trùng lịch')
        with patch.object(self.s, 'model', None):
            self.assertEqual(self.s.search(['API zebra unknown omega extra']), [])
        with patch.object(self.s, 'lexical', return_value={0: 0.0}):
            self.s.search(['API'])
        r = self.cli('add', '--text', 'Quan hệ mới', '--relation', 'A | uses | B', '--source', 'test')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.s.refresh(); self.assertTrue(self.s.graph('A'))

    def test_cleanup_continues_and_orphan_auxiliaries(self):
        old = time.time()-91*86400
        paths = [self.s.index_dir/(c*16+'.sqlite') for c in ('a', 'b')]
        for p in paths: p.write_bytes(b'old'); os.utime(p, (old, old))
        auxiliary = self.s.index_dir/('c'*16+'.sqlite-journal'); auxiliary.write_bytes(b'orphan')
        locks = self.home/'locks'; locks.mkdir()
        lock = locks/('d'*16+'.sqlite'); lock.write_bytes(b''); os.utime(lock, (old, old))
        original = Path.unlink
        def unlink(p, *a, **kw):
            if p == paths[0]: raise PermissionError('busy')
            return original(p, *a, **kw)
        with patch.object(Path, 'unlink', unlink): self.s.cleanup()
        self.assertFalse(paths[1].exists()); self.assertFalse(auxiliary.exists()); self.assertFalse(lock.exists())

    def test_reindex_unlink_retry_and_clear_warning(self):
        self.add(); original = Path.unlink; count = 0
        def unlink(p, *a, **kw):
            nonlocal count
            if p == self.s.index_path:
                count += 1
                if count < 3: raise PermissionError('busy')
            return original(p, *a, **kw)
        with patch.object(Path, 'unlink', unlink): self.s.reindex()
        self.assertEqual(count, 3)

    def test_index_directory_and_lock_file_symlinks(self):
        import shutil
        self.s.close(); shutil.rmtree(self.s.index_dir)
        outside = self.base/'outside'; outside.mkdir()
        target = outside/(self.s.key+'.sqlite'); target.write_bytes(b'keep')
        stamp = target.stat().st_mtime_ns
        self.s.index_dir.symlink_to(outside, target_is_directory=True)
        with redirect_stderr(io.StringIO()): self.s = ms.Store(lm.LocalMemory(self.project))
        self.assertEqual(target.read_bytes(), b'keep')
        self.assertEqual(target.stat().st_mtime_ns, stamp)
        with self.assertRaises(ValueError): self.s.reindex()
        self.s.index_dir.unlink(); self.s.index_dir.mkdir()
        locks = self.home/'locks'; locks.mkdir()
        (locks/(self.s.key+'.sqlite')).symlink_to(target)
        with self.assertRaises(ValueError): self.add()
        self.assertEqual(target.read_bytes(), b'keep')

    def test_stale_temp_ignored_and_cleaned_under_writer(self):
        directory = self.s.local.path('memory/facts'); directory.mkdir(parents=True)
        temp = directory/'.20260101-deadbeef.tmp'; temp.write_bytes(b'partial')
        stderr = io.StringIO()
        with redirect_stderr(stderr): self.s.refresh()
        self.assertFalse(self.s.bad); self.assertEqual(stderr.getvalue(), '')
        self.add(); self.assertFalse(temp.exists())

    def test_delete_permanently_locked_index_warns(self):
        fid = self.add(); original = Path.unlink
        def unlink(p, *a, **kw):
            if p == self.s.index_path: raise PermissionError('busy')
            return original(p, *a, **kw)
        stderr = io.StringIO()
        with patch.object(Path, 'unlink', unlink), redirect_stderr(stderr):
            with self.assertRaisesRegex(ValueError, 'reindex'): self.s.delete(fid)
        self.assertIn('Chỉ mục chưa được dọn sạch', stderr.getvalue())
        self.assertNotIn(fid, self.s.facts)
        self.assertNotIn(b'API tr', self.s.index_path.read_bytes())

    def test_secure_delete_overrides_sqlite_build_default(self):
        self.s.close(); original = ms.sqlite3.connect
        def connect(*a, **kw):
            c = original(*a, **kw); c.execute('pragma secure_delete=OFF'); return c
        with patch.object(ms.sqlite3, 'connect', side_effect=connect):
            self.s = ms.Store(lm.LocalMemory(self.project))
        self.assertEqual(self.s.c.execute('pragma secure_delete').fetchone()[0], 1)



class BackupReviewTests(unittest.TestCase):
    def test_prune_continues_after_locked_backup(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp); layout = base.RUNTIME_LAYOUTS['codex']; directory = home/layout['backups_dir']; directory.mkdir(parents=True)
            for i in range(8):
                p = directory/f'2026010{i+1}T000000000000Z'; p.mkdir(); (p/'snapshot.json').write_text('{}')
            original = base.prune_backups.__globals__['shutil'].rmtree
            def remove(p, *a, **kw):
                if p.name == '20260103T000000000000Z': raise PermissionError('busy')
                return original(p, *a, **kw)
            with patch('core.engine.shutil.rmtree', side_effect=remove): base.prune_backups(home, 'codex')
            self.assertFalse((directory/'20260102T000000000000Z').exists())
            self.assertFalse((directory/'20260101T000000000000Z').exists())

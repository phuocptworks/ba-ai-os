# SPDX-License-Identifier: MIT
"""Hồi quy cho các lỗi review T-010, không dùng dữ liệu chấm cuối."""
from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path, PureWindowsPath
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


class StoreUiBugTests(unittest.TestCase):
    """Lỗi kho phát hiện khi review giao diện."""
    setUp = base.MemoryV2Tests.setUp
    add = base.MemoryV2Tests.add
    cli = base.MemoryV2Tests.cli

    def test_replacement_changing_only_metadata_is_saved(self):
        old = self.add('Giữ chỗ trong 15 phút')
        for change in ({'source': 'ADR-002'}, {'entities': ['Booking']},
                       {'relations': [['Booking', 'uses', 'Slot']]}, {'tags': ['quy-tac']}):
            with self.subTest(change=change):
                value = dict({'text': 'Giữ chỗ trong 15 phút', 'source': 'ADR-001', 'supersedes': [old]}, **change)
                first = self.s.add([value])[0]
                self.assertFalse(first['duplicate'])
                self.assertNotEqual(first['id'], old)
                for k, v in change.items():
                    self.assertEqual(self.s.facts[first['id']][k], v)
                # Chạy lại cùng bản thay thế không tạo thêm fact.
                self.assertEqual(self.s.add([value])[0], {'id': first['id'], 'duplicate': True})
                old = first['id']
        # Lệnh thêm thường vẫn khử trùng theo nội dung.
        again = self.s.add([{'text': 'Giữ chỗ trong 15 phút', 'source': 'khác'}])[0]
        self.assertEqual(again, {'id': old, 'duplicate': True})

    def test_with_history_refuses_when_another_branch_replaces(self):
        root = self.add('Bảo hành 6 tháng')
        left = self.add('Bảo hành 12 tháng', supersedes=[root])
        right = self.add('Bảo hành 18 tháng', supersedes=[root])
        with self.assertRaises(ValueError) as caught:
            self.s.delete(left, with_history=True)
        self.assertIn(right, str(caught.exception))
        self.s.refresh()
        self.assertEqual(set(self.s.facts), {root, left, right})
        self.assertEqual(self.s.delete(left, restore_previous=True), [left])

    def test_windows_separators_do_not_hide_decisions(self):
        decision = self.project/'.ba-os/decisions/ADR-001.md'
        decision.parent.mkdir(parents=True, exist_ok=True)
        decision.write_text('# ADR\nDùng hàng đợi\n', encoding='utf-8')
        original = Path.relative_to

        def windows(path, *args, **kwargs):
            return PureWindowsPath(original(path, *args, **kwargs).as_posix())

        with patch.object(Path, 'relative_to', windows):
            self.s.refresh()
        self.assertEqual([r['source'] for r in self.s.records if r['kind'] == 'doc'], ['decisions/ADR-001.md'])
        self.assertEqual(self.s.bad, [])

    def test_batch_of_1000_finishes_under_30_seconds(self):
        batch = self.base/'batch.json'
        batch.write_text(json.dumps([{'text': f'Quy định số {i}: phiếu yêu cầu nhóm {i % 37} được duyệt trong {i % 9 + 1} ngày',
                                      'source': 'test', 'entities': [f'Nhóm {i % 37}'],
                                      'relations': [[f'Nhóm {i % 37}', 'duyệt', f'Phiếu {i}']]} for i in range(1000)]),
                         encoding='utf-8')
        done = subprocess.run([sys.executable, '-B', str(CLI), '--json', str(self.project), 'add', '--batch', str(batch)],
                              capture_output=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual(sum(not r['duplicate'] for r in json.loads(done.stdout)), 1000)

    def test_batch_duplicates_and_similar_match_one_by_one(self):
        values = [{'text': t, 'source': 'test'} for t in
                  ('Đặt lịch cần mã OTP', 'Đặt lịch cần mã OTP qua SMS', 'Báo cáo tuần nộp thứ Hai',
                   'Đặt lịch cần mã OTP', 'Hủy lịch cần mã OTP', 'Báo cáo tuần nộp thứ Ba')]
        self.add('Đặt lịch qua ứng dụng cần đăng nhập')
        other = ms.Store(lm.LocalMemory(self.base/'đối chiếu'))
        self.addCleanup(other.close)
        other.add([{'text': 'Đặt lịch qua ứng dụng cần đăng nhập', 'source': 'ADR-001'}])

        def shape(results):
            return [(r['duplicate'], [(n['text'], n['score'], n['weak']) for n in r.get('similar', [])]) for r in results]

        together = self.s.add(values)
        single = [other.add([v])[0] for v in values]
        self.assertEqual(shape(together), shape(single))

    def test_replacement_with_default_fields_is_not_a_duplicate(self):
        old = self.add('Quy định A')
        full = {'text': 'Quy định B', 'source': 'ADR-001', 'entities': ['Booking'], 'valid_to': '2999-06-01', 'supersedes': [old]}
        first = self.s.add([full])[0]['id']
        bare = self.s.add([{'text': 'Quy định B', 'supersedes': [old]}])[0]
        self.assertFalse(bare['duplicate'])
        self.assertEqual((self.s.facts[bare['id']]['source'], self.s.facts[bare['id']]['entities']), ('chưa rõ', []))
        with_reason = dict(full, source='ADR-002', reason='Đổi nguồn')
        second = self.s.add([with_reason])[0]['id']
        without = self.s.add([{k: v for k, v in with_reason.items() if k != 'reason'}])[0]
        self.assertFalse(without['duplicate'])
        self.assertNotIn(without['id'], (first, second))

    def test_replacement_rerun_on_a_later_day_is_still_a_duplicate(self):
        old = self.add('Quy định A', valid_from='2026-01-01')
        value = {'text': 'Quy định B', 'source': 'ADR-001', 'supersedes': [old]}
        first = self.s.add([dict(value, valid_from='2026-02-01')])[0]['id']
        self.assertEqual(self.s.add([value])[0], {'id': first, 'duplicate': True})

    def test_add_accepts_a_generator(self):
        result = self.s.add({'text': f'Fact {i}', 'source': 'test'} for i in range(3))
        self.assertEqual([r['duplicate'] for r in result], [False]*3)

    def test_delete_retries_a_briefly_locked_file(self):
        fid = self.add()
        original = Path.unlink
        failures = [PermissionError()]

        def flaky(path, *args, **kwargs):
            if path.name == fid+'.md' and failures:
                raise failures.pop()
            return original(path, *args, **kwargs)

        with patch.object(Path, 'unlink', flaky):
            self.assertEqual(self.s.delete(fid), [fid])

    def test_partial_delete_names_ids_and_cleans_index(self):
        first = self.add('Bảo hành 6 tháng')
        second = self.add('Bảo hành 12 tháng', supersedes=[first])
        kept, gone = sorted([first, second], reverse=True)
        original = Path.unlink

        def locked(path, *args, **kwargs):
            if path.name == kept+'.md':
                raise PermissionError()
            return original(path, *args, **kwargs)

        with patch.object(Path, 'unlink', locked), self.assertRaises(ValueError) as caught:
            self.s.delete(second, with_history=True)
        message = str(caught.exception)
        self.assertIn('Đã xóa: '+gone, message)
        self.assertIn('Chưa xóa: '+kept, message)
        self.assertEqual(set(self.s.facts), {kept})
        indexed = [p for p, in self.s.c.execute('select path from entries')]
        self.assertEqual(indexed, ['memory/facts/'+kept+'.md'])

    @unittest.skipIf(os.name == 'nt', 'Tạo symlink trên Windows cần quyền riêng')
    def test_symlinked_system_folder_above_memory_home_is_allowed(self):
        real = self.base/'private'; real.mkdir()
        (self.base/'var').symlink_to(real, target_is_directory=True)
        home = self.base/'var'/'cache'
        with patch.dict(os.environ, BA_MEMORY_HOME=str(home)):
            store = ms.Store(lm.LocalMemory(self.base/'du-an'))
            self.addCleanup(store.close)
            self.assertFalse(store.fallback)
            store.add([{'text': 'Ghi được', 'source': 'test'}])
        # Symlink ngay tại BA_MEMORY_HOME hoặc bên dưới vẫn bị từ chối.
        (self.base/'link-home').symlink_to(real, target_is_directory=True)
        inside = self.base/'own'; inside.mkdir()
        (inside/'locks').symlink_to(real, target_is_directory=True)
        for bad in (self.base/'link-home', inside):
            with self.subTest(home=bad.name), patch.dict(os.environ, BA_MEMORY_HOME=str(bad)):
                store = ms.Store(lm.LocalMemory(self.base/'du-an-2'))
                self.addCleanup(store.close)
                with self.assertRaises(ValueError):
                    store.add([{'text': 'Không ghi', 'source': 'test'}])

    def test_single_item_writes_build_no_temporary_index(self):
        fid = self.add()
        opened = []
        connect = sqlite3.connect

        def counting(database, *args, **kwargs):
            opened.append(str(database))
            return connect(database, *args, **kwargs)

        with patch.object(ms.sqlite3, 'connect', counting):
            self.s.expire(fid, '2999-01-01', 'Hết hạn')
            self.add('Một fact')
            self.assertNotIn(':memory:', opened)
            self.s.add([{'text': 'Hai', 'source': 't'}, {'text': 'Ba', 'source': 't'}])
            self.assertIn(':memory:', opened)

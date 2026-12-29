# SPDX-License-Identifier: MIT
"""Hồi quy thời gian, tập ứng viên và vòng đời cache bằng dữ liệu tổng hợp."""
from datetime import date
from contextlib import redirect_stderr
import io
import os
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from tests import test_memory_v2 as base

ms, lm = base.ms, base.lm


class MemoryRegressionTests(unittest.TestCase):
    setUp = base.MemoryV2Tests.setUp
    add = base.MemoryV2Tests.add

    def test_open_index_survives_cleanup_before_project_exists(self):
        self.assertFalse(self.project.exists())
        other = ms.Store(lm.LocalMemory(self.base/'Dự án thứ hai'))
        self.addCleanup(other.close)
        self.assertTrue(self.s.index_path.exists())
        fid = self.add()
        self.assertFalse(self.s.fallback)
        self.assertTrue(self.s.fts)
        self.assertEqual(self.s.search(['trùng lịch'])[0]['id'], fid)

    def test_open_index_survives_cleanup_in_another_process(self):
        script = ('import sys; sys.path.insert(0, sys.argv[1]); '
                  'from local_memory import LocalMemory; from memory_store import Store; '
                  's=Store(LocalMemory(sys.argv[2])); s.close()')
        done = subprocess.run([sys.executable, '-P', '-B', '-c', script,
                               str(base.CLI.parent), str(self.base/'Dự án con')],
                              capture_output=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertTrue(self.s.index_path.exists())

    def test_open_old_index_survives_age_and_size_cleanup(self):
        self.project.mkdir()
        old = time.time()-91*86400
        os.utime(self.s.index_path, (old, old))
        other = ms.Store(lm.LocalMemory(self.base/'Dự án khác'))
        self.addCleanup(other.close)
        self.assertTrue(self.s.index_path.exists())
        # Phóng đại kích thước bằng stat giả, không tạo fixture 50 MB.
        original = ms.Path.stat
        def stat(path, *args, **kwargs):
            value = original(path, *args, **kwargs)
            if path == self.s.index_path:
                fields = list(value); fields[6] = 50_000_001
                return os.stat_result(fields)
            return value
        with patch.object(ms.Path, 'stat', stat):
            other.cleanup()
        self.assertTrue(self.s.index_path.exists())

    def test_closed_orphan_is_removed_but_peer_keeps_lease(self):
        peer = ms.Store(lm.LocalMemory(self.project))
        self.addCleanup(peer.close)
        other = ms.Store(lm.LocalMemory(self.base/'Dự án khác'))
        self.addCleanup(other.close)
        peer.close()
        other.cleanup()
        self.assertTrue(self.s.index_path.exists())
        self.s.close()
        other.cleanup()
        self.assertFalse(self.s.index_path.exists())

    def test_unavailable_lease_uses_memory_index(self):
        with patch.object(ms.Store, 'index_lease', side_effect=ms.sqlite3.OperationalError('locked')):
            with redirect_stderr(io.StringIO()):
                other = ms.Store(lm.LocalMemory(self.base/'Dự án thiếu lease'))
        self.addCleanup(other.close)
        self.assertTrue(other.fallback)
        fid = other.add([{'text': 'Dữ liệu tổng hợp vẫn đọc được', 'source': 'QA'}])[0]['id']
        self.assertEqual(other.search(['Dữ liệu tổng hợp'])[0]['id'], fid)

    @unittest.skipIf(os.name == 'nt', 'Tạo symlink trên Windows cần quyền riêng')
    def test_lease_symlink_never_touches_target(self):
        target = self.base/'giữ nguyên'; target.write_bytes(b'unchanged')
        original = target.stat().st_mode
        lease = self.home/'leases'/(self.s.key+'.sqlite')
        self.s.close(); lease.unlink(); lease.symlink_to(target)
        with redirect_stderr(io.StringIO()):
            self.s = ms.Store(lm.LocalMemory(self.project))
        self.assertTrue(self.s.fallback)
        self.assertEqual(target.read_bytes(), b'unchanged')
        self.assertEqual(target.stat().st_mode, original)

    def test_graph_validates_dates_and_preserves_boundary(self):
        fid = self.add(valid_from='2026-01-01', valid_to='2026-02-01',
                       relations=[['Cổng xác thực', 'dùng', 'OTP']])
        self.assertEqual([r['id'] for r in self.s.graph('Cổng xác thực', '2026-01-31')], [fid])
        self.assertEqual(self.s.graph('Cổng xác thực', '2026-02-01'), [])
        for value in ('2026-1-1', '2026-02-30', 'invalid', '', 123):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.s.graph('Cổng xác thực', as_of=value)

    def test_readd_identical_fact_after_same_day_expiry(self):
        value = {'text': 'Quy trình tổng hợp', 'source': 'QA'}
        first = self.s.add([value])[0]['id']
        event = self.s.expire(first, date.today().isoformat(), 'Hết hiệu lực')[0]['id']
        self.assertEqual(self.s.expire(first, date.today().isoformat(), 'Hết hiệu lực')[0],
                         {'id': event, 'duplicate': True})
        second = self.s.add([value])[0]
        self.assertFalse(second['duplicate'])
        self.assertNotEqual(second['id'], first)
        self.assertTrue(self.s.active(self.s.facts[second['id']]))
        self.assertEqual(self.s.add([value])[0], {'id': second['id'], 'duplicate': True})

    def test_readd_expired_replacement_and_preserve_future_retry(self):
        root = self.add('Bản gốc')
        value = {'text': 'Bản thay thế', 'source': 'QA', 'supersedes': [root]}
        first = self.s.add([value])[0]['id']
        self.s.expire(first, date.today().isoformat(), 'Hết hiệu lực')
        second = self.s.add([value])[0]
        self.assertFalse(second['duplicate'])
        future = dict(value, text='Bản tương lai', valid_from='2999-01-01')
        saved = self.s.add([future])[0]['id']
        self.assertEqual(self.s.add([future])[0], {'id': saved, 'duplicate': True})

    def test_expired_branch_clears_current_conflict(self):
        root = self.add('Bản gốc', valid_from='2026-01-01')
        left = self.add('Nhánh trái', supersedes=[root])
        right = self.add('Nhánh phải', supersedes=[root])
        self.assertEqual(set(self.s.conflicts[root]), {left, right})
        self.s.expire(right, '2999-01-01', 'Hết hạn tương lai')
        self.assertTrue(self.s.conflicts)
        self.s.expire(right, date.today().isoformat(), 'Hết hạn hôm nay')
        self.assertEqual(self.s.stats()['conflicts'], {})
        self.assertIsNone(self.s.stats()['warning'])
        self.assertNotIn('XUNG ĐỘT', self.s.context(['Nhánh trái']))
        self.assertNotIn('warning', self.s.view(self.s.facts[left]))
        self.assertEqual(self.s.ends[root], date.today().isoformat())

    def test_future_branch_does_not_create_current_conflict(self):
        root = self.add('Bản gốc')
        self.add('Nhánh hiện tại', supersedes=[root])
        self.add('Nhánh tương lai', supersedes=[root], valid_from='2999-01-01')
        self.assertEqual(self.s.conflicts, {})

    def test_replacing_one_branch_keeps_conflict_warning(self):
        root = self.add('Bản gốc')
        left = self.add('Nhánh trái', supersedes=[root])
        right = self.add('Nhánh phải', supersedes=[root])
        newer = self.add('Nhánh trái đã sửa', supersedes=[left])
        self.assertEqual(self.s.conflicts, {root: sorted([right, newer])})
        self.assertEqual(self.s.stats()['warning'], 'XUNG ĐỘT')
        # Bản gộp cả hai nhánh giải quyết xung đột.
        merged = self.add('Bản gộp', supersedes=[newer, right])
        self.assertEqual(self.s.conflicts, {})
        # Tách nhánh mới dưới bản gộp chỉ báo tại bản gộp, không lặp lại ở bản gốc.
        one = self.add('Tách một', supersedes=[merged])
        two = self.add('Tách hai', supersedes=[merged])
        self.assertEqual(self.s.conflicts, {merged: sorted([one, two])})

    def test_expired_branch_with_active_successor_keeps_conflict(self):
        root = self.add('Bản gốc')
        left = self.add('Nhánh trái', supersedes=[root])
        right = self.add('Nhánh phải', supersedes=[root])
        newer = self.add('Bản sau của nhánh phải', supersedes=[right])
        self.s.expire(newer, '2999-01-01', 'Hết hạn tương lai')
        self.assertEqual(self.s.conflicts, {root: sorted([left, newer])})
        self.s.expire(newer, date.today().isoformat(), 'Hết hạn hôm nay')
        self.assertEqual(self.s.conflicts, {})

    def test_supersede_cycle_does_not_hang_conflicts(self):
        root = self.add('Bản gốc')
        left = self.add('Nhánh trái', supersedes=[root])
        right = self.add('Nhánh phải', supersedes=[root])
        self.s.facts[root]['supersedes'] = [left]
        self.s.derive()
        self.assertTrue(self.s.cycles)
        self.assertNotIn(left, self.s.conflicts.get(root, []))
        self.assertTrue(self.s.active(self.s.facts[right]))

    def test_conflict_through_future_link_or_cycle_is_reported(self):
        root = self.add('Bản gốc', valid_from='2026-01-01')
        a = self.add('Nhánh a', supersedes=[root], valid_from='2026-02-01')
        b = self.add('Nhánh b', supersedes=[root], valid_from='2026-02-01')
        k = self.add('Bản hẹn', supersedes=[a], valid_from='2999-01-01')
        m = self.add('Bản gộp sớm', supersedes=[k, b], valid_from='2026-03-01')
        self.assertEqual(self.s.conflicts, {root: sorted([a, m])})

    def test_conflict_inside_cycle_is_reported(self):
        root = self.add('Bản gốc')
        left = self.add('Nhánh trái', supersedes=[root])
        right = self.add('Nhánh phải', supersedes=[root])
        newer = self.add('Nhánh trái đã sửa', supersedes=[left])
        self.s.facts[root]['supersedes'] = [left]
        self.s.derive()
        self.assertIn(sorted([right, newer]), list(self.s.conflicts.values()))

    def test_historical_batch_retry_is_deduplicated(self):
        batch = [{'text': 'Quy định cũ', 'source': 'QA', 'valid_from': '2026-01-01', 'valid_to': '2026-02-01'}]
        first = self.s.add(batch)[0]['id']
        for _ in range(2):
            self.assertEqual(self.s.add(batch)[0], {'id': first, 'duplicate': True})
        self.assertEqual(len(self.s.facts), 1)

    def test_replaced_replacement_retry_does_not_revive_old_text(self):
        root = self.add('Bản A', valid_from='2026-01-01')
        value = {'text': 'Bản B', 'source': 'QA', 'supersedes': [root], 'valid_from': '2026-02-01'}
        second = self.s.add([value])[0]['id']
        third = self.add('Bản C', supersedes=[second], valid_from='2026-03-01')
        self.assertEqual(self.s.add([value])[0], {'id': second, 'duplicate': True})
        self.assertEqual([i for i, f in self.s.facts.items() if self.s.active(f)], [third])

    def test_undated_batch_retry_on_later_day_is_deduplicated(self):
        class Day(date):
            now = '2026-01-10'

            @classmethod
            def today(cls):
                return cls.fromisoformat(cls.now)

        with patch.object(ms, 'date', Day):
            batch = [{'text': 'Bản A', 'source': 'QA'}]
            first = self.s.add(batch)[0]['id']
            second = self.add('Bản B', supersedes=[first])
            Day.now = '2026-01-11'
            self.s.derive()
            self.assertEqual(self.s.add(batch)[0], {'id': first, 'duplicate': True})
            self.assertEqual([i for i, f in self.s.facts.items() if self.s.active(f)], [second])
            # Quay lại nội dung cũ có chủ ý thì thay bản hiện hành.
            self.assertFalse(self.s.add([dict(batch[0], supersedes=[second])])[0]['duplicate'])

    def test_undated_add_is_not_swallowed_by_future_fact(self):
        value = {'text': 'Áp dụng từ năm sau', 'source': 'QA'}
        future = self.s.add([dict(value, valid_from='2999-01-01')])[0]['id']
        current = self.s.add([value])[0]
        self.assertFalse(current['duplicate'])
        self.assertNotEqual(current['id'], future)
        self.assertEqual(self.s.add([value])[0], {'id': current['id'], 'duplicate': True})

    def test_readd_after_expiry_is_idempotent(self):
        value = {'text': 'Quy định đã hủy', 'source': 'QA', 'valid_from': '2026-01-01', 'valid_to': '2026-06-01'}
        first = self.s.add([value])[0]['id']
        self.s.expire(first, '2026-03-01', 'Hủy sớm')
        second = self.s.add([value])[0]
        self.assertFalse(second['duplicate'])
        self.assertEqual(self.s.add([value])[0], {'id': second['id'], 'duplicate': True})
        self.assertEqual(len(self.s.facts), 2)

    def test_normalization_uses_selected_candidates(self):
        active = self.add('alpha')
        expired = self.add('beta', valid_from='2026-01-01', valid_to='2026-01-02')
        future = self.add('gamma', valid_from='2999-01-01')
        doc = self.s.local.path('STATUS.md')
        doc.write_text('delta', encoding='utf-8'); self.s.refresh()
        scores = {i: 1 if r['id'] == active else 100 for i, r in enumerate(self.s.records)}
        with patch.object(self.s, 'model', None), patch.object(self.s, 'lexical', return_value=scores):
            expected = round(1/max(3, 1.5*ms.math.log(len(self.s.facts)+2)), 6)
            hits = self.s.search(['unmatched'], threshold=0)
            self.assertEqual([(r['id'], r['score']) for r in hits], [(active, expected)])
            history = self.s.search(['unmatched'], threshold=0, history=True)
            self.assertEqual({r['id'] for r in history}, {active, expired, future})
            self.assertEqual(next(r['score'] for r in history if r['id'] == active), .01)
            self.assertEqual(self.s.search(['unmatched'], kind='doc', threshold=0)[0]['score'], 1)

    def test_real_bm25_expired_fact_does_not_change_active_score(self):
        for i in range(8):
            self.add(f'Tài liệu nghiệp vụ bổ sung số {i} về lưu trữ hồ sơ nhân sự.')
        active = self.add('Quy trình đối soát ngân hàng chạy hằng đêm vào khung giờ cố định.')
        query = 'đối soát kiểm toán thuế nội bộ định kỳ'
        def score():
            return next(r['score'] for r in self.s.search([query], limit=10) if r['id'] == active)
        before = score()
        spam = self.add(' '.join(['đối soát']*15)+' bản cũ đã hủy.', valid_from='2026-01-01')
        self.s.expire(spam, '2026-01-02', 'Đã hủy')
        self.assertEqual(score(), before)
        self.s.reindex()
        self.assertEqual(score(), before)

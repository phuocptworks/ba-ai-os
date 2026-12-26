# SPDX-License-Identifier: MIT
"""Lịch sử giả lập; không đọc dữ liệu thật của máy."""
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from core import engine
from core.pack_schema import load_pack
from tests.helpers import ROOT, isolated_env, module

PACK = ROOT / 'packs/tools/habit-to-skill'
SCRIPT = PACK / 'habit_scan.py'
LOCAL = timezone(timedelta(hours=7))
CWD = '/srv/work/demo-alpha'


def ago(days, hour=2, minute=0, second=0):
    """Mốc UTC của ngày cách hôm nay (giờ UTC+7) `days` ngày; hour là giờ UTC."""
    day = datetime.now(LOCAL).date() - timedelta(days=days)
    return f'{day.isoformat()}T{hour:02d}:{minute:02d}:{second:02d}.000Z'


def day(days):
    return (datetime.now(LOCAL).date() - timedelta(days=days)).isoformat()


def parse(text):
    """Đọc lại danh sách câu của "extract" thành dict, theo thứ tự ID."""
    prompts, header = [], None
    for line in text.splitlines():
        if line.startswith('## '):
            header = line[3:].split(' ', 2)
        else:
            identifier, clock, body = line.split(' ', 2)
            prompts.append({'id': identifier, 'date': header[0], 'time': clock, 'session': header[1],
                            'project': header[2], 'text': body})
    return sorted(prompts, key=lambda p: p['id'])


def user(when, content, cwd=CWD, **extra):
    return dict({'type': 'user', 'timestamp': when, 'cwd': cwd,
                 'message': {'role': 'user', 'content': content}}, **extra)


def assistant(when, text='', writes=(), **extra):
    blocks = [{'type': 'text', 'text': text}] if text else []
    blocks += [{'type': 'tool_use', 'name': 'Write', 'input': {'file_path': str(p)}} for p in writes]
    return dict({'type': 'assistant', 'timestamp': when, 'cwd': CWD,
                 'message': {'role': 'assistant', 'content': blocks}}, **extra)


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home, self.temp = self.root / 'home', self.root / 'tmp'
        self.home.mkdir()
        self.temp.mkdir()
        self.state_dir = self.home / '.ai-os/habit-to-skill/claude-code'
        self.skills = self.home / '.claude/skills'
        self.master = self.home / '.ai-os/user-skills'
        self.env = isolated_env(self.home)
        for key in ('CLAUDE_CONFIG_DIR', 'CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CODEX_THREAD_ID',
                    'CODEX_INTERNAL_ORIGINATOR_OVERRIDE', 'CODEX_HOME', 'GEMINI_HOME', 'ANTIGRAVITY_CONVERSATION_ID'):
            self.env.pop(key, None)
        # Dạng POSIX "ICT-7" nghĩa là UTC+7, dùng được cả trên CRT của Windows.
        self.env.update(TZ='ICT-7', TMPDIR=str(self.temp), TEMP=str(self.temp), TMP=str(self.temp))

    def history(self, records, name='11111111-aaaa', slug='-srv-work-demo-alpha', tail=''):
        path = self.home / '.claude/projects' / slug / (name + '.jsonl')
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [r if isinstance(r, str) else json.dumps(r, ensure_ascii=False) for r in records]
        path.write_text(''.join(line + '\n' for line in lines) + tail, encoding='utf-8')
        return path

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-B', str(SCRIPT), '--agent', 'claude-code', '--home', str(self.home), *map(str, args)],
                              capture_output=True, encoding='utf-8', env=self.env, timeout=60)

    def ok(self, *args):
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        if isinstance(data.get('prompts'), str):
            data.update(text=data['prompts'], prompts=parse(data['prompts']))
        return data

    def fail(self, *args):
        result = self.run_cli(*args)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertTrue(result.stderr.startswith('LỖI'), result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        return result.stderr

    def consent(self):
        self.ok('consent', 'on')

    def extract(self, *args):
        self.consent()
        return self.ok('extract', *args)

    def count(self, scan, groups):
        path = Path(scan['work_dir']) / 'groups.json'
        path.write_text(json.dumps(groups, ensure_ascii=False), encoding='utf-8')
        return self.ok('count', '--scan', scan['scan_id'], '--groups', path)['groups']


def group(name, *ids):
    return {'name': name, 'episodes': [{'id': i, 'continues': None} for i in ids]}


class ConsentTests(Base):
    def test_status_on_off_and_mode(self):
        self.assertFalse(self.ok('consent', 'status')['consent'])
        self.assertFalse(self.state_dir.exists())
        self.consent()
        self.assertTrue(self.ok('consent', 'status')['consent'])
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE((self.state_dir / 'state.json').stat().st_mode), 0o600)
        self.ok('decide', '--name', 'Viết thư', '--answer', 'never')
        self.assertFalse(self.ok('consent', 'off')['consent'])
        self.fail('extract')
        self.assertIn('viết-thư', (self.state_dir / 'state.json').read_text(encoding='utf-8'))

    def test_purge_keeps_user_skills(self):
        self.history([user(ago(1), 'một việc')])
        scan = self.extract()
        kept = self.master / 'my-skill/SKILL.md'
        kept.parent.mkdir(parents=True)
        kept.write_text('của người dùng', encoding='utf-8')
        result = self.ok('consent', 'off', '--purge')
        self.assertTrue(result['purged'])
        self.assertEqual(result['removed_scans'], 1)
        self.assertFalse(Path(scan['work_dir']).exists())
        self.assertFalse(self.state_dir.exists())
        self.assertTrue(kept.is_file())
        self.fail('consent', 'on', '--purge')

    def test_preview_before_consent_returns_counts_only(self):
        self.history([user(ago(3), 'CHUỖI-BÍ-MẬT-A'), user(ago(1), 'CHUỖI-BÍ-MẬT-B')])
        result = self.run_cli('preview')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('CHUỖI-BÍ-MẬT', result.stdout)
        self.assertNotIn('demo-alpha', result.stdout)
        data = json.loads(result.stdout)
        self.assertEqual((data['files'], data['prompts'], data['projects'], data['unreadable_files']), (1, 2, 1, 0))
        self.assertEqual((data['first_date'], data['last_date']), (day(3), day(1)))
        self.assertGreater(data['approx_chars_to_send'], 0)
        self.assertIn('nhà cung cấp mô hình', data['notice'])
        self.assertFalse(self.state_dir.exists())
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_every_history_command_refuses_without_consent(self):
        self.history([user(ago(1), 'một việc')])
        for args in (['extract'], ['count', '--scan', '0' * 16, '--groups', 'x'],
                     ['samples', '--scan', '0' * 16, '--ids', 'p00001'],
                     ['decide', '--name', 'x', '--answer', 'later']):
            self.assertIn('đồng ý', self.fail(*args))
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_corrupt_state_and_bad_arguments(self):
        self.state_dir.mkdir(parents=True)
        (self.state_dir / 'state.json').write_text('{hỏng', encoding='utf-8')
        self.assertIn('state.json', self.fail('extract'))
        self.ok('consent', 'off', '--purge')
        self.assertIn('tham số', self.fail('nonsense'))
        self.assertIn('--days', self.fail('preview', '--days', '0'))


class ExtractTests(Base):
    def test_local_dates_and_midnight(self):
        self.history([user(ago(5, 16, 59, 59), 'trước nửa đêm'), user(ago(5, 17), 'đúng nửa đêm'),
                      user(ago(4, 17, 30), 'sau nửa đêm')])
        prompts = self.extract()['prompts']
        self.assertEqual([(p['date'], p['time']) for p in prompts],
                         [(day(5), '23:59'), (day(4), '00:00'), (day(3), '00:30')])
        self.assertEqual([p['id'] for p in prompts], ['p00001', 'p00002', 'p00003'])

    def test_window_and_output_shape(self):
        self.history([user(ago(45), 'quá cũ'), user(ago(29), 'ngày đầu cửa sổ'), user(ago(0, 0), 'hôm nay')])
        data = self.extract()
        self.assertEqual([p['text'] for p in data['prompts']], ['ngày đầu cửa sổ', 'hôm nay'])
        self.assertEqual(data['text'].splitlines()[:2],
                         [f'## {day(29)} 11111111 demo-alpha', 'p00001 09:00 ngày đầu cửa sổ'])
        self.assertEqual((data['prompt_count'], data['text_limit'], data['truncated']), (2, 280, 0))
        self.assertEqual(data['prompts'][0]['session'], '11111111')
        self.assertEqual(data['prompts'][0]['project'], 'demo-alpha')
        self.assertEqual(len(self.ok('extract', '--days', '60')['prompts']), 3)
        work = Path(data['work_dir'])
        mapping = (work / 'map.json').read_text(encoding='utf-8')
        self.assertNotIn('ngày đầu cửa sổ', mapping)
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(work.stat().st_mode), 0o700)

    def test_agent_authored_records_are_excluded(self):
        typed = [user(ago(2, 1), 'gõ tay sdk', promptSource='sdk'),
                 user(ago(2, 2), 'gõ tay typed', promptSource='typed', origin={'kind': 'human'}),
                 user(ago(2, 3), [{'type': 'text', 'text': 'kèm ảnh'}, {'type': 'image', 'source': {}}]),
                 user(ago(2, 4), '<system-reminder>ẩn</system-reminder>\nsau nhắc nhở')]
        generated = [user(ago(2, 5), 'meta', isMeta=True), user(ago(2, 5), 'side', isSidechain=True),
                     user(ago(2, 5), 'compact', isCompactSummary=True),
                     user(ago(2, 5), 'cli', entrypoint='sdk-cli'),
                     user(ago(2, 5), 'bot', origin={'kind': 'task-notification'}),
                     user(ago(2, 5), [{'type': 'tool_result', 'content': 'x'}]),
                     user(ago(2, 5), '<system-reminder>chỉ nhắc</system-reminder>')]
        for text in ['<command-name>/x</command-name>', 'Caveat: x', '[Request interrupted by user]',
                     'Stop hook feedback: x', 'Base directory for this skill: x',
                     'This session is being continued from', '──── From coordinator', 'Read the task packet now',
                     'Set AG_ROLE=worker']:
            generated.append(user(ago(2, 6), text))
        self.history(typed + generated)
        data = self.extract()
        self.assertEqual([p['text'] for p in data['prompts']],
                         ['gõ tay sdk', 'gõ tay typed', 'kèm ảnh', 'sau nhắc nhở'])
        self.assertEqual(sum(data['health']['excluded_records'].values()), len(generated))

    def test_redaction_and_text_cut(self):
        token = 'gh' + 'p_' + 'A1b2' * 8
        long_value = 'Zx9' * 14
        secret_text = ('token ' + token + ' mail person@example.com gọi 0912 345 678 hoặc +84 912-345-678 '
                       'mật khẩu: hunter2 link https://example.com/a?key=abc123&x=1 mã ' + long_value
                       + ' file /home/' + 'someone/notes và C:' + '\\Users\\' + 'someone\\a.txt ngày 2026-01-02 10:00')
        key = '-----BEGIN ' + 'PRIVATE KEY-----\nMIIabc\n-----END ' + 'PRIVATE KEY-----'
        self.history([user(ago(2), secret_text), user(ago(2, 3), key), user(ago(2, 4), 'dài ' * 200)])
        prompts = self.extract()['prompts']
        text = prompts[0]['text']
        for leaked in [token, 'person@', '345 678', '912-345', 'hunter2', 'abc123', long_value, 'someone']:
            self.assertNotIn(leaked, text)
        for marker in ['[SECRET]', '[EMAIL]', '[PHONE]', 'https://example.com/a?[QUERY]', '[TOKEN]', '~',
                       '2026-01-02 10:00']:
            self.assertIn(marker, text)
        self.assertEqual(prompts[1]['text'], '[KEY]')
        self.assertEqual(len(prompts[2]['text']), 280)

    def test_redacts_prefixed_keys_and_handles_long_paste(self):
        self.history([user(ago(2), 'SECRET_KEY=abc123 client_secret: "xyz789" https://me:pw9@example.com/x'),
                      user(ago(2, 3), 'a' * 400000), user(ago(2, 4), 'b.' * 200000)])
        prompts = self.extract()['prompts']
        for leaked in ['abc123', 'xyz789', 'pw9']:
            self.assertNotIn(leaked, prompts[0]['text'])
        self.assertEqual(len(prompts[1]['text']), 280)

    def extract_file(self):
        """Trả (metadata, danh sách câu đọc từ prompts.txt, byte của toàn bộ output)."""
        self.consent()
        result = self.run_cli('extract', '--to-file')
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        path = Path(data['file'])
        self.assertEqual(path, Path(data['work_dir']) / 'prompts.txt')
        sent = len(result.stdout.encode('utf-8')) + path.stat().st_size
        return data, parse(path.read_text(encoding='utf-8')), sent

    def test_busy_month_fits_without_dropping(self):
        words = 'tổng hợp báo cáo phản hồi khách hàng rồi soạn tin nhắn gửi nhóm kiểm thử xem lại'.split()
        lengths = [25, 40, 60, 90, 130, 180, 260, 420]
        per_day = [140, 120, 100] + [50] * 26 + [40]
        self.assertEqual(sum(per_day), 1700)
        for session in range(5):
            records = []
            for days, total in enumerate(per_day):
                for i in range(session, total, 5):
                    text = f'{days}-{i} ' + ' '.join(words[(i + n) % len(words)] for n in range(90))
                    records.append(user(ago(days, 1 + i // 60, i % 60), text[:lengths[i % 8]]))
            self.history(records, name=f'sess000{session}')
        preview = self.ok('preview')
        data, prompts, sent = self.extract_file()
        self.assertEqual((data['truncated'], data['prompt_count'], len(prompts)), (0, 1700, 1700))
        self.assertLess(data['text_limit'], 280)
        self.assertLessEqual(sent, 200 * 1024)
        self.assertEqual(len({p['date'] for p in prompts}), 30)
        self.assertLessEqual(max(len(p['text']) for p in prompts), data['text_limit'])
        self.assertEqual((preview['text_limit'], preview['prompts_over_cap']), (data['text_limit'], 0))
        self.assertEqual(preview['approx_bytes_to_send'], Path(data['file']).stat().st_size - 1)

    def test_text_limit_steps_down(self):
        seen = []
        for count in (100, 750, 1000, 1350):
            self.history([user(ago(i % 5, 1 + i % 8, i % 60), f'{i:05d} ' + 'x y ' * 100) for i in range(count)])
            data, prompts, sent = self.extract_file()
            self.assertEqual((data['truncated'], len(prompts)), (0, count))
            self.assertEqual(max(len(p['text']) for p in prompts), data['text_limit'])
            self.assertLessEqual(sent, 200 * 1024)
            seen.append(data['text_limit'])
        self.assertEqual(seen, [280, 200, 140, 100])

    def test_drops_only_at_lowest_limit_and_keeps_every_date(self):
        records = [user(ago(9, 1 + i // 3600, i // 60 % 60, i % 60), f'câu {i} ' + 'nội dung dài ' * 30)
                   for i in range(2500)]
        records += [user(ago(d), f'việc riêng ngày {d}') for d in (8, 7, 6)]
        self.history(records)
        self.consent()
        result = self.run_cli('extract')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLessEqual(len(result.stdout.encode('utf-8')), 200 * 1024)
        data = json.loads(result.stdout)
        prompts = parse(data['prompts'])
        self.assertEqual(data['text_limit'], 100)
        self.assertGreater(data['truncated'], 0)
        self.assertEqual(data['truncated'] + len(prompts), 2503)
        self.assertEqual({p['date'] for p in prompts}, {day(d) for d in (9, 8, 7, 6)})
        preview = self.ok('preview')
        self.assertEqual((preview['text_limit'], preview['prompts_over_cap']), (100, data['truncated']))

    def test_no_date_disappears_even_when_nothing_fits(self):
        habit = module('ba_habit_scan', 'packs/tools/habit-to-skill/habit_scan.py')
        prompts = [{'date': d, 'time': '09:00', 'session': 's', 'project': 'p', 'text': 'x' * 100}
                   for d in ['a', 'a', 'a', 'b', 'c', 'c']]
        kept, limit, dropped = habit.fit_prompts(prompts, 0)
        self.assertEqual(([p['date'] for p in kept], limit, dropped), (['a', 'b', 'c'], 100, 3))

    def test_repeats_and_acknowledgements_are_filtered(self):
        acknowledgements = ['ok', 'OK em.', 'làm đi', 'Làm đi em!', 'duyệt', 'tiếp đi', 'handoff']
        records = [user(ago(3, 2, i), text) for i, text in enumerate(acknowledgements)]
        records += [user(ago(3, 3), 'chạy lại báo cáo'), user(ago(3, 4), 'Chạy lại   báo cáo'),
                    user(ago(2, 3), 'chạy lại báo cáo'), user(ago(2, 4), 'ok em sửa dòng 2'),
                    user(ago(2, 5), 'dòng một\n\ndòng hai')]
        self.history(records)
        data = self.extract()
        self.assertEqual([p['text'] for p in data['prompts']],
                         ['chạy lại báo cáo', 'chạy lại báo cáo', 'ok em sửa dòng 2', 'dòng một dòng hai'])
        self.assertEqual(data['health']['excluded_records'], {'acknowledgement': 7, 'duplicate_same_day': 1})
        self.assertEqual(self.ok('preview')['health']['excluded_records'], data['health']['excluded_records'])

    def test_generated_prompts_and_pasted_content(self):
        generated = ['<bash-input>ls</bash-input>', '<bash-stdout>x</bash-stdout>',
                     'You are working inside Orca, a tool', 'Background from the session abc',
                     'Task from the session abc', 'Conversation context carried over', 'a side-sessions-event b']
        records = [user(ago(2, 2, i), text) for i, text in enumerate(generated)]
        records += [user(ago(2, 3), '<pasted_content id="1">bảng dán vào</pasted_content id="1">\nsoát bảng này'),
                    user(ago(2, 4), '<pasted_content file="a">chỉ có phần dán</pasted_content>'),
                    user(ago(2, 5), 'trước\n<pasted_content>chưa đóng thẻ'),
                    user(ago(2, 6), '<pasted_content></pasted_content>')]
        self.history(records)
        data = self.extract()
        self.assertEqual([p['text'] for p in data['prompts']],
                         ['soát bảng này bảng dán vào', 'chỉ có phần dán', 'trước chưa đóng thẻ'])
        self.assertEqual(data['health']['excluded_records'],
                         {'bash_io': 2, 'no_text': 1, 'session_relay': 4, 'side_sessions_event': 1})

    def test_partial_last_line_and_health_groups(self):
        self.history([user(ago(2), 'đủ dòng')], tail='{"type": "user", "timesta')
        self.history([], name='22222222-bbbb', slug='-empty')
        self.history([{'type': 'summary', 'summary': 'x'}], name='33333333-cccc', slug='-meta')
        self.history([{'kind': 'human', 'at': 'x', 'body': 'đổi định dạng'}], name='44444444-dddd', slug='-new')
        self.history(['{hỏng', '{hỏng nữa', '[1]'], name='55555555-eeee', slug='-bad')
        self.history([dict(user(ago(2), ''), message={'body': 'mới'})], name='66666666-ffff', slug='-shape')
        health = self.extract()['health']
        self.assertEqual((health['readable'], health['empty'], health['unrecognised']), (1, 2, 3))
        self.assertEqual(health['groups']['demo-alpha'], {'readable': 1, 'empty': 0, 'unrecognised': 0})
        self.assertTrue(health['warnings'])

    def test_renamed_schema_is_not_silent(self):
        self.history([assistant(ago(2), 'trả lời'), {'type': 'human', 'timestamp': ago(2), 'text': 'x'}])
        health = self.extract()['health']
        self.assertEqual(health['unrecognised'], 1)
        self.assertEqual(len(health['warnings']), 2)

    def test_unreadable_file_and_missing_history(self):
        health = self.extract()['health']
        self.assertIn('Không thấy thư mục lịch sử', health['warnings'][0])
        path = self.history([user(ago(1), 'x')])
        if os.name != 'posix' or os.getuid() == 0:
            self.skipTest('Không tạo được file cấm đọc')
        path.chmod(0)
        self.addCleanup(path.chmod, 0o600)
        self.assertEqual(self.ok('preview')['unreadable_files'], 1)

    def test_exclude_and_windows_paths(self):
        windows = 'D:\\work\\Demo-Beta'
        self.history([user(ago(2), 'trên windows', cwd=windows)], name='22222222-bbbb', slug='D--work-Demo-Beta')
        self.history([user(ago(1), 'trên linux')])
        self.assertEqual([p['project'] for p in self.extract()['prompts']], ['Demo-Beta', 'demo-alpha'])
        for pattern in ['demo-beta', 'D:\\work\\demo-beta', 'D:/work/*', '*Beta']:
            data = self.ok('extract', '--exclude', pattern)
            self.assertEqual([p['text'] for p in data['prompts']], ['trên linux'], pattern)
        self.assertEqual(self.ok('preview', '--exclude', 'demo-alpha', '--exclude', 'demo-beta')['prompts'], 0)

    def test_resumed_copy_is_counted_once(self):
        record = user(ago(3), 'một câu', uuid='u-1')
        self.history([record])
        self.history([record, user(ago(2), 'câu mới', uuid='u-2')], name='22222222-bbbb')
        self.assertEqual(len(self.extract()['prompts']), 2)

    def test_to_file_keeps_text_inside_work_dir(self):
        self.history([user(ago(2), 'nội dung câu')])
        self.consent()
        result = self.run_cli('extract', '--to-file')
        self.assertNotIn('nội dung câu', result.stdout)
        data = json.loads(result.stdout)
        path = Path(data['file'])
        self.assertEqual(path.parent, Path(data['work_dir']))
        self.assertEqual(parse(path.read_text(encoding='utf-8'))[0]['text'], 'nội dung câu')
        self.ok('cleanup', '--scan', data['scan_id'])
        self.assertFalse(path.exists())


class CountTests(Base):
    def test_threshold_at_three_and_four_dates(self):
        self.history([user(ago(d, h), f'việc {d} {h}') for d, h in [(6, 1), (5, 1), (4, 1), (4, 2), (3, 1)]])
        scan = self.extract()
        result = self.count(scan, [group('ba ngày', 'p00001', 'p00002', 'p00003', 'p00004')])[0]
        self.assertEqual((result['repeat_days'], result['eligible']), (2, False))
        self.assertEqual(result['dates'], [day(6), day(5), day(4)])
        result = self.count(scan, [group('bốn ngày', 'p00001', 'p00002', 'p00003', 'p00005')])[0]
        self.assertEqual((result['repeat_days'], result['eligible']), (3, True))
        self.assertEqual(result['evidence'], ['p00001', 'p00002', 'p00003', 'p00005'])

    def test_continued_episode_is_not_new_input(self):
        self.history([user(ago(d), f'việc {d}') for d in (6, 5, 4, 3)])
        scan = self.extract()
        value = group('nối tiếp', 'p00001', 'p00002', 'p00003')
        value['episodes'].append({'id': 'p00004', 'continues': 'p00003'})
        result = self.count(scan, [value])[0]
        self.assertEqual((result['repeat_days'], result['eligible']), (2, False))
        self.assertNotIn('p00004', result['evidence'])

    def test_rejects_bad_groups(self):
        self.history([user(ago(d), f'việc {d}') for d in (3, 2)])
        scan = self.extract()
        path = Path(scan['work_dir']) / 'bad.json'
        forward = {'name': 'a', 'episodes': [{'id': 'p00001', 'continues': 'p00002'}]}
        for value in ([group('a', 'p00009')], [group('a', 'p00001'), group('b', 'p00001')],
                      [group('a', 'p00001', 'p00001')], [group('a', 'p00001'), group('A', 'p00002')],
                      [forward], {'name': 'a'}, [{'name': '', 'episodes': []}]):
            path.write_text(json.dumps(value), encoding='utf-8')
            self.fail('count', '--scan', scan['scan_id'], '--groups', path)
        self.fail('count', '--scan', '../../etc', '--groups', path)
        self.fail('count', '--scan', '0' * 16, '--groups', path)

    def test_decide_and_suppressed(self):
        self.consent()
        self.ok('decide', '--name', 'Viết  Tin Nhắn!', '--answer', 'never')
        self.ok('decide', '--name', 'tổng hợp số liệu', '--answer', 'later')
        self.ok('decide', '--name', 'đã làm', '--answer', 'build')
        self.history([user(ago(2), 'x')])
        scan = self.ok('extract')
        self.assertEqual({(s['name'], s['answer']) for s in scan['suppressed']},
                         {('viết-tin-nhắn', 'never'), ('tổng-hợp-số-liệu', 'later')})
        self.assertEqual(self.count(scan, [group('viết tin nhắn', 'p00001')])[0]['suppressed'], 'never')
        path = self.state_dir / 'state.json'
        state = json.loads(path.read_text(encoding='utf-8'))
        for record in state['decisions'].values():
            record['date'] = day(31)
        path.write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
        self.assertEqual([s['answer'] for s in self.ok('extract')['suppressed']], ['never'])
        self.assertEqual(set(state['decisions']['đã-làm']), {'answer', 'date'})


class SampleTests(Base):
    def sample(self, scan, *ids):
        return self.ok('samples', '--scan', scan['scan_id'], '--ids', *ids)['samples']

    def test_context_replies_and_files(self):
        produced = self.root / 'tin-nhan.md'
        produced.write_text('nội dung', encoding='utf-8')
        os.utime(produced, (time.time() - 40 * 86400,) * 2)
        edited = self.root / 'sua-sau.md'
        edited.write_text('đã sửa', encoding='utf-8')
        records = []
        for i in range(10):
            records += [user(ago(5, 1, i), f'đầu vào {i}'), assistant(ago(5, 1, i, 30), f'đáp {i}')]
        records += [user(ago(5, 2), 'viết tin nhắn'),
                    assistant(ago(5, 2, 1), 'bản nháp', writes=[produced, edited, self.root / 'mat.md']),
                    assistant(ago(5, 2, 1, 5), 'ghi chú thêm'),
                    user(ago(5, 2, 2), 'ngắn hơn, gửi person@example.com'),
                    assistant(ago(5, 2, 3), 'bản ngắn'),
                    assistant(ago(5, 2, 3), 'của agent phụ', isSidechain=True),
                    user(ago(5, 2, 4), 'việc khác hẳn'), assistant(ago(5, 2, 5), 'không thuộc mẫu')]
        self.history(records)
        scan = self.extract()
        ids = {p['text']: p['id'] for p in scan['prompts']}
        self.count(scan, [group('tin nhắn', ids['viết tin nhắn']), group('khác', ids['việc khác hẳn'])])
        result = self.sample(scan, ids['viết tin nhắn'])[0]
        self.assertEqual(len(result['earlier']), 12)
        self.assertEqual(result['earlier'][-1], {'role': 'assistant', 'text': 'đáp 9'})
        self.assertEqual(result['prompt'], 'viết tin nhắn')
        self.assertEqual([t['text'] for t in result['later']],
                         ['bản nháp\nghi chú thêm', 'ngắn hơn, gửi [EMAIL]', 'bản ngắn'])
        self.assertEqual(result['end_reason'], 'next_episode')
        self.assertEqual([(f['exists'], f['changed_since']) for f in result['files']],
                         [(True, False), (True, True), (False, False)])
        self.assertEqual(result['incomplete'], ['file_missing', 'file_changed_since'])

    def test_time_gap_cap_and_unknown_id(self):
        records = [assistant(ago(4, 1), 'trước ' * 3000) for _ in range(2)]
        records += [user(ago(4, 1, 1), 'đề bài ' * 3000)]
        for i in range(12):
            records += [assistant(ago(4, 1, 2 + i), 'kết quả ' * 1500), user(ago(4, 1, 2 + i, 30), f'sửa {i}')]
        records += [user(ago(4, 9), 'sáng hôm khác')]
        self.history(records)
        scan = self.extract()
        first = scan['prompts'][0]['id']
        result = self.sample(scan, first)[0]
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode()), 30 * 1024)
        self.assertEqual(result['end_reason'], 'time_gap')
        self.assertIn('truncated', result['incomplete'])
        self.assertGreater(result['omitted']['later'], 0)
        self.assertTrue(result['earlier'])
        self.assertEqual(result['later'][0]['role'], 'assistant')
        self.fail('samples', '--scan', scan['scan_id'], '--ids', 'p09999')

    def test_acknowledgements_stay_visible(self):
        records = [user(ago(4, 1), 'đề bài')]
        records += [assistant(ago(4, 1, i), 'kết quả ' * 1000) for i in range(1, 3)]
        for i in range(10):
            records += [user(ago(4, 1, 3 + i), f'sửa lần {i}'), assistant(ago(4, 1, 3 + i, 30), 'bản ' * 2000)]
        records += [user(ago(4, 9), 'ok em'), assistant(ago(4, 9, 1), 'đã ghi nhận'), user(ago(4, 9, 2), 'duyệt')]
        self.history(records)
        scan = self.extract()
        self.assertNotIn('ok em', scan['text'])
        result = self.sample(scan, 'p00001')[0]
        self.assertGreater(result['omitted']['later'], 0)
        self.assertEqual([t['text'] for t in result['later'][-2:]], ['ok em', 'duyệt'])
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode()), 30 * 1024)

    def test_source_file_gone_and_to_file(self):
        path = self.history([user(ago(4), 'đề bài'), assistant(ago(4, 3), 'xong')])
        scan = self.extract()
        data = self.ok('samples', '--scan', scan['scan_id'], '--ids', 'p00001', '--to-file')
        self.assertTrue(Path(data['file']).is_file())
        self.assertEqual(Path(data['file']).parent, Path(scan['work_dir']))
        path.unlink()
        self.assertEqual(self.sample(scan, 'p00001')[0]['incomplete'], ['prompt_missing'])


class CleanupTests(Base):
    def test_cleanup_and_leftovers(self):
        self.history([user(ago(2), 'x')])
        first = self.extract()
        second = self.ok('extract')
        self.assertTrue(self.ok('cleanup', '--scan', first['scan_id'])['removed'])
        self.assertFalse(self.ok('cleanup', '--scan', first['scan_id'])['removed'])
        self.fail('cleanup', '--scan', '..')
        unrelated = self.temp / 'unrelated'
        unrelated.mkdir()
        old = time.time() - 2 * 86400
        os.utime(second['work_dir'], (old, old))
        os.utime(unrelated, (old, old))
        third = self.ok('extract')
        self.assertFalse(Path(second['work_dir']).exists())
        self.assertTrue(Path(third['work_dir']).is_dir())
        self.assertTrue(unrelated.is_dir())


class InstallTests(Base):
    def draft(self, name='viet-tin-nhan', body='bước 1', folder='draft'):
        directory = self.root / folder
        directory.mkdir(exist_ok=True)
        (directory / 'SKILL.md').write_text(f'---\nname: {name}\ndescription: "x"\n---\n{body}\n', encoding='utf-8')
        return directory

    def install(self, directory, name='viet-tin-nhan', *extra):
        return self.ok('install', '--draft', directory, '--name', name, *extra)

    def refused(self, directory, name='viet-tin-nhan', *extra):
        return self.fail('install', '--draft', directory, '--name', name, *extra)

    def link(self, path, target):
        try:
            path.symlink_to(target, target_is_directory=target.is_dir())
        except (OSError, NotImplementedError):
            self.skipTest('Nền tảng không cho tạo symlink')

    def test_install_then_replace_keeps_old_version(self):
        draft = self.draft()
        (draft / 'references').mkdir()
        (draft / 'references/mau.md').write_text('mẫu', encoding='utf-8')
        result = self.install(draft, 'viet-tin-nhan', '--runtime', 'claude-code')
        self.assertEqual(result['files'], ['SKILL.md', 'references/mau.md'])
        for root in (self.skills, self.master):
            self.assertTrue((root / 'viet-tin-nhan/references/mau.md').is_file())
        self.assertIn('--replace', self.refused(draft))
        self.ok('consent', 'off', '--purge')
        result = self.install(self.draft(body='bước 2'), 'viet-tin-nhan', '--replace')
        self.assertIn('bước 2', (self.skills / 'viet-tin-nhan/SKILL.md').read_text(encoding='utf-8'))
        previous = Path(result['previous_version'])
        self.assertEqual(previous.parent, self.master / '.versions/viet-tin-nhan')
        self.assertIn('bước 1', (previous / 'SKILL.md').read_text(encoding='utf-8'))
        self.assertEqual(sorted(p.name for p in self.skills.iterdir()), ['viet-tin-nhan'])
        shutil.rmtree(self.skills / 'viet-tin-nhan')
        self.install(self.draft(body='bước 3'), 'viet-tin-nhan', '--replace')

    def test_replace_after_user_edit_is_refused(self):
        self.install(self.draft())
        for path in (self.skills / 'viet-tin-nhan/SKILL.md', self.master / 'viet-tin-nhan/SKILL.md'):
            original = path.read_bytes()
            path.write_bytes(original + b'them')
            self.assertIn('chỉnh sửa', self.refused(self.draft(body='mới'), 'viet-tin-nhan', '--replace'))
            self.assertTrue(path.read_bytes().endswith(b'them'))
            path.write_bytes(original)
        (self.skills / 'viet-tin-nhan/them.md').write_text('file mới', encoding='utf-8')
        self.refused(self.draft(body='mới'), 'viet-tin-nhan', '--replace')

    def test_refuses_names_and_foreign_skills(self):
        draft = self.draft()
        for name in ['../x', 'a/b', 'A-B', 'ba-weekly-status', '.hidden', 'x' * 65]:
            self.refused(draft, name)
        self.assertIn('frontmatter', self.refused(draft, 'ten-khac'))
        self.refused(self.draft(folder='rong'), 'viet-tin-nhan', '--replace')
        foreign = self.skills / 'viet-tin-nhan'
        foreign.mkdir(parents=True)
        (foreign / 'SKILL.md').write_text('của người khác', encoding='utf-8')
        for extra in ([], ['--replace']):
            self.assertIn('không do công cụ này', self.refused(draft, 'viet-tin-nhan', *extra))
        self.assertEqual((foreign / 'SKILL.md').read_text(encoding='utf-8'), 'của người khác')
        shutil.rmtree(foreign)
        (self.skills / 'Viet-Tin-Nhan').mkdir()
        self.refused(draft)
        shutil.rmtree(self.skills)
        (self.master / 'viet-tin-nhan').mkdir(parents=True)
        self.assertIn('user-skills', self.refused(draft))
        self.assertFalse(self.skills.exists())
        self.refused(draft, 'viet-tin-nhan', '--runtime', 'khac')

    def test_refuses_missing_skill_file_and_self_draft(self):
        empty = self.root / 'empty'
        empty.mkdir()
        self.refused(empty)
        self.refused(self.root / 'khong-co')
        self.install(self.draft())
        self.assertIn('nằm ngoài', self.refused(self.master / 'viet-tin-nhan', 'viet-tin-nhan', '--replace'))

    def test_refuses_symlinks(self):
        outside = self.root / 'outside'
        outside.mkdir()
        draft = self.draft()
        self.link(draft / 'escape', outside)
        self.assertIn('symlink', self.refused(draft))
        (draft / 'escape').unlink()
        linked = self.root / 'linked-draft'
        self.link(linked, draft)
        self.refused(linked)
        self.skills.parent.mkdir(parents=True)
        self.link(self.skills, outside)
        self.assertIn('symlink', self.refused(draft))
        self.assertEqual(list(outside.iterdir()), [])

    def agents(self, *folders):
        for folder in folders or ('.codex', '.gemini'):
            (self.home / folder).mkdir(parents=True, exist_ok=True)
        return {'claude-code': self.skills, 'codex': self.home / '.agents/skills',
                'antigravity': self.home / '.gemini/config/skills'}

    def body(self, root):
        return (root / 'viet-tin-nhan/SKILL.md').read_text(encoding='utf-8')

    def record(self):
        return json.loads((self.master / '.installed/viet-tin-nhan.json').read_text(encoding='utf-8'))

    def test_installs_for_agents_on_this_machine(self):
        result = self.install(self.draft())
        self.assertEqual((result['runtimes'], result['not_installed']), (['claude-code'], ['codex', 'antigravity']))
        self.assertFalse((self.home / '.agents').exists() or (self.home / '.gemini').exists())
        roots = self.agents()
        result = self.install(self.draft(name='viet-email'), 'viet-email')
        self.assertEqual(result['runtimes'], list(roots))
        for root in roots.values():
            self.assertTrue((root / 'viet-email/SKILL.md').is_file())
            self.assertEqual([p for p in root.parent.iterdir() if p.name.startswith('.ba-habit')], [])

    def test_adds_agents_to_an_old_single_agent_install(self):
        self.install(self.draft(), 'viet-tin-nhan', '--runtime', 'claude-code')
        record = self.record()
        record['runtime'] = record.pop('runtimes')[0]
        (self.master / '.installed/viet-tin-nhan.json').write_text(json.dumps(record), encoding='utf-8')
        roots = self.agents()
        for _ in range(2):
            result = self.ok('install', '--name', 'viet-tin-nhan')
            self.assertEqual((result['runtimes'], result['previous_version']), (list(roots), None))
            self.assertEqual({self.body(root) for root in roots.values()}, {self.body(self.master)})
        self.assertEqual(self.record()['runtimes'], list(roots))
        self.assertFalse((self.master / '.versions').exists())

    def test_replace_updates_every_installed_agent(self):
        roots = self.agents()
        self.install(self.draft())
        self.install(self.draft(body='bước 2'), 'viet-tin-nhan', '--replace', '--runtime', 'codex')
        for root in roots.values():
            self.assertIn('bước 2', self.body(root))
        edited = roots['antigravity'] / 'viet-tin-nhan/SKILL.md'
        edited.write_text('sửa tay', encoding='utf-8')
        self.assertIn('chỉnh sửa', self.refused(self.draft(body='bước 3'), 'viet-tin-nhan', '--replace'))
        self.assertIn('chỉnh sửa', self.fail('install', '--name', 'viet-tin-nhan'))
        self.assertEqual(edited.read_text(encoding='utf-8'), 'sửa tay')
        self.assertIn('bước 2', self.body(roots['codex']))

    def test_install_without_draft_needs_an_installed_skill(self):
        self.assertIn('--draft', self.fail('install', '--name', 'viet-tin-nhan'))
        self.install(self.draft())
        self.assertIn('--draft', self.fail('install', '--name', 'viet-tin-nhan', '--replace'))

    def test_foreign_skill_in_one_agent_blocks_all(self):
        roots = self.agents()
        for folder in (roots['codex'], self.home / '.codex/skills', roots['antigravity']):
            foreign = folder / 'Viet-Tin-Nhan'
            foreign.mkdir(parents=True)
            self.assertIn('không do công cụ này', self.refused(self.draft()))
            self.assertFalse((self.skills / 'viet-tin-nhan').exists() or (self.master / 'viet-tin-nhan').exists())
            foreign.rmdir()
        self.install(self.draft())

    def test_refuses_linked_agent_folder(self):
        roots = self.agents()
        outside = self.root / 'outside'
        outside.mkdir()
        roots['antigravity'].parent.mkdir(parents=True)
        self.link(roots['antigravity'], outside)
        self.assertIn('symlink', self.refused(self.draft()))
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.skills / 'viet-tin-nhan').exists())

    @unittest.skipIf(os.name == 'nt' or not hasattr(os, 'geteuid') or os.geteuid() == 0, 'Cần quyền thư mục POSIX')
    def test_write_failure_rolls_every_agent_back(self):
        roots = self.agents()
        blocked = roots['antigravity'].parent
        blocked.mkdir(parents=True)
        blocked.chmod(0o500)
        self.addCleanup(blocked.chmod, 0o700)
        self.refused(self.draft())
        for root in (self.master, *list(roots.values())[:2]):
            self.assertFalse((root / 'viet-tin-nhan').exists())
        blocked.chmod(0o700)
        self.install(self.draft())
        blocked.chmod(0o500)
        self.refused(self.draft(body='bước 2'), 'viet-tin-nhan', '--replace')
        for root in (self.master, *roots.values()):
            self.assertIn('bước 1', self.body(root))


class PackTests(unittest.TestCase):
    def test_pack_is_optional_and_valid(self):
        for runtime in ('claude-code', 'codex', 'antigravity'):
            result = load_pack(PACK, runtime=runtime)
            self.assertFalse(result['pack']['default_enabled'])
            self.assertEqual(result['pack']['skills'], ['SKILL.md'])
            self.assertEqual(result['adapter']['hooks'], {})
            self.assertEqual(result['adapter']['mcp_servers'], {})
        self.assertNotIn('habit-to-skill', engine.DEFAULTS)
        self.assertNotIn('ba-habit-to-skill', engine.CORE_SKILLS)

    def test_skill_contract(self):
        text = (PACK / 'SKILL.md').read_text(encoding='utf-8')
        self.assertLess(len(text.splitlines()), 120)
        head = text.split('---', 2)[1]
        self.assertIn('name: ba-habit-to-skill', head)
        for cue in ['việc hay lặp lại', 'biến thành skill', 'tôi hay làm gì', 'Not for', 'ba-weekly-status']:
            self.assertIn(cue, head)

    def test_sync_with_local_skill_overlay(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, home = Path(tmp) / 'repo', Path(tmp) / 'home'
            home.mkdir()
            for name in ['core', 'packs']:
                shutil.copytree(ROOT / name, repo / name, ignore=shutil.ignore_patterns('__pycache__'))
            overlay = repo / 'local/skills/ba-habit-to-skill'
            overlay.mkdir(parents=True)
            shutil.copy(PACK / 'SKILL.md', overlay / 'SKILL.md')
            (repo / 'local/profile.toml').write_text(
                'runtime = "claude-code"\nenabled_packs = ["habit-to-skill"]\nsync_mode = "copy"\n'
                'local_skills = ["ba-habit-to-skill"]\n', encoding='utf-8')
            with patch.dict(os.environ, isolated_env(home)), contextlib.redirect_stdout(io.StringIO()), \
                    patch('check_env.claude_version', return_value='synthetic'), \
                    patch('core.engine.claude_version', return_value='synthetic'):
                self.assertEqual(engine.main(['sync', '--repo', str(repo), '--home', str(home)]), 0)
                self.assertEqual(engine.pack_doctor(home), [])
            self.assertTrue((home / '.claude/skills/ba-habit-to-skill/SKILL.md').is_file())
            self.assertTrue((home / '.claude/ba-ai-os/packs/habit-to-skill/habit_scan.py').is_file())


if __name__ == '__main__':
    unittest.main()

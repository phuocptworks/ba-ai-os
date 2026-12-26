# SPDX-License-Identifier: MIT
"""Lịch sử bịa đặt cho ba agent; không mở lịch sử thật trên máy."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from argparse import Namespace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from tests.helpers import module

h = module('habit_history_under_test', 'packs/tools/habit-to-skill/habit_scan.py')
ENV_KEYS = {k for keys in h.AGENT_ENV.values() for k in keys} | {
    'CODEX_HOME', 'CLAUDE_CONFIG_DIR', 'ORCA_USER_DATA_PATH', 'APPDATA'}


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / 'home'
        self.home.mkdir()
        self.work = Path(temp.name) / 'scans'
        self.work.mkdir()
        self.enterContext(patch.dict(os.environ, {k: '' for k in ENV_KEYS}))
        self.enterContext(patch.object(h, 'temp_root', return_value=self.work))
        self.when = (h.today() - timedelta(days=1)).isoformat() + 'T12:00:00Z'

    def context(self, agent):
        return h.Context(str(self.home), agent)

    def write(self, path, records):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in records), encoding='utf-8')
        return path

    def paths(self, agent, name='session-a'):
        return {'claude-code': self.home / '.claude/projects/demo' / (name + '.jsonl'),
                'codex': self.home / '.codex/sessions/2026/12/26' / (name + '.jsonl'),
                'antigravity': self.home / '.gemini/antigravity/brain' / name /
                '.system_generated/logs/transcript_full.jsonl'}[agent]

    def records(self, agent, prompts=('viết báo cáo thử nghiệm',), **meta):
        if agent == 'claude-code':
            return [{'type': 'user', 'timestamp': self.when, 'cwd': '/demo/project',
                     'message': {'content': t}} for t in prompts]
        if agent == 'codex':
            return [{'type': 'session_meta', 'payload': dict(cwd='/demo/project', source='cli', **meta)}] + [
                {'type': 'response_item', 'timestamp': self.when,
                 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': t}]}}
                for t in prompts]
        return [{'type': 'USER_INPUT', 'created_at': self.when, 'step_index': i,
                 'source': 'USER_EXPLICIT', 'content': '<USER_REQUEST>' + t + '</USER_REQUEST>' +
                 '<ADDITIONAL_METADATA>nội dung bị bỏ</ADDITIONAL_METADATA>'}
                for i, t in enumerate(prompts)]

    def scan(self, agent, **kwargs):
        return h.scan_history(self.context(agent), kwargs.get('days', 30), kwargs.get('patterns', []))

    def consent(self, agent):
        return h.command_consent(self.context(agent), Namespace(action='on', purge=False))

    def extract(self, agent):
        self.consent(agent)
        return h.command_extract(self.context(agent), Namespace(days=30, exclude=[], to_file=False))

    def test_agent_from_install_location_and_checkout(self):
        for folder, agent in (('.claude', 'claude-code'), ('.codex', 'codex'), ('.gemini', 'antigravity')):
            path = self.home / folder / 'ba-ai-os/packs/habit-to-skill/habit_scan.py'
            self.assertEqual(h.choose_agent(None, path), agent)
            self.assertEqual(h.choose_agent(agent, path), agent)
            with self.assertRaises(h.HabitError):
                h.choose_agent(next(r for r in h.RUNTIMES if r != agent), path)
        with self.assertRaises(h.HabitError):
            h.choose_agent(None, self.home / 'checkout/habit_scan.py')
        for cmd in (['preview'], ['consent', 'status'], ['decide', '--name', 'x', '--answer', 'never'],
                    ['extract'], ['samples', '--scan', '0' * 16, '--ids', 'p00001'],
                    ['count', '--scan', '0' * 16, '--groups', 'none']):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(h.main(['--home', str(self.home), *cmd]), 1)

    def test_environment_direct_nested_and_permanent_gemini_home(self):
        for agent in h.RUNTIMES:
            self.assertEqual(h.choose_agent(agent), agent)
            for own in h.AGENT_ENV[agent]:
                with patch.dict(os.environ, {own: 'synthetic'}):
                    self.assertEqual(h.choose_agent(agent), agent)
                    for other in h.RUNTIMES:
                        if other == agent:
                            continue
                        for foreign in h.AGENT_ENV[other]:
                            with self.subTest(agent=agent, own=own, foreign=foreign), patch.dict(
                                    os.environ, {foreign: 'synthetic'}):
                                if foreign == 'GEMINI_HOME':
                                    self.assertEqual(h.choose_agent(agent), agent)
                                else:
                                    with self.assertRaisesRegex(h.HabitError, 'phiên trực tiếp'):
                                        h.choose_agent(agent)
            for other in h.RUNTIMES:
                if other != agent:
                    for foreign in h.AGENT_ENV[other]:
                        with patch.dict(os.environ, {foreign: 'synthetic'}):
                            with self.assertRaises(h.HabitError):
                                h.choose_agent(agent)
            with patch.dict(os.environ, {'GEMINI_HOME': str(self.home / 'gemini')}):
                if agent == 'antigravity':
                    self.assertEqual(h.choose_agent(agent), agent)
                else:
                    with self.assertRaises(h.HabitError):
                        h.choose_agent(agent)

    def test_refusal_precedes_every_history_and_state_open(self):
        commands = (['preview'], ['extract'], ['consent', 'status'], ['consent', 'on'],
                    ['consent', 'off', '--purge'], ['decide', '--name', 'x', '--answer', 'never'],
                    ['count', '--scan', '0' * 16, '--groups', str(self.home / 'groups.json')],
                    ['samples', '--scan', '0' * 16, '--ids', 'p00001'],
                    ['cleanup', '--scan', '0' * 16], ['install', '--name', 'example'])
        for agent in h.RUNTIMES:
            for other in h.RUNTIMES:
                if other == agent:
                    continue
                for own_present in (False, True):
                    env = {h.AGENT_ENV[other][0]: 'synthetic'}
                    if own_present:
                        env[h.AGENT_ENV[agent][0]] = 'synthetic'
                    for command in commands:
                        with self.subTest(agent=agent, other=other, own=own_present, command=command), \
                                patch.dict(os.environ, env), \
                                patch.object(h, 'Context', side_effect=AssertionError('context opened')), \
                                patch('builtins.open', side_effect=AssertionError('file opened')), \
                                patch.object(Path, 'open', side_effect=AssertionError('path opened')), \
                                patch.object(os, 'open', side_effect=AssertionError('descriptor opened')), \
                                contextlib.redirect_stderr(io.StringIO()):
                            self.assertEqual(h.main(['--home', str(self.home), '--agent', agent, *command]), 1)

    def test_one_home_only_chosen_history_is_opened(self):
        for agent in h.RUNTIMES:
            self.write(self.paths(agent), self.records(agent))
        original = h.read_records
        for agent in h.RUNTIMES:
            opened = []
            def guard(path):
                opened.append(path)
                self.assertEqual(path, self.paths(agent))
                return original(path)
            with patch.object(h, 'read_records', side_effect=guard):
                found = self.scan(agent)
            self.assertEqual(len(found['prompts']), 1)
            self.assertEqual(opened, [self.paths(agent)])
            self.assertEqual(found['prompts'][0]['project'], 'unknown' if agent == 'antigravity' else 'project')

    def test_separate_consent_decisions_scans_and_purge(self):
        scans = {}
        for agent in h.RUNTIMES:
            self.write(self.paths(agent), self.records(agent))
            with self.assertRaises(h.HabitError):
                h.require_consent(self.context(agent))
            scans[agent] = self.extract(agent)
            h.command_decide(self.context(agent), Namespace(name=agent, answer='never'))
            state = h.load_state(self.context(agent))
            self.assertEqual(list(state['decisions']), [agent])
        for agent in h.RUNTIMES:
            for other in h.RUNTIMES:
                if agent == other:
                    continue
                for command, args in ((h.command_count, Namespace(scan=scans[other]['scan_id'], groups='none')),
                                      (h.command_samples, Namespace(scan=scans[other]['scan_id'], ids=['p00001'], to_file=False))):
                    with self.assertRaisesRegex(h.HabitError, h.AGENT_NAMES[agent]):
                        command(self.context(agent), args)
        h.command_consent(self.context('codex'), Namespace(action='off', purge=True))
        for agent in ('claude-code', 'antigravity'):
            self.assertTrue(h.load_state(self.context(agent))['consent'])
            self.assertTrue(Path(scans[agent]['work_dir']).exists())
        self.assertFalse(Path(scans['codex']['work_dir']).exists())

    def test_schema_one_is_only_claude_and_keeps_answers(self):
        legacy = self.home / '.ai-os/habit-to-skill/state.json'
        legacy.parent.mkdir(parents=True)
        decisions = {'viết-thư': {'answer': 'never', 'date': h.today().isoformat()}}
        legacy.write_text(json.dumps({'schema': 1, 'consent': True, 'decisions': decisions}), encoding='utf-8')
        for agent in ('codex', 'antigravity'):
            self.assertFalse(h.load_state(self.context(agent))['consent'])
            self.assertTrue(legacy.exists())
        state = h.load_state(self.context('claude-code'))
        self.assertEqual(state['schema'], 2)
        self.assertEqual(state['decisions'], decisions)
        self.assertTrue(state['consent'])
        self.assertFalse(legacy.exists())

    def test_codex_duplicate_records_and_exclusion_reasons(self):
        records = self.records('codex', ['viết báo cáo thử nghiệm', '# AGENTS.md instructions\nchỉ thị',
                                         '<environment_context>ngữ cảnh</environment_context>',
                                         'This session is being continued from a previous conversation.',
                                         'task packet thử nghiệm'])
        records += [{'type': 'event_msg', 'timestamp': self.when,
                     'payload': {'type': 'user_message', 'message': 'viết báo cáo thử nghiệm'}},
                    {'type': 'compacted', 'timestamp': self.when, 'payload': {'summary': 'tóm tắt'}}]
        self.write(self.paths('codex'), records)
        result = self.scan('codex')
        self.assertEqual(len(result['prompts']), 1)
        reasons = result['health']['excluded_records']
        for reason in ('duplicate_record', 'generated', 'dispatch', 'compaction'):
            self.assertGreater(reasons[reason], 0)
        for name, changes, reason in (('exec', {'source': 'exec'}, 'codex_exec'),
                                      ('origin', {'source': 'cli', 'originator': 'codex_exec'}, 'codex_exec'),
                                      ('sub', {'source': {'subagent': {'thread_spawn': {}}}}, 'subagent')):
            records = self.records('codex')
            records[0]['payload'].update(changes)
            self.write(self.paths('codex', name), records)
        reasons = self.scan('codex')['health']['excluded_records']
        self.assertEqual(reasons['codex_exec'], 2)
        self.assertEqual(reasons['subagent'], 1)

    def test_codex_archives_and_home_override(self):
        archive = self.home / '.codex/archived_sessions/old.jsonl'
        self.write(archive, self.records('codex'))
        self.assertEqual(self.scan('codex')['files'], 1)
        custom = self.home / 'custom-codex'
        self.write(custom / 'sessions/one.jsonl', self.records('codex', ['viết tài liệu khác']))
        with patch.object(Path, 'home', return_value=self.home), patch.dict(os.environ, {'CODEX_HOME': str(custom)}):
            c = h.Context(None, 'codex')
            self.assertEqual(c.codex, custom)
            self.assertEqual(h.scan_history(c, 30, [])['files'], 1)
            self.assertEqual(self.context('codex').codex, self.home / '.codex')

    def test_antigravity_locations_full_dedup_fallback_and_backup(self):
        for branch in ('antigravity', 'antigravity-cli', 'antigravity-ide', 'antigravity-backup'):
            path = self.home / '.gemini' / branch / 'brain/shared/.system_generated/logs/transcript_full.jsonl'
            self.write(path, self.records('antigravity'))
        path = self.paths('antigravity')
        self.write(path.with_name('transcript.jsonl'), self.records('antigravity', ['bản bị bỏ']))
        self.write(path, self.records('antigravity', ['bản đầy đủ']))
        orca = self.home / '.config/orca/agy-sessions/pane/brain/orca/.system_generated/logs/transcript.jsonl'
        records = self.records('antigravity', ['bản dự phòng'])
        records[0]['truncated_fields'] = ['content']
        self.write(orca, records)
        result = self.scan('antigravity')
        self.assertEqual(result['files'], 3)
        self.assertEqual(len(result['prompts']), 3)
        self.assertEqual(len({p['session'] for p in result['prompts']}), 3)
        self.assertNotIn('bản bị bỏ', [p['text'] for p in result['prompts']])
        self.assertEqual(result['health']['excluded_records']['possibly_incomplete'], 1)
        scan = self.extract('antigravity')
        data = json.loads((Path(scan['work_dir']) / 'map.json').read_text())
        identifier = next(i for i, loc in data['ids'].items() if loc['file'] == str(orca))
        sample = h.command_samples(self.context('antigravity'), Namespace(scan=scan['scan_id'], ids=[identifier], to_file=False))
        self.assertIn('possibly_incomplete', sample['samples'][0]['incomplete'])
        custom = self.home / 'custom-gemini'
        self.write(custom / 'brain/custom/.system_generated/logs/transcript_full.jsonl', self.records('antigravity', ['nhánh riêng']))
        with patch.object(Path, 'home', return_value=self.home), patch.dict(os.environ, {'GEMINI_HOME': str(custom)}):
            self.assertIn(custom / 'brain', h.Context(None, 'antigravity').history_roots)
            self.assertNotIn(custom / 'brain', self.context('antigravity').history_roots)

    def test_antigravity_wrapper_and_fail_closed_exclusions(self):
        self.write(self.paths('antigravity', 'none'), self.records('antigravity', ['viết báo cáo']))
        for name, arg in (('hidden', {'nested': ['C:\\private\\report.md']}),
                          ('kept', {'Path': '/public/report.md'})):
            records = self.records('antigravity', ['nội dung ' + name]) + [{
                'type': 'PLANNER_RESPONSE', 'created_at': self.when, 'content': 'đáp',
                'tool_calls': [{'name': 'read_file', 'args': arg}]}]
            self.write(self.paths('antigravity', name), records)
        found = self.scan('antigravity', patterns=['PRIVATE'])
        self.assertEqual([p['text'] for p in found['prompts']], ['nội dung kept'])
        self.assertEqual(found['health']['excluded_records']['excluded_no_path'], 1)
        self.assertEqual(found['health']['excluded_records']['excluded_file'], 1)
        records = self.records('antigravity', ['đường dẫn tương đối']) + [{
            'type': 'PLANNER_RESPONSE', 'created_at': self.when, 'content': 'đáp',
            'tool_calls': [{'name': 'read_file', 'args': {'Path': 'notes'}}]}]
        self.write(self.paths('antigravity', 'relative'), records)
        self.assertIn('đường dẫn tương đối', [p['text'] for p in self.scan('antigravity', patterns=['private'])['prompts']])
        raw = self.records('antigravity', ['không wrapper'])
        raw[0]['content'] = 'không wrapper'
        self.write(self.paths('antigravity', 'raw'), raw)
        found = self.scan('antigravity')
        self.assertIn('không wrapper', [p['text'] for p in found['prompts']])
        preview = h.command_preview(self.context('antigravity'), Namespace(days=30, exclude=['private']))
        self.assertIn('unknown', ' '.join(preview['health']['warnings']))
        self.assertIn('Antigravity', preview['notice'])

    def test_shared_filters_redaction_window_unknown_and_old_file_skip(self):
        for agent in h.RUNTIMES:
            records = self.records(agent, ['gửi thư person@example.org', 'gửi thư person@example.org', 'ok', 'AG_ROLE=worker'])
            self.write(self.paths(agent), records)
            old = self.write(self.paths(agent, 'old'), self.records(agent, ['rất cũ']))
            os.utime(old, (1, 1))
            unknown = self.write(self.paths(agent, 'unknown'), [{'type': 'future_format'}])
            original = h.read_records
            def guard(path):
                self.assertNotEqual(path, old)
                return original(path)
            with patch.object(h, 'read_records', side_effect=guard):
                result = self.scan(agent)
            self.assertEqual(len(result['prompts']), 1)
            self.assertIn('[EMAIL]', result['prompts'][0]['text'])
            self.assertEqual(result['health']['unrecognised'], 1)
            reasons = result['health']['excluded_records']
            for reason in ('acknowledgement', 'duplicate_same_day', 'dispatch'):
                self.assertEqual(reasons[reason], 1)
            self.assertTrue(result['health']['warnings'])
            with self.assertRaises(h.HabitError):
                h.session_turns(self.context(agent), {'file': str(self.home / 'outside.jsonl')}, [])

    def test_samples_earlier_later_written_files_and_source_boundary(self):
        for agent in h.RUNTIMES:
            records = self.records(agent, ['việc trước', 'soạn tài liệu chính'])
            target = str(self.home / 'output.md')
            Path(target).write_text('kết quả bịa đặt', encoding='utf-8')
            if agent == 'claude-code':
                records.append({'type': 'assistant', 'timestamp': self.when,
                                'message': {'content': [{'type': 'text', 'text': 'kết quả'},
                                {'type': 'tool_use', 'name': 'Write', 'input': {'file_path': target}}]}})
            elif agent == 'codex':
                records.extend([{'type': 'response_item', 'timestamp': self.when,
                                 'payload': {'type': 'message', 'role': 'assistant',
                                             'content': [{'type': 'output_text', 'text': 'kết quả'}]}},
                                {'type': 'response_item', 'timestamp': self.when,
                                 'payload': {'type': 'custom_tool_call', 'name': 'apply_patch',
                                             'input': '*** Begin Patch\n*** Add File: ' + target + '\n+x\n*** End Patch'}}])
            else:
                records.append({'type': 'PLANNER_RESPONSE', 'created_at': self.when, 'content': 'kết quả',
                                'tool_calls': [{'name': 'write_file', 'args': {'Path': target}}]})
            self.write(self.paths(agent), records)
            scan = self.extract(agent)
            result = h.command_samples(self.context(agent), Namespace(scan=scan['scan_id'], ids=['p00002'], to_file=False))
            sample = result['samples'][0]
            self.assertEqual(sample['earlier'][0]['text'], 'việc trước')
            self.assertEqual(sample['later'][0]['text'], 'kết quả')
            self.assertEqual(sample['files'][0]['path'], target)
            self.assertLessEqual(h.size(sample), h.SAMPLE_LIMIT)
            other = self.paths(next(r for r in h.RUNTIMES if r != agent))
            with self.assertRaises(h.HabitError):
                h.session_turns(self.context(agent), {'file': str(other)}, [])
            if hasattr(os, 'symlink'):
                link = self.paths(agent, 'link')
                link.parent.mkdir(parents=True, exist_ok=True)
                try:
                    link.symlink_to(self.home / 'outside.jsonl')
                except OSError:
                    continue
                with self.assertRaises(h.HabitError):
                    h.session_turns(self.context(agent), {'file': str(link)}, [])

    def test_local_dates_window_repeat_count_and_acknowledgements(self):
        for agent in h.RUNTIMES:
            records = []
            for offset in (30, 29, 3, 2, 1, -2):
                self.when = datetime.combine(h.today() - timedelta(days=offset), datetime.min.time()).astimezone().isoformat()
                records.extend(self.records(agent, ['công việc ngày ' + str(offset)])[1:] if agent == 'codex'
                               else self.records(agent, ['công việc ngày ' + str(offset)]))
            if agent == 'codex':
                records.insert(0, {'type': 'session_meta', 'payload': {'cwd': '/demo/project', 'source': 'cli'}})
            self.write(self.paths(agent), records)
            found = self.scan(agent)
            self.assertEqual(len(found['prompts']), 4)
            self.assertEqual(found['since'], h.today() - timedelta(days=29))
            scan = self.extract(agent)
            groups = Path(scan['work_dir']) / 'groups.json'
            groups.write_text(json.dumps([{'name': 'việc lặp', 'episodes': [
                {'id': 'p0000' + str(i), 'continues': None} for i in range(1, 5)]}]), encoding='utf-8')
            result = h.command_count(self.context(agent), Namespace(scan=scan['scan_id'], groups=str(groups)))
            self.assertEqual(result['groups'][0]['repeat_days'], 3)
            self.assertTrue(result['groups'][0]['eligible'])
            # Múi giờ trong bản ghi khác múi giờ máy: ngày phải tính sau khi chuyển giờ.
            self.when = (h.today() - timedelta(days=1)).isoformat() + 'T00:30:00+23:00'
            self.write(self.paths(agent), self.records(agent, ['đổi ngày theo múi giờ', 'ok']))
            found = self.scan(agent)
            expected = datetime.fromisoformat(self.when).astimezone().date().isoformat()
            self.assertEqual(found['prompts'][0]['date'], expected)
            scan = self.extract(agent)
            sample = h.command_samples(self.context(agent), Namespace(scan=scan['scan_id'], ids=['p00001'], to_file=False))
            self.assertEqual(sample['samples'][0]['later'][-1]['text'], 'ok')

    def test_caps_and_sample_reads_each_file_once_for_all_agents(self):
        for agent in h.RUNTIMES:
            self.write(self.paths(agent), self.records(agent, [str(i) + ' nội dung dài ' * 70 for i in range(150)]))
            self.consent(agent)
            with patch.object(h, 'OUTPUT_LIMIT', 16000):
                scan = h.command_extract(self.context(agent), Namespace(days=30, exclude=[], to_file=False))
                self.assertLessEqual(len(h.render(scan).encode('utf-8')), 16000)
                self.assertGreater(scan['truncated'], 0)
            with patch.object(h, 'read_records', wraps=h.read_records) as read:
                samples = h.command_samples(self.context(agent), Namespace(scan=scan['scan_id'], ids=['p00001', 'p00002'], to_file=False))
                self.assertEqual(read.call_count, 1)
            for sample in samples['samples']:
                self.assertLessEqual(h.size(sample), h.SAMPLE_LIMIT)
            self.assertNotIn('nội dung dài', (Path(scan['work_dir']) / 'map.json').read_text(encoding='utf-8'))
            self.assertNotIn('nội dung dài', self.context(agent).state_file.read_text(encoding='utf-8'))

    def test_project_exclusion_on_each_agent_and_no_log_folder_matching(self):
        for agent in h.RUNTIMES:
            records = self.records(agent)
            if agent == 'antigravity':
                records.append({'type': 'PLANNER_RESPONSE', 'created_at': self.when, 'content': 'đáp',
                                'tool_calls': [{'name': 'run_command', 'args': {'CommandLine': 'cat /demo/project/file.md'}}]})
            self.write(self.paths(agent), records)
            self.assertFalse(self.scan(agent, patterns=['/demo/project'])['prompts'])
            self.assertEqual(len(self.scan(agent, patterns=['logs'])['prompts']), 1)

    def test_new_format_and_malformed_payload_are_unrecognised(self):
        for agent, records in (
                ('codex', [{'type': 'response_item', 'payload': []}]),
                ('codex', [{'type': 'response_item', 'timestamp': self.when, 'payload': {'type': 'new_message'}}]),
                ('codex', [{'type': 'response_item', 'timestamp': self.when,
                            'payload': {'type': 'message', 'role': 'user', 'content': 'changed format'}}]),
                ('antigravity', [{'type': 'USER_INPUT', 'created_at': self.when, 'content': 123}]),
                ('antigravity', [{'type': 'PLANNER_RESPONSE', 'created_at': self.when, 'tool_calls': None}])):
            self.write(self.paths(agent), records)
            result = self.scan(agent)
            self.assertEqual(result['health']['unrecognised'], 1)
            self.assertTrue(result['health']['warnings'])

    def test_codex_event_only_and_instruction_messages(self):
        records = [{'type': 'event_msg', 'timestamp': self.when,
                    'payload': {'type': 'user_message', 'message': 'yêu cầu chỉ có event'}},
                   {'type': 'response_item', 'timestamp': self.when, 'payload': {
                    'type': 'message', 'role': 'developer', 'content': [{'type': 'input_text', 'text': 'chỉ thị hệ thống'}]}}]
        self.write(self.paths('codex'), records)
        result = self.scan('codex')
        self.assertEqual(len(result['prompts']), 1)
        self.assertEqual(result['health']['excluded_records']['instructions'], 1)

    def test_codex_known_metadata_and_relayed_text_are_not_prompts(self):
        records = self.records('codex') + [
            {'type': 'response_item', 'timestamp': self.when, 'payload': payload} for payload in (
                {'type': 'additional_tools', 'role': 'developer', 'tools': []},
                {'type': 'configuration_update', 'reasoning': {'effort': 'medium'}},
                {'type': 'agent_message', 'author': 'example-agent', 'content': [
                    {'type': 'input_text', 'text': 'lời người dùng được chuyển tiếp'}]},
                {'type': 'compaction', 'encrypted_content': 'example-encrypted-summary'})]
        self.write(self.paths('codex'), records)
        found = self.scan('codex')
        self.assertEqual(found['health']['unrecognised'], 0)
        self.assertEqual(found['health']['readable'], 1)
        self.assertEqual(len(found['prompts']), 1)
        self.assertEqual(found['health']['excluded_records']['agent_message'], 1)
        self.assertEqual(found['health']['excluded_records']['compaction'], 1)
        scan = self.extract('codex')
        sample = h.command_samples(self.context('codex'), Namespace(
            scan=scan['scan_id'], ids=['p00001'], to_file=False))
        self.assertNotIn('lời người dùng được chuyển tiếp', json.dumps(sample, ensure_ascii=False))

    def test_notice_and_adapters_cover_every_agent(self):
        base = Path(h.__file__).parent
        reference = json.loads((base / 'adapters/claude-code.json').read_text())
        for agent in h.RUNTIMES:
            preview = h.command_preview(self.context(agent), Namespace(days=30, exclude=[]))
            self.assertIn(h.AGENT_NAMES[agent], preview['notice'])
            self.assertNotIn('prompts.txt', preview)
            adapter = json.loads((base / 'adapters' / (agent + '.json')).read_text())
            self.assertEqual(adapter['read_only_tools'], reference['read_only_tools'])
            self.assertEqual(adapter['write_tools'], reference['write_tools'])


if __name__ == '__main__':
    unittest.main()

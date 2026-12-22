# SPDX-License-Identifier: MIT
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from core.engine import CORE_SKILLS
from tests.helpers import ROOT, module

routing = module('ba_routing_eval', 'evals/routing_eval.py')


def init_event(**changes):
    return {'type': 'system', 'subtype': 'init', 'skills': list(CORE_SKILLS),
            'model': 'synthetic-model', 'apiKeySource': 'env', **changes}


def assistant(content):
    return {'type': 'assistant', 'message': {'content': content}}


def call(skill=None, key='skill'):
    return {'type': 'tool_use', 'name': 'Skill', 'input': {key: skill or CORE_SKILLS[0]}}


def stream(*events):
    return '\n'.join(json.dumps(e, ensure_ascii=False) for e in events) + '\n'


class RoutingTests(unittest.TestCase):
    def data(self):
        return json.loads((ROOT / 'evals/routing_prompts.json').read_text())

    def test_dataset_exact_counts_and_unique_prompts(self):
        data = self.data()
        self.assertTrue(routing.validate_dataset(data))
        self.assertEqual(len(data['dev']), 72)
        self.assertEqual(len(data['held_out']), 60)
        self.assertEqual(sum(p['expected_skill'] is None for p in data['dev']), 18)
        self.assertEqual(sum(p['expected_skill'] is None for p in data['held_out']), 15)
        self.assertEqual(len({p['prompt'] for rows in data.values() for p in rows}), 132)

    def test_dataset_bad_count_duplicate_id_and_unknown_label(self):
        data = self.data()
        data['dev'].pop(0)
        with self.assertRaises(ValueError):
            routing.validate_dataset(data)
        data = self.data()
        data['held_out'][0]['id'] = data['dev'][0]['id']
        with self.assertRaises(ValueError):
            routing.validate_dataset(data)
        data = self.data()
        data['dev'][0]['expected_skill'] = 'unknown'
        with self.assertRaises(ValueError):
            routing.validate_dataset(data)

    def test_init_exact_core_and_extract_metadata(self):
        for skills in [list(reversed(CORE_SKILLS)), [{'name': s} for s in CORE_SKILLS],
                       list(CORE_SKILLS) + ['debug', 'doctor']]:
            parsed = routing.parse_stream(stream(init_event(skills=skills), assistant([call()])))
            self.assertTrue(parsed['valid'])
            self.assertEqual(parsed['model'], 'synthetic-model')
            self.assertEqual(parsed['apiKeySource'], 'env')
        for skills in [list(CORE_SKILLS)[:-1], list(CORE_SKILLS) + ['ba-user-own'],
                       list(CORE_SKILLS) + ['custom-leaked-skill'],
                       [CORE_SKILLS[0]] * len(CORE_SKILLS), None, 'not-a-list']:
            result = routing.parse_stream(stream(init_event(skills=skills), assistant([call()])))
            self.assertFalse(result['valid'])
            self.assertEqual(result['reason'], 'skills_mismatch')

    def test_missing_init_metadata_is_invalid(self):
        for changes in [{'model': ''}, {'apiKeySource': None}]:
            self.assertFalse(routing.parse_stream(stream(init_event(**changes), assistant([call()])))['valid'])
        self.assertFalse(routing.parse_stream(stream(assistant([call()])))['valid'])

    def test_first_skill_supports_skill_and_command(self):
        for key in ['skill', 'command']:
            result = routing.parse_stream(stream(init_event(), assistant([
                call(CORE_SKILLS[1], key), call(CORE_SKILLS[2])]),
                assistant([call(CORE_SKILLS[3])])))
            self.assertTrue(result['valid'])
            self.assertEqual(result['prediction'], CORE_SKILLS[1])
        result = routing.parse_stream(stream(init_event(), assistant([call('/' + CORE_SKILLS[1] + ' argument', 'command')])))
        self.assertEqual(result['prediction'], CORE_SKILLS[1])

    def test_rc4_reject_unavailable_tool_before_result(self):
        for name in ('Bash', 'Read', 'untrusted-name'):
            tool = {'type': 'tool_use', 'name': name, 'input': {'value': 'private'}}
            for blocks in ([tool], [tool, call()], [call(), tool]):
                result = routing.parse_stream(stream(init_event(), assistant(blocks)))
                self.assertEqual(result, {'valid': False, 'prediction': routing.INVALID,
                                          'reason': 'unexpected_tool'})

    def test_rc4_live_routing_has_no_label_or_execution_tools(self):
        args = argparse.Namespace(isolation='host-auth-project', model='test')
        with patch.object(routing, 'isolated_stage', return_value=(ROOT, {})), \
                patch.object(routing, 'auth_preflight', return_value=True), \
                patch.object(routing, 'collect_first', return_value={'valid': False}) as collect:
            for prompt in self.data()['dev'][::59]:
                routing.live_trial(prompt, args, .01)
                command = collect.call_args.args[0]
                self.assertEqual(command[-2:], ['--', prompt['prompt']])
                self.assertEqual(command[command.index('--tools') + 1], 'Skill')
                self.assertEqual(command[command.index('--append-system-prompt') + 1],
                                 routing.ROUTING_INSTRUCTION)
                self.assertFalse(any(skill in routing.ROUTING_INSTRUCTION for skill in CORE_SKILLS))

    def test_negative_no_skill_and_first_message_boundary(self):
        result = routing.parse_stream(stream(init_event(), assistant([{'type': 'text', 'text': 'Xin chào'}]), assistant([call()])))
        self.assertTrue(result['valid'])
        self.assertIsNone(result['prediction'])
        thinking_then_skill = routing.parse_stream(stream(
            init_event(),
            assistant([{'type': 'thinking', 'thinking': 'checking skill'}]),
            assistant([call(CORE_SKILLS[0])]),
        ))
        self.assertTrue(thinking_then_skill['valid'])
        self.assertEqual(thinking_then_skill['prediction'], CORE_SKILLS[0])

    def test_auth_errors_are_invalid(self):
        for event in [{'type': 'result', 'is_error': True, 'result': 'authentication_error'},
                      {'type': 'error', 'error': 'not logged in'},
                      assistant([{'type': 'text', 'text': 'Invalid API key'}])]:
            result = routing.parse_stream(stream(init_event(), event))
            self.assertEqual(result['prediction'], routing.INVALID)
            self.assertEqual(result['reason'], 'auth')

    def test_rate_limit_messages_are_invalid_not_negative(self):
        event = assistant([{'type': 'text', 'text': "You've hit your 5-hour limit · resets 6:30pm"}])
        result = routing.parse_stream(stream(init_event(), event))
        self.assertFalse(result['valid'])
        self.assertEqual(result['prediction'], routing.INVALID)
        self.assertEqual(result['reason'], 'rate_limit')

    def test_error_flags_timeout_and_nonzero_are_invalid(self):
        base = stream(init_event(), assistant([{'type': 'text', 'text': 'Xin chào'}]))
        for kwargs in [{'returncode': 2}, {'timed_out': True}]:
            self.assertEqual(routing.parse_stream(base, **kwargs)['prediction'], routing.INVALID)
        for event in [{'type': 'result', 'is_error': True}, {'type': 'result', 'subtype': 'error_max_turns'},
                      {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'is_error': True}]}}]:
            self.assertFalse(routing.parse_stream(base + stream(event))['valid'])
        self.assertTrue(routing.parse_stream(base, returncode=-15, terminated_early=True)['valid'])
        self.assertTrue(routing.parse_stream(base + stream({'type': 'result', 'subtype': 'success', 'is_error': False}), returncode=1)['valid'])

    def test_malformed_stream_is_never_negative_pass(self):
        for value in ['', '{', '[]', '{}', stream(init_event()), stream(init_event(), assistant([])),
                      stream(init_event(), assistant([{'type': 'tool_use', 'name': 'Skill', 'input': {}}])),
                      stream(init_event(), assistant([call()])) + 'malformed\n']:
            result = routing.parse_stream(value)
            self.assertEqual(result['prediction'], routing.INVALID, value)
            self.assertFalse(result['valid'])
        rows = [{'expected': None, 'predicted': routing.INVALID}]
        self.assertEqual(routing.score(rows)['correct'], 0)
        self.assertTrue(routing.score(rows)['abort'])

    def test_unrecognized_label_never_echoes_raw_data(self):
        result = routing.parse_stream(stream(init_event(), assistant([call('unrecognized-label argument')])))
        self.assertEqual(result['prediction'], 'UNRECOGNIZED')
        self.assertNotIn('argument', json.dumps(result))

    def rows(self, split='dev', repeats=2):
        return [{'id': p['id'], 'expected': p['expected_skill'], 'predicted': p['expected_skill']}
                for p in self.data()[split] for _ in range(repeats)]

    def test_gate_overall_accuracy_boundary(self):
        rows = self.rows()
        # 14/144 errors are below 10%; distribute to preserve per-skill >=80%.
        for skill in CORE_SKILLS[:7]:
            subset = [r for r in rows if r['expected'] == skill]
            for row in subset[:2]:
                row['predicted'] = None
        self.assertTrue(routing.score(rows, True)['gate_pass'])
        [r for r in rows if r['expected'] == CORE_SKILLS[7]][0]['predicted'] = None
        self.assertFalse(routing.score(rows, True)['gate_pass'])

    def test_gate_per_skill_eighty_percent(self):
        rows = self.rows()
        for row in rows[:2]:
            row['predicted'] = None
        self.assertTrue(routing.score(rows, True)['gate_pass'])
        rows[2]['predicted'] = None
        self.assertFalse(routing.score(rows, True)['gate_pass'])

    def test_gate_negative_false_positives_ten_percent(self):
        rows = self.rows()
        negative = [r for r in rows if r['expected'] is None]
        for row in negative[:3]:
            row['predicted'] = CORE_SKILLS[0]
        self.assertTrue(routing.score(rows, True)['gate_pass'])
        negative[3]['predicted'] = CORE_SKILLS[0]
        self.assertFalse(routing.score(rows, True)['gate_pass'])

    def test_any_invalid_prevents_gate_and_aborts(self):
        rows = self.rows()
        rows[-1]['predicted'] = routing.INVALID
        result = routing.score(rows, True)
        self.assertEqual(result['invalid_count'], 1)
        self.assertFalse(result['gate_pass'])
        self.assertTrue(result['abort'])
        self.assertEqual(result['invalid_policy'], 'zero')
        self.assertFalse(routing.score([], True)['gate_pass'])
        self.assertFalse(routing.score(self.rows()[:-1], True)['gate_pass'])

    def test_gate_requires_each_prompt_and_dynamic_repeats(self):
        for split in self.data():
            for repeats in (2, 3):
                rows = self.rows(split, repeats)
                self.assertTrue(routing.score(rows, True, prompts=self.data()[split], repeats=repeats)['gate_pass'])
                rows[-1] = dict(rows[0])
                self.assertFalse(routing.score(rows, True, prompts=self.data()[split], repeats=repeats)['gate_pass'])

    def test_stage_isolated_without_real_config(self):
        for isolation in ['oauth-env', 'project-sources']:
            with self.subTest(isolation=isolation), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                with patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': 'synthetic-real-config', 'CLAUDE_PLUGIN_ROOT': 'synthetic-plugin'}):
                    project, env = routing.isolated_stage(base, isolation)
                self.assertEqual(project.parent, base)
                self.assertEqual(Path(env['HOME']), base / 'home')
                self.assertNotEqual(env['CLAUDE_CONFIG_DIR'], 'synthetic-real-config')
                self.assertNotIn('CLAUDE_PLUGIN_ROOT', env)
                self.assertTrue((project / '.ba-os/STATUS.md').is_file())
                skill_base = (project if isolation == 'project-sources' else base / 'home') / '.claude/skills'
                self.assertEqual({p.name for p in skill_base.iterdir()}, set(CORE_SKILLS))

    def test_preflight_never_returns_auth_payload(self):
        for response, expected in [(subprocess.CompletedProcess([], 0, '{"loggedIn":true}'), True),
                                   (subprocess.CompletedProcess([], 0, '{"loggedIn":false}'), False),
                                   (subprocess.CompletedProcess([], 1, 'sensitive-output'), False),
                                   (subprocess.CompletedProcess([], 0, 'malformed'), False)]:
            with patch.object(routing.subprocess, 'run', return_value=response):
                self.assertIs(routing.auth_preflight(ROOT, {}), expected)
        with patch.object(routing.subprocess, 'run', side_effect=subprocess.TimeoutExpired('synthetic', 1)):
            self.assertFalse(routing.auth_preflight(ROOT, {}))

    def test_collect_stops_at_first_skill_offline_subprocess(self):
        data = stream(init_event(), assistant([call(CORE_SKILLS[2])]))
        code = 'import sys,time; sys.stdout.write(' + repr(data) + '); sys.stdout.flush(); time.sleep(10)'
        result = routing.collect_first([sys.executable, '-u', '-c', code], ROOT, dict(os.environ), timeout=2)
        self.assertTrue(result['valid'])
        self.assertEqual(result['prediction'], CORE_SKILLS[2])

    def test_collect_timeout_and_malformed_offline_subprocess(self):
        result = routing.collect_first([sys.executable, '-c', 'import time; time.sleep(10)'], ROOT, dict(os.environ), timeout=.1)
        self.assertEqual(result['reason'], 'timeout')
        result = routing.collect_first([sys.executable, '-c', 'print("malformed")'], ROOT, dict(os.environ), timeout=2)
        self.assertFalse(result['valid'])

    def test_live_batch_mock_abort_and_report_allowlist(self):
        args = argparse.Namespace(pilot=None, runs=3, workers=1, split='dev', max_budget_usd=1)
        with patch.object(routing, 'live_trial', return_value={'valid': False, 'prediction': routing.INVALID, 'reason': 'auth'}):
            report = routing.run_live(self.data()['dev'], args)
        self.assertEqual(set(report), {'metrics', 'results'})
        self.assertEqual(len(report['results']), 1)
        self.assertEqual(report['metrics']['invalid_count'], 1)
        self.assertTrue(report['metrics']['abort'])
        self.assertFalse(report['metrics']['gate_pass'])
        self.assertEqual(set(report['results'][0]), {'id', 'expected', 'predicted'})
        self.assertNotIn('prompt', json.dumps(report))

    def test_live_batch_mock_perfect_dynamic(self):
        args = argparse.Namespace(pilot=None, runs=3, workers=4, split='dev', max_budget_usd=1.2)
        def trial(p, args, budget):
            self.assertAlmostEqual(budget, 1.2 / (len(self.data()['dev']) * args.runs))
            return {'valid': True, 'prediction': p['expected_skill']}
        with patch.object(routing, 'live_trial', side_effect=trial):
            report = routing.run_live(self.data()['dev'], args)
        self.assertEqual(report['metrics']['correct'], len(self.data()['dev']) * args.runs)
        self.assertTrue(report['metrics']['gate_pass'])

    def test_offline_selfcheck_and_cli(self):
        self.assertTrue(routing.self_check())
        result = subprocess.run([sys.executable, str(ROOT / 'evals/routing_eval.py'), '--offline-check'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('PASS', result.stdout)

    def test_dev_gate_incomplete_or_pilot_cannot_pass(self):
        args = argparse.Namespace(pilot=None, runs=1, workers=4, split='dev', max_budget_usd=1)
        with patch.object(routing, 'live_trial', side_effect=lambda p, a, b: {'valid': True, 'prediction': p['expected_skill']}):
            report = routing.run_live(self.data()['dev'], args)
        self.assertEqual(report['metrics']['correct'], len(self.data()['dev']))
        self.assertFalse(report['metrics']['gate_pass'])
        args.runs, args.pilot = 3, len(self.data()['dev'])
        with patch.object(routing, 'live_trial', side_effect=lambda p, a, b: {'valid': True, 'prediction': p['expected_skill']}):
            report = routing.run_live(self.data()['dev'], args)
        self.assertEqual(report['metrics']['correct'], len(self.data()['dev']) * args.runs)
        self.assertFalse(report['metrics']['gate_pass'])

    def test_init_mismatch_aborts_even_below_five_percent(self):
        args = argparse.Namespace(pilot=None, runs=1, workers=1, split='dev', max_budget_usd=1)
        count = 0
        def trial(p, args, budget):
            nonlocal count
            count += 1
            if count == 30:
                return {'valid': False, 'prediction': routing.INVALID, 'reason': 'skills_mismatch'}
            return {'valid': True, 'prediction': p['expected_skill']}
        with patch.object(routing, 'live_trial', side_effect=trial):
            report = routing.run_live(self.data()['dev'], args)
        self.assertEqual(len(report['results']), 30)
        self.assertLess(report['metrics']['invalid_rate'], .05)
        self.assertTrue(report['metrics']['abort'])
        self.assertFalse(report['metrics']['completed'])

    def test_live_runtime_error_becomes_invalid_without_raw_exception(self):
        args = argparse.Namespace(pilot=None, runs=1, workers=1, split='dev', max_budget_usd=1)
        with patch.object(routing, 'live_trial', side_effect=OSError('sensitive synthetic runtime detail')):
            report = routing.run_live(self.data()['dev'], args)
        self.assertEqual(report['metrics']['invalid_counts_by_reason'], {'runtime': 1})
        self.assertNotIn('sensitive', json.dumps(report))
        self.assertTrue(report['metrics']['abort'])

    def test_w2_live_model_mismatch_is_invalid(self):
        args = argparse.Namespace(isolation='oauth-env', model='requested-model')
        prompt = self.data()['dev'][0]
        for model, valid in [('requested-model', True), ('different-model', False)]:
            parsed = {'valid': True, 'prediction': CORE_SKILLS[0], 'model': model}
            with patch.object(routing, 'isolated_stage', return_value=(ROOT, {})), \
                    patch.object(routing, 'auth_preflight', return_value=True), \
                    patch.object(routing, 'collect_first', return_value=parsed):
                result = routing.live_trial(prompt, args, .01)
            self.assertEqual(result['valid'], valid)
            if not valid:
                self.assertEqual(result['reason'], 'model_mismatch')

    def test_w2_dataset_minimums_and_prompt_uniqueness(self):
        data = self.data()
        data['held_out'][0]['prompt'] = data['dev'][0]['prompt']
        with self.assertRaises(ValueError):
            routing.validate_dataset(data)
        data = self.data()
        data['held_out'] = [p for p in data['held_out'] if p['expected_skill'] is not None]
        with self.assertRaises(ValueError):
            routing.validate_dataset(data)
        with patch.object(routing, 'CORE_SKILLS', CORE_SKILLS + ('ba-extra-skill',)):
            with self.assertRaises(ValueError):
                routing.validate_dataset(self.data())

    def test_w2_cli_repeats_alias_and_validation(self):
        for flag in ('--repeats', '--runs'):
            result = subprocess.run([sys.executable, '-B', str(ROOT / 'evals/routing_eval.py'),
                                     '--offline-check', flag, '3'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'evals/routing_eval.py'),
                                 '--live', '--model', 'synthetic', '--repeats', '0'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)

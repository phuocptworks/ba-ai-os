# SPDX-License-Identifier: MIT
"""Kiểm truy vết bằng dữ liệu tổng hợp, không dùng mạng hoặc bộ cài thật."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import engine
from tests.helpers import ROOT, module

PACK = ROOT / 'packs/tools/spec-validators'
trace = module('trace_checker_test', 'packs/tools/spec-validators/trace_checker.py')


class TraceCheckerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.doc = self.root / 'spec.md'
        self.doc.write_text('# Quy tắc đặt lịch\n', encoding='utf-8')
        self.data = dict(schema_version=1, documents=[dict(
            id='SRS', path='spec.md', version='2.0', sections=['3.1'],
            sha256=hashlib.sha256(self.doc.read_bytes()).hexdigest(),
            rules=[dict(id='BR-01', status='approved', section='3.1')])],
            testcases=[dict(id='TC-01', rule_ids=['BR-01'], content='Chọn giờ hợp lệ',
                            spec_refs=[dict(document_id='SRS', version='2.0', section='3.1')])])
        self.index = self.root / 'spec-index.json'

    def run_check(self, extra=None):
        self.index.write_text(json.dumps(self.data, ensure_ascii=False), encoding='utf-8')
        extra_path = None
        if extra is not None:
            extra_path = self.root / 'trace.json'
            extra_path.write_text(json.dumps(extra, ensure_ascii=False), encoding='utf-8')
        return trace.check_trace(self.index, extra_path)

    def codes(self, result):
        return [item['code'] for item in result.get('findings', [])]

    def observation(self, **changes):
        return dict(rule_id='BR-01', environment='local-demo', date='2026-12-01',
                    observed_result='Từ chối giờ hợp lệ', matches_spec=False, **changes)

    def cli(self, script, *args):
        result = subprocess.run([sys.executable, '-B', str(script), *map(str, args)],
                                capture_output=True, encoding='utf-8', cwd=self.root)
        self.assertEqual(result.stderr, '', result.stderr)
        return result.returncode, json.loads(result.stdout)

    def test_valid_manifest_and_non_execution_receipt(self):
        result = self.run_check()
        self.assertEqual(result['status'], 'ok', result)
        self.assertEqual(result['summary'], dict(documents=1, rules=1, testcases=1,
                                                approved_rules=1, linked_approved_rules=1))
        self.assertTrue(result['not_checked'])

    def test_review_prose_whitespace_and_record_locations(self):
        self.data['testcases'][0]['content'] = '  B1\nB2\n'
        self.data['observations'] = [dict(self.observation(), observed_result='  Kết quả\n')]
        self.assertNotEqual(self.run_check()['status'], 'invalid')
        self.data['testcases'][0]['extra'] = True
        result = self.run_check()
        self.assertIn('testcases[0]', result['message'])
        self.assertIn('TC-01', result['message'])
        del self.data['testcases'][0]['extra']
        self.data['testcases'][0]['id'] = ' TC-01'
        self.assertEqual(self.run_check()['status'], 'invalid')

    def test_review_nested_locations(self):
        self.data['documents'][0]['rules'][0]['status'] = 'bad'
        message = self.run_check()['message']
        for expected in ('documents[0]', 'SRS', 'rules[0]', 'BR-01'):
            self.assertIn(expected, message)

    def test_review_schema_locations_for_missing_and_extra_keys(self):
        records = [('documents', self.data['documents'][0], 'version', 'SRS'),
                   ('testcases', self.data['testcases'][0], 'content', 'TC-01')]
        for kind, record, required, record_id in records:
            for mutation in ('missing', 'extra'):
                with self.subTest(kind=kind, mutation=mutation):
                    original = copy.deepcopy(record)
                    if mutation == 'missing':
                        del record[required]
                    else:
                        record['extra'] = True
                    message = self.run_check()['message']
                    self.assertIn(kind + '[0]', message)
                    self.assertIn(record_id, message)
                    record.clear()
                    record.update(original)
        ref = self.data['testcases'][0]['spec_refs'][0]
        ref['document_id'] = ' SRS'
        message = self.run_check()['message']
        for expected in ('testcases[0]', 'TC-01', 'spec_refs[0]', 'document_id'):
            self.assertIn(expected, message)
        ref['document_id'] = 'SRS'
        for field in ('id', 'version'):
            original = self.data['documents'][0][field]
            self.data['documents'][0][field] = original + ' '
            self.assertEqual(self.run_check()['status'], 'invalid')
            self.data['documents'][0][field] = original

    def test_review_surrogate_clean_json(self):
        self.data['testcases'][0]['id'] = 'TC-\ud800'
        self.index.write_text(json.dumps(self.data, ensure_ascii=True), encoding='utf-8')
        self.assertEqual(trace.check_trace(self.index)['status'], 'invalid')
        for script, prefix in ((PACK / 'trace_checker.py', []), (ROOT / 'setup.py', ['check-trace'])):
            code, result = self.cli(script, *prefix, '--index', self.index)
            self.assertEqual((code, result['status']), (1, 'invalid'))

    def test_review_no_approved_coverage_note(self):
        for rules in ([], *([dict(id=status, status=status)] for status in ('draft', 'open', 'deprecated'))):
            self.data['documents'][0]['rules'] = rules
            self.data['testcases'] = []
            result = self.run_check()
            self.assertTrue(any(item['reason'] == 'không có rule approved để kiểm coverage'
                                for item in result['not_checked']))

    def test_review_symlink_loop_json(self):
        loop = self.root / 'loop.md'
        try:
            loop.symlink_to(loop.name)
        except OSError:
            self.skipTest('Symlink unavailable')
        self.data['documents'][0]['path'] = loop.name
        self.assertEqual(self.run_check()['status'], 'invalid')
        code, result = self.cli(PACK / 'trace_checker.py', '--index', self.index)
        self.assertEqual((code, result['status']), (1, 'invalid'))

    def test_missing_coverage(self):
        self.data['testcases'] = []
        result = self.run_check()
        self.assertEqual(self.codes(result), ['missing_coverage'])
        self.assertEqual(result['findings'][0]['ref'], 'BR-01')

    def test_unlinked_case_is_not_labelled_untested(self):
        self.data['testcases'].append(dict(id='TC-02', content='Chưa liên kết'))
        result = self.run_check()
        self.assertEqual(self.codes(result), ['missing_rule_id'])
        self.assertIn('Chưa ghi mã', result['findings'][0]['message'])

    def test_missing_ids_and_missing_coverage_are_independent(self):
        self.data['testcases'][0]['rule_ids'] = []
        self.assertEqual(self.codes(self.run_check()), ['missing_rule_id', 'missing_coverage'])

    def test_unknown_rule_in_each_artifact_type(self):
        for kind in ('testcases', 'artifacts', 'observations'):
            with self.subTest(kind=kind):
                extra = {'testcases': [dict(id='TC-X', content='Mẫu', rule_ids=['BR-X'])],
                         'artifacts': [dict(id='UI-X', kind='ui', rule_ids=['AC-X'])],
                         'observations': [dict(self.observation(), rule_id='BR-X', matches_spec=True)]}
                self.assertEqual(self.codes(self.run_check({kind: extra[kind]})), ['unknown_ref'])

    def test_unknown_sections_documents_and_hls_refs(self):
        self.data['artifacts'] = [dict(id='API', kind='api', spec_refs=[
            dict(document_id='SRS', version='2.0', section='HLS-404'),
            dict(document_id='MISSING', version='1')])]
        self.data['documents'][0]['rules'][0]['section'] = '404'
        self.assertEqual(self.codes(self.run_check()), ['unknown_ref'] * 3)

    def test_observation_spec_refs_validated(self):
        self.data['observations'] = [self.observation(spec_refs=[
            dict(document_id='SRS', version='1.0', section='missing')])]
        self.assertEqual(self.codes(self.run_check()), ['stale_version', 'unknown_ref', 'observed_divergence'])

    def test_duplicate_id_same_content(self):
        self.data['testcases'].append(copy.deepcopy(self.data['testcases'][0]))
        self.assertEqual(self.codes(self.run_check()), ['duplicate_id'])

    def test_duplicate_id_ignores_outer_whitespace(self):
        cases = [
            ('Chọn giờ hợp lệ', '  Chọn giờ hợp lệ\n'),
            ('\n  Chọn giờ hợp lệ\t\n', 'Chọn giờ hợp lệ'),
            (' Chọn giờ hợp lệ ', '\nChọn giờ hợp lệ\r\n'),
        ]
        for first_content, duplicate_content in cases:
            with self.subTest(first=first_content, duplicate=duplicate_content):
                self.data['testcases'][0]['content'] = first_content
                duplicate = dict(self.data['testcases'][0], content=duplicate_content)
                self.assertEqual(self.codes(self.run_check(dict(testcases=[duplicate]))), ['duplicate_id'])

    def test_reused_id_changed_content_across_sets(self):
        case = dict(self.data['testcases'][0], content='Từ chối giờ hợp lệ')
        self.assertEqual(self.codes(self.run_check(dict(testcases=[case]))),
                         ['duplicate_id', 'reused_id_changed_content'])

    def test_reused_id_flags_content_and_internal_whitespace_changes(self):
        self.data['testcases'][0]['content'] = '  Chọn giờ hợp lệ\n'
        variants = [
            '  Từ chối giờ hợp lệ\n',
            'Chọn  giờ hợp lệ',
            'Chọn\tgiờ hợp lệ',
            'Chọn\ngiờ hợp lệ',
        ]
        for variant in variants:
            with self.subTest(variant=variant):
                case = dict(self.data['testcases'][0], content=variant)
                self.assertEqual(self.codes(self.run_check(dict(testcases=[case]))),
                                 ['duplicate_id', 'reused_id_changed_content'])

    def test_versions_are_exact_labels_not_numeric_guesses(self):
        for version in ('1.0', '3.0', 'release-next'):
            self.data['testcases'][0]['spec_refs'][0]['version'] = version
            self.assertEqual(self.codes(self.run_check()), ['stale_version'])

    def test_sha256_drift_and_case(self):
        self.data['documents'][0]['sha256'] = self.data['documents'][0]['sha256'].upper()
        self.assertEqual(self.run_check()['status'], 'ok')
        self.doc.write_text('Đã sửa', encoding='utf-8')
        self.assertEqual(self.codes(self.run_check()), ['hash_drift'])

    def test_optional_hash_reported_as_unchecked(self):
        del self.data['documents'][0]['sha256']
        result = self.run_check()
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['not_checked'][0]['what'], 'hash')

    def test_per_rule_status_and_no_inferred_approval(self):
        for status in ('draft', 'open', 'deprecated'):
            self.data['documents'][0]['rules'].append(dict(id=status, status=status))
        result = self.run_check()
        self.assertEqual(result['status'], 'ok', result)
        for status in ('draft', 'open', 'deprecated'):
            self.assertEqual(result['rules_by_status'][status], [status])
        del self.data['documents'][0]['rules'][0]['status']
        self.assertEqual(self.run_check()['status'], 'invalid')

    def test_observations_never_supply_test_coverage(self):
        self.data['testcases'] = []
        self.data['observations'] = [dict(self.observation(), matches_spec=True)]
        self.assertEqual(self.codes(self.run_check()), ['missing_coverage'])

    def test_divergence_requires_explicit_decision(self):
        self.data['observations'] = [self.observation()]
        finding = self.run_check()['findings'][0]
        self.assertEqual(finding['code'], 'observed_divergence')
        self.assertEqual(finding['decision'], 'undecided')
        self.assertTrue(finding['requires_decision'])
        for decision in trace.DECISIONS:
            self.data['observations'][0]['decision'] = decision
            finding = self.run_check()['findings'][0]
            self.assertEqual(finding['decision'], decision)
            self.assertEqual(finding['requires_decision'], decision == 'undecided')

    def test_multiple_documents_and_mixed_formats_are_opaque(self):
        for suffix in ('.docx', '.xlsx', '.html'):
            name = 'synthetic' + suffix
            (self.root / name).write_bytes(b'synthetic opaque document')
            self.data['documents'].append(dict(id=suffix, path=name, version='v1',
                                               rules=[dict(id=suffix, status='draft')]))
        result = self.run_check()
        self.assertEqual(result['status'], 'ok', result)
        self.assertEqual(result['summary']['documents'], 4)

    def test_versions_and_sections_belong_to_each_document(self):
        self.data['documents'].append(dict(id='UI', path='spec.md', version='7.0', sections=['screen'],
                                           rules=[dict(id='AC-UI', status='approved', section='screen')]))
        self.data['testcases'].append(dict(id='TC-UI', content='Màn hình', rule_ids=['AC-UI'],
                                          spec_refs=[dict(document_id='UI', version='7.0', section='screen')]))
        self.assertEqual(self.run_check()['status'], 'ok')
        self.data['testcases'][1]['spec_refs'][0]['version'] = '2.0'
        self.assertEqual(self.codes(self.run_check()), ['stale_version'])

    def test_checker_is_read_only_and_offline(self):
        import socket
        self.run_check()
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        with patch.object(socket, 'create_connection', side_effect=AssertionError('Network forbidden')):
            self.assertEqual(trace.check_trace(self.index)['status'], 'ok')
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_invalid_schema_types_keys_and_required_fields(self):
        original = copy.deepcopy(self.data)
        mutations = [lambda d: d.update(schema_version=True), lambda d: d.update(schema_version=2),
                     lambda d: d.update(extra=1), lambda d: d.update(documents=[]),
                     lambda d: d.update(testcases={}), lambda d: d.update(artifacts=[1]),
                     lambda d: d['documents'][0].update(version=2),
                     lambda d: d['documents'][0].update(sha256='x'),
                     lambda d: d['documents'][0].update(sha256=None),
                     lambda d: d['documents'][0].update(sections=['3.1', '3.1']),
                     lambda d: d['documents'][0]['rules'][0].update(status='unknown'),
                     lambda d: d['testcases'][0].update(content=' '),
                     lambda d: d['testcases'][0].update(rule_ids='BR-01'),
                     lambda d: d['testcases'][0].update(rule_ids=['BR-01', 'BR-01']),
                     lambda d: d['testcases'][0].update(spec_refs=[dict(document_id='SRS')]),
                     lambda d: d['testcases'][0].update(spec_refs=[dict(document_id='SRS', version='2.0', section=4)])]
        for i, mutation in enumerate(mutations):
            with self.subTest(case=i):
                self.data = copy.deepcopy(original)
                mutation(self.data)
                self.assertEqual(self.run_check()['status'], 'invalid')

    def test_invalid_observations(self):
        for changes in (dict(date='2026-02-30'), dict(date='20261201'), dict(matches_spec='false'),
                        dict(environment=''), dict(decision='spec_is_truth'), dict(rule_id=[])):
            with self.subTest(changes=changes):
                self.data['observations'] = [dict(self.observation(), **changes)]
                self.assertEqual(self.run_check()['status'], 'invalid')

    def test_duplicate_document_and_rule_ids_fail_closed(self):
        original = copy.deepcopy(self.data['documents'][0])
        self.data['documents'].append(copy.deepcopy(original))
        self.assertEqual(self.run_check()['status'], 'invalid')
        self.data['documents'][1]['id'] = 'OTHER'
        self.assertEqual(self.run_check()['status'], 'invalid')

    def test_paths_confined_on_linux_and_windows(self):
        for path in ('../escape.md', '/etc/passwd', 'C:/spec.docx', 'C:spec.md',
                     '\\\\host\\spec.md', 'folder\\spec.md', 'https://example.test/spec.md'):
            with self.subTest(path=path):
                self.data['documents'][0]['path'] = path
                self.assertEqual(self.run_check()['status'], 'invalid')

    def test_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / 'outside.md'
            outside.write_text('synthetic')
            link = self.root / 'link.md'
            try:
                link.symlink_to(outside)
            except OSError:
                self.skipTest('Symlink unavailable on this platform')
            self.data['documents'][0]['path'] = 'link.md'
            self.assertEqual(self.run_check()['status'], 'invalid')

    def test_bom_invalid_json_duplicate_keys_and_size_limit(self):
        for content in ('{', '{"schema_version":1,"schema_version":1}', '[1]', '{"schema_version":NaN}'):
            self.index.write_text(content, encoding='utf-8')
            self.assertEqual(trace.check_trace(self.index)['status'], 'invalid')
        self.run_check()
        self.index.write_bytes(b'\xef\xbb\xbf' + self.index.read_bytes())
        self.assertEqual(trace.check_trace(self.index)['status'], 'ok')
        self.index.write_bytes(b'\xff')
        self.assertEqual(trace.check_trace(self.index)['status'], 'invalid')
        self.index.write_bytes(b' ' * (trace.MAX_JSON_BYTES + 1))
        self.assertEqual(trace.check_trace(self.index)['status'], 'invalid')

    def test_document_hash_is_bounded(self):
        with patch.object(trace, 'MAX_DOCUMENT_BYTES', 1):
            self.assertEqual(self.run_check()['status'], 'invalid')

    def test_missing_files_and_bad_extra(self):
        self.assertEqual(trace.check_trace(self.index)['status'], 'error')
        self.assertEqual(self.run_check({'extra': []})['status'], 'invalid')
        self.doc.unlink()
        self.assertEqual(self.run_check()['status'], 'invalid')

    def test_cli_json_exit_codes_all_entrypoints(self):
        self.run_check()
        commands = [(PACK / 'trace_checker.py', []),
                    (PACK / 'spec_validators.py', ['check-trace']),
                    (ROOT / 'setup.py', ['check-trace'])]
        for script, prefix in commands:
            with self.subTest(script=script):
                code, result = self.cli(script, *prefix, '--index', self.index)
                self.assertEqual((code, result['status']), (0, 'ok'))
        self.data['testcases'] = []
        self.run_check()
        for script, prefix in commands:
            code, result = self.cli(script, *prefix, '--index', self.index)
            self.assertEqual((code, result['status']), (1, 'findings'))
        self.index.write_text('{}')
        code, result = self.cli(PACK / 'trace_checker.py', '--index', self.index)
        self.assertEqual((code, result['status']), (1, 'invalid'))
        code, result = self.cli(PACK / 'trace_checker.py', '--index', self.root / 'absent.json')
        self.assertEqual((code, result['status']), (1, 'error'))

    def test_four_skill_pack_bindings(self):
        for skill in ('ba-requirement-spec', 'ba-change-impact', 'ba-api-ui-blueprint', 'ba-verify-and-demo'):
            self.assertIn('spec-validators', engine.SKILL_PACKS[skill])
        for adapter in (PACK / 'adapters').glob('*.json'):
            self.assertIn('check-trace', json.loads(adapter.read_text())['read_only_tools'])

    def test_cli_extra_trace_and_unicode_paths(self):
        self.run_check(dict(testcases=[dict(id='TC-01', content='Nội dung khác', rule_ids=['BR-01'])]))
        folder = self.root / 'Dự án mẫu'
        folder.mkdir()
        index = folder / self.index.name
        index.write_bytes(self.index.read_bytes())
        (folder / self.doc.name).write_bytes(self.doc.read_bytes())
        code, result = self.cli(ROOT / 'setup.py', 'check-trace', '--index', index,
                                '--trace', self.root / 'trace.json')
        self.assertEqual(code, 1)
        self.assertEqual(self.codes(result), ['duplicate_id', 'reused_id_changed_content'])

    def test_sample_fixture_smoke(self):
        code, result = self.cli(ROOT / 'setup.py', 'check-trace', '--index', ROOT / 'sample-project/spec-index.json')
        self.assertEqual((code, result['status']), (0, 'ok'), result)

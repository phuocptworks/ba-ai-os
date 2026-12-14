# SPDX-License-Identifier: MIT
"""Kiểm converter và hook offline; binary fixture chỉ ở thư mục tạm."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tests.helpers import ROOT

PACK = ROOT / 'packs/tools/office-docs'
sys.path.insert(0, str(PACK))
import to_markdown as bridge
import pre_read_guard as guard
from docx_writer import write_docx
from xlsx_writer import write_xlsx
from pptx_writer import write_pptx


class ConvertTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cache = self.root / 'cache'

    def source(self, suffix, value):
        path = self.root / ('nguồn tài liệu' + suffix)
        if isinstance(value, bytes):
            path.write_bytes(value)
        else:
            path.write_text(value, encoding='utf-8')
        return path

    def convert(self, source, **kwargs):
        return bridge.convert(source, self.cache, stdlib_only=True, **kwargs)

    def markdown(self, receipt):
        self.assertEqual(receipt['status'], 'ok')
        path = Path(receipt['output'])
        self.assertEqual(path.parent, self.cache.resolve())
        self.assertEqual(receipt['output_bytes'], path.stat().st_size)
        return path.read_text(encoding='utf-8')

    def test_docx_headings_and_pipe_table(self):
        source = self.source('.docx', write_docx({'title': 'Đặc tả', 'sections': [
            {'heading': 'Yêu cầu', 'level': 2, 'paragraphs': ['REQ-01 phải đặt lịch'],
             'table': {'headers': ['ID', 'AC'], 'rows': [['R1', 'A|B']]}}]}))
        text = self.markdown(self.convert(source))
        for token in ['## Yêu cầu', 'REQ-01 phải đặt lịch', '| ID | AC |', 'A\\|B']:
            self.assertIn(token, text)

    def test_xlsx_all_sheets_capped_and_formula_not_claimed_cached(self):
        source = self.source('.xlsx', write_xlsx({'sheets': [
            {'name': 'Backlog', 'headers': ['ID', 'Owner'], 'rows': [[i, 'Tên'] for i in range(205)]},
            {'name': 'Calc', 'headers': ['Tổng'], 'rows': [[{'formula': 'SUM(A2:A3)'}]]}]}))
        result = self.convert(source)
        text = self.markdown(result)
        self.assertIn('## Backlog', text)
        self.assertIn('200/205 hàng', text)
        self.assertNotIn('| 204 |', text)
        self.assertIn('## Calc', text)
        self.assertIn('=SUM(A2:A3)', text)
        self.assertTrue(result['warnings'])
        cached = self.convert(source)
        self.assertEqual(cached['warnings'], result['warnings'])

    def test_sparse_sheet_does_not_allocate_full_matrix(self):
        fake = {'warnings': [], 'sheets': [{'name': 'Sparse', 'cells': [
            {'row': 1048576, 'column': 16384, 'value': 'X', 'has_formula': False}]}]}
        source = self.source('.xlsx', b'fake; reader mocked')
        with patch.object(bridge, 'read_office', return_value=fake):
            result = self.convert(source, max_rows=2)
        self.assertIn('2/1048575 hàng', self.markdown(result))
        self.assertTrue(result['warnings'])
        self.assertLess(result['output_bytes'], 10000)

    def test_pptx_slides_and_tables(self):
        source = self.source('.pptx', write_pptx({'slides': [
            {'layout': 'title', 'title': 'Tuần 1'},
            {'layout': 'table', 'title': 'Tiến độ', 'headers': ['ID'], 'rows': [['R1']]}]}))
        text = self.markdown(self.convert(source))
        for token in ['## Slide 1: Tuần 1', '## Slide 2: Tiến độ', '| ID |', '| R1 |']:
            self.assertIn(token, text)

    def test_html_headings_lists_links_and_tables_without_active_content(self):
        source = self.source('.html', '<style>secret-style</style><h2>Chào</h2><p>A &amp; B</p>'
                             '<script>secret-script</script><ul><li>Một</li><li>Hai</li></ul>'
                             '<a href="https://example.org/spec">Spec</a><table><tr><th>ID</th></tr>'
                             '<tr><td>R1</td></tr></table>')
        text = self.markdown(self.convert(source))
        for token in ['## Chào', 'A & B', '- Một', '- Hai', '[Spec](https://example.org/spec)', '| R1 |']:
            self.assertIn(token, text)
        self.assertNotIn('secret-', text)
        self.assertNotIn('<script>', text)

    def test_htm_and_unsafe_links_are_plain_text(self):
        text = self.markdown(self.convert(self.source('.htm', '<p><a href="javascript:alert(1)">Read</a></p>')))
        self.assertIn('Read', text)
        self.assertNotIn('javascript:', text)

    def test_csv_and_tsv_limit_and_total(self):
        for suffix, delimiter in [('.csv', ','), ('.tsv', '\t')]:
            with self.subTest(suffix=suffix):
                source = self.source(suffix, 'ID' + delimiter + 'Tên\n' + '\n'.join(f'{i}{delimiter}Tiếng Việt' for i in range(205)))
                text = self.markdown(self.convert(source))
                self.assertIn('200/205 hàng', text)
                self.assertNotIn('| 204 |', text)
                self.assertIn('Tiếng Việt', text)

    def test_json_objects_arrays_and_envelope(self):
        for data in [[{'id': i, 'nested': {'x': 'Đ'}} for i in range(205)],
                     {'items': [{'id': i} for i in range(205)]}, list(range(205))]:
            text = self.markdown(self.convert(self.source('.json', json.dumps(data))))
            self.assertIn('200/205 hàng', text)
        self.assertIn('hello', self.markdown(self.convert(self.source('.json', '"hello"'))))
        self.assertIn('0/0 hàng', self.markdown(self.convert(self.source('.json', '[]'))))

    def test_cache_sha_hit_change_and_force(self):
        source = self.source('.csv', 'ID\nR1\n')
        first = self.convert(source)
        sha = hashlib.sha256(source.read_bytes()).hexdigest()
        self.assertIn(sha, self.markdown(first))
        self.assertTrue(Path(first['output']).name.endswith(sha[:8] + '.md'))
        with patch.object(bridge, 'native_markdown', side_effect=AssertionError('redundant conversion')):
            self.assertTrue(self.convert(source)['cached'])
        self.assertFalse(self.convert(source, force=True)['cached'])
        source.write_text('ID\nR2\n')
        changed = self.convert(source)
        self.assertFalse(changed['cached'])
        self.assertNotEqual(changed['output'], first['output'])

    def test_options_invalidate_cache_and_bad_header_regenerates(self):
        source = self.source('.csv', 'ID\n1\n2\n3\n')
        first = self.convert(source, max_rows=1)
        self.assertIn('1/3 hàng', self.markdown(first))
        second = self.convert(source, max_rows=2)
        self.assertFalse(second['cached'])
        self.assertIn('2/3 hàng', self.markdown(second))
        Path(second['output']).write_text('wrong header')
        self.assertFalse(self.convert(source, max_rows=2)['cached'])

    def test_same_bytes_different_formats_do_not_reuse_conversion(self):
        first = self.convert(self.source('.csv', '[]'))
        second = self.convert(self.source('.json', '[]'))
        self.assertEqual(first['output'], second['output'])
        self.assertFalse(second['cached'])
        self.assertIn('0/0 hàng', self.markdown(second))

    def test_invalid_cache_metadata_regenerates(self):
        source = self.source('.csv', 'id\n1')
        first = self.convert(source)
        output = Path(first['output'])
        valid = output.read_text()
        for data in [b'\xff', valid.replace('warnings=[]', 'warnings=bad').encode(),
                     valid.replace('warnings=[]', 'warnings={}').encode()]:
            output.write_bytes(data)
            self.assertFalse(self.convert(source)['cached'])

    def test_direct_cli_malformed_office_is_json_error(self):
        source = self.source('.docx', b'broken archive')
        result = subprocess.run([sys.executable, str(PACK / 'to_markdown.py'), str(source), '--stdlib-only'],
                                cwd=self.root, capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)['status'], 'error')
        self.assertNotIn('Traceback', result.stderr)

    def test_markitdown_tier_and_subprocess_contract(self):
        source = self.source('.docx', b'not OOXML; mocked external converter')
        process = subprocess.CompletedProcess([], 0, '# Converted\nNội dung', '')
        with patch.object(bridge, 'markitdown_command', return_value=[sys.executable, '-m', 'markitdown']), \
                patch.object(bridge.subprocess, 'run', return_value=process) as run:
            result = bridge.convert(source, self.cache)
            self.assertEqual(result['converter'], 'markitdown')
            self.assertIn('Nội dung', self.markdown(result))
            args, kwargs = run.call_args
            self.assertEqual(args[0], [sys.executable, '-m', 'markitdown', str(source)])
            self.assertEqual(kwargs['timeout'], 60)
            self.assertEqual(kwargs['encoding'], 'utf-8')
            self.assertEqual(kwargs['env']['PYTHONDONTWRITEBYTECODE'], '1')
            self.assertFalse(kwargs.get('shell', False))
        with patch.object(bridge, 'markitdown_command', side_effect=AssertionError('cache must precede detection')):
            self.assertTrue(bridge.convert(source, self.cache)['cached'])

    def test_external_converter_auxiliary_files_stay_temporary(self):
        source = self.source('.csv', 'id\n1')
        code = 'from pathlib import Path; Path("auxiliary.ses").write_text("temporary"); print("# Converted")'
        with patch.object(bridge, 'markitdown_command', return_value=[sys.executable, '-c', code]):
            result = bridge.convert(source, self.cache)
        self.assertEqual(result['converter'], 'markitdown')
        self.assertIn('# Converted', self.markdown(result))
        self.assertFalse((Path.cwd() / 'auxiliary.ses').exists())
        self.assertFalse((self.root / 'auxiliary.ses').exists())
        self.assertFalse((self.cache / 'auxiliary.ses').exists())

    def test_detection_cli_module_and_absence(self):
        with patch.object(bridge.shutil, 'which', return_value='/synthetic/markitdown'):
            self.assertEqual(bridge.markitdown_command(), ['/synthetic/markitdown'])
        for spec, expected in [(object(), [sys.executable, '-m', 'markitdown']), (None, None)]:
            with patch.object(bridge.shutil, 'which', return_value=None), patch.object(bridge.importlib.util, 'find_spec', return_value=spec):
                self.assertEqual(bridge.markitdown_command(), expected)

    def test_markitdown_failure_empty_and_timeout_fall_back(self):
        source = self.source('.csv', 'ID\nR1\n')
        for response in [subprocess.CompletedProcess([], 1, '', 'failure'), subprocess.CompletedProcess([], 0, ' ', ''),
                         subprocess.TimeoutExpired('markitdown', 60), OSError('missing')]:
            with self.subTest(response=type(response).__name__), patch.object(bridge, 'markitdown_command', return_value=['markitdown']):
                kwargs = {'side_effect': response} if isinstance(response, Exception) else {'return_value': response}
                with patch.object(bridge.subprocess, 'run', **kwargs):
                    result = bridge.convert(source, self.cache, force=True)
                self.assertEqual(result['converter'], 'stdlib')
                self.assertTrue(result['warnings'])

    def test_stdlib_only_skips_external_detection(self):
        with patch.object(bridge, 'markitdown_command', side_effect=AssertionError('external detected')):
            self.assertEqual(self.convert(self.source('.csv', 'id\n1'))['converter'], 'stdlib')

    def test_pdf_missing_converter_and_legacy_extensions(self):
        for suffix in bridge.EXTENDED:
            source = self.source(suffix, b'dummy')
            with patch.object(bridge, 'markitdown_command', return_value=None), patch.object(bridge.shutil, 'which', return_value=None):
                with self.assertRaises(bridge.MissingConverter) as error:
                    bridge.convert(source, self.cache)
                self.assertIn(bridge.INSTALL, str(error.exception))
                self.assertIn(bridge.UPSTREAM, str(error.exception))

    def test_pdftotext_fallback(self):
        source = self.source('.pdf', b'dummy PDF')
        with patch.object(bridge, 'markitdown_command', return_value=None), patch.object(bridge.shutil, 'which', return_value='/synthetic/pdftotext'), \
                patch.object(bridge.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, 'PDF text', '')):
            result = bridge.convert(source, self.cache)
        self.assertIn('PDF text', self.markdown(result))
        self.assertIn('pdftotext', result['warnings'][0])

    def test_path_sanitization_and_output_symlink_block(self):
        source = self.root / '.. strange name.csv'
        source.write_text('id\n1')
        first = self.convert(source)
        output = Path(first['output'])
        self.assertEqual(output.parent, self.cache.resolve())
        target = self.root / 'outside.md'
        target.write_text('preserve')
        output.unlink()
        output.symlink_to(target)
        with self.assertRaises(ValueError):
            self.convert(source, force=True)
        self.assertEqual(target.read_text(), 'preserve')

    def test_invalid_limit_extension_and_missing_file(self):
        source = self.source('.csv', 'id\n1')
        for limit in [0, -1, 10001, True]:
            with self.assertRaises(ValueError):
                self.convert(source, max_rows=limit)
        with self.assertRaises(ValueError):
            self.convert(self.source('.bin', b'abc'))
        with self.assertRaises(OSError):
            self.convert(self.root / 'absent.docx')

    def test_cli_receipts_default_cache_and_missing_converter(self):
        source = self.source('.csv', 'ID\n1')
        command = [sys.executable, str(PACK / 'office_docs.py'), 'to-md', str(source), '--stdlib-only']
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='', PYTHONIOENCODING='cp1252')
        result = subprocess.run(command, cwd=self.root, env=env, capture_output=True)
        receipt = json.loads(result.stdout.decode('utf-8'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(receipt['output']).parent, self.root / '.ba-os/converted')
        result = subprocess.run(command, cwd=self.root, env=env, capture_output=True)
        self.assertTrue(json.loads(result.stdout.decode('utf-8'))['cached'])
        source = self.source('.pdf', b'dummy')
        result = subprocess.run([sys.executable, str(PACK / 'office_docs.py'), 'to-md', str(source), '--stdlib-only'],
                                cwd=self.root, capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)['status'], 'missing_converter')
        self.assertIn(bridge.INSTALL, json.loads(result.stdout)['message'])


class GuardTests(unittest.TestCase):
    def test_allow_tools_and_safe_files(self):
        for event in [{'tool_name': 'Bash', 'tool_input': {'file_path': 'x.pdf'}}, {}, None] + [
            {'tool_name': 'Read', 'tool_input': {'file_path': 'x' + ext}}
            for ext in ['.md', '.txt', '.py', '.json', '.toml', '.sql', '.sh', '.png', '.jpg', '.webp', '.gif', '.csv']]:
            self.assertIsNone(guard.decision(event))

    def test_deny_all_document_extensions_and_receipt(self):
        for suffix in guard.BLOCKED:
            result = guard.decision({'tool_name': 'Read', 'tool_input': {'file_path': 'Tài liệu' + suffix.upper()}})
            hook = result['hookSpecificOutput']
            self.assertEqual(hook['hookEventName'], 'PreToolUse')
            self.assertEqual(hook['permissionDecision'], 'deny')
            for token in ['office_docs.py to-md', './.ba-os/converted/', 'raw binary/HTML source']:
                self.assertIn(token, hook['permissionDecisionReason'])

    def test_hook_cli_without_bytecode_and_invalid_input(self):
        command = [sys.executable, str(PACK / 'pre_read_guard.py')]
        for suffix in ['.md', '.pdf']:
            result = subprocess.run(command, input=json.dumps({'tool_name': 'Read', 'tool_input': {'file_path': 'x' + suffix}}),
                                    capture_output=True, encoding='utf-8', env=dict(os.environ, PYTHONDONTWRITEBYTECODE=''))
            self.assertEqual(result.returncode, 0)
            self.assertEqual(bool(result.stdout), suffix == '.pdf')
        result = subprocess.run(command, input='{', capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')

    def test_hook_advice_quotes_shell_metacharacters(self):
        import shlex
        path = 'report $(touch injected);`command` file.pdf'
        result = guard.decision({'tool_name': 'Read', 'tool_input': {'file_path': path}})
        reason = result['hookSpecificOutput']['permissionDecisionReason']
        self.assertIn('to-md ' + shlex.quote(path) + ' trước', reason)

# SPDX-License-Identifier: MIT
"""OpenAPI, Mermaid và XSS: ca hợp lệ và ca bị từ chối đều có fixture."""
import copy
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from tests.helpers import ROOT

PACK = ROOT / 'packs/tools/spec-validators'
sys.path.insert(0, str(PACK))
from openapi_tools import validate_openapi, extract_field_map, load_openapi, pointer
from mermaid_tools import validate_mermaid, diagram_html, lint_diagram, render_svg, CSP
from wireframe import build_wireframe, validate_wireframe


class HTMLInventory(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.tags = []
        self.data = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.data.append(data)


class SpecValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def source(self, name, value):
        path = self.root / name
        path.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), encoding='utf-8')
        return path

    def document(self):
        return {'openapi': '3.1.0', 'info': {'title': 'Đơn hàng', 'version': '1'}, 'paths': {
            '/orders/{id}': {'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'string'}}],
                             'get': {'summary': 'Đọc đơn', 'responses': {
                                 '200': {'description': 'Thành công', 'content': {'application/json': {'schema': {'$ref': '#/components/schemas/Order'}}}},
                                 '404': {'description': 'Không tìm thấy'}}}}},
                'components': {'schemas': {'Order': {'type': 'object', 'required': ['id'], 'properties': {
                    'id': {'type': 'string', 'pattern': '^ORD-[0-9]+$'}, 'amount': {'type': 'number', 'minimum': 0},
                    'lines': {'type': 'array', 'minItems': 1, 'items': {'type': 'object', 'properties': {'sku': {'type': 'string'}}}}}}}}}

    def wireframe(self):
        return {'title': 'Đơn hàng', 'screens': [{'id': 'orders', 'title': 'Danh sách', 'components': [
            {'type': 'nav', 'items': [{'label': 'Chi tiết', 'screen': 'detail'}]},
            {'type': 'kpi', 'items': [{'label': 'Tổng đơn', 'value': '12'}]},
            {'type': 'filter', 'fields': [{'name': 'search', 'label': 'Tìm kiếm', 'placeholder': 'Nhập mã'}]},
            {'type': 'table', 'headers': ['Mã', 'Giá trị'], 'rows': [['ORD-01', 'Đã duyệt'], ['ORD-02', 42]]},
            {'type': 'badge', 'label': 'Hoàn thành', 'status': 'success'},
            {'type': 'modal', 'title': 'Chi tiết', 'body': 'Dữ liệu mẫu', 'button_label': 'Mở'}]},
            {'id': 'detail', 'title': 'Chi tiết', 'components': [{'type': 'form', 'fields': [
                {'name': 'name', 'label': 'Họ tên', 'required': True},
                {'name': 'email', 'label': 'Email', 'type': 'email', 'required': True},
                {'name': 'state', 'label': 'Trạng thái', 'type': 'select', 'options': ['Mở', 'Đóng']}]}]}]}

    def cli(self, *args):
        result = subprocess.run([sys.executable, str(PACK / 'spec_validators.py'), *map(str, args)], capture_output=True,
                                env=dict(os.environ, PYTHONIOENCODING='cp1252', PYTHONDONTWRITEBYTECODE=''))
        return result, json.loads(result.stdout.decode('utf-8'))

    def test_openapi_valid_30_31_and_webhooks_only(self):
        for version in ('3.0.4', '3.1.0'):
            document = self.document()
            document['openapi'] = version
            self.assertEqual(validate_openapi(document)['status'], 'valid')
        document = self.document()
        document['webhooks'] = {'orderCreated': {'post': {'summary': 'Nhận đơn', 'responses': {'200': {'description': 'OK'}, '400': {'description': 'Lỗi'}}}}}
        del document['paths']
        self.assertEqual(validate_openapi(document)['status'], 'valid')
        document['openapi'] = '3.0.0'
        self.assertEqual(validate_openapi(document)['status'], 'invalid')

    def test_openapi_root_shape_version_and_method(self):
        self.assertEqual(validate_openapi([])['status'], 'invalid')
        for patch in ({'openapi': '2.0'}, {'info': {'title': 'x'}}, {'paths': []}):
            document = self.document()
            document.update(patch)
            self.assertEqual(validate_openapi(document)['status'], 'invalid')
        document = self.document()
        document['paths']['/orders/{id}']['GET'] = {}
        self.assertTrue(any('method' in e for e in validate_openapi(document)['errors']))

    def test_openapi_responses_and_missing_summary_are_warnings(self):
        document = self.document()
        op = document['paths']['/orders/{id}']['get']
        del op['summary']
        del op['responses']['404']
        result = validate_openapi(document)
        self.assertEqual(result['status'], 'valid')
        self.assertTrue(any('summary' in w for w in result['warnings']))
        self.assertTrue(any('4xx/5xx' in w for w in result['warnings']))
        for responses in (None, {}, [], {'700': {}}):
            op['responses'] = responses
            self.assertEqual(validate_openapi(document)['status'], 'invalid')

    def test_openapi_path_parameters_path_scope_and_ref(self):
        document = self.document()
        path = document['paths']['/orders/{id}']
        path['parameters'] = []
        self.assertTrue(any('pathParam' in e for e in validate_openapi(document)['errors']))
        document['components']['parameters'] = {'id': {'name': 'id', 'in': 'path', 'required': True}}
        path['get']['parameters'] = [{'$ref': '#/components/parameters/id'}]
        self.assertEqual(validate_openapi(document)['status'], 'valid')
        document['components']['parameters']['id']['required'] = False
        self.assertEqual(validate_openapi(document)['status'], 'invalid')

    def test_openapi_internal_ref_missing_cycle_external_and_depth(self):
        document = self.document()
        schema = document['components']['schemas']['Order']
        schema['properties']['x'] = {'$ref': '#/components/schemas/Absent'}
        self.assertTrue(any('không tồn tại' in e for e in validate_openapi(document)['errors']))
        schema['properties']['x'] = {'$ref': '#/components/schemas/Order'}
        self.assertTrue(any('cycle' in e for e in validate_openapi(document)['errors']))
        schema['properties']['x'] = {'$ref': 'https://example.invalid/schema.json'}
        result = validate_openapi(document)
        self.assertEqual(result['status'], 'unsupported')
        self.assertTrue(any('External' in w for w in result['warnings']))
        schemas = document['components']['schemas']
        schema['properties']['x'] = {'$ref': '#/components/schemas/N0'}
        for i in range(18):
            schemas['N' + str(i)] = {'$ref': '#/components/schemas/N' + str(i + 1)} if i < 17 else {'type': 'string'}
        self.assertTrue(any('16' in e for e in validate_openapi(document)['errors']))

    def test_ref_pointer_escaping_and_arrays(self):
        document = {'a/b': {'~id': [{'type': 'string'}]}}
        self.assertEqual(pointer(document, '#/a~1b/~0id/0'), {'type': 'string'})
        for ref in ('#/a~1b/~0id/4', '#/a~1b/~0id/-1', '#/absent', 'other.json'):
            with self.assertRaises(ValueError):
                pointer(document, ref)

    def test_json_only_yaml_and_malformed_unsupported(self):
        for name, text in [('api.yaml', '{}'), ('api.yml', 'openapi: 3.1.0'), ('api.json', 'openapi: 3.1.0')]:
            path = self.source(name, text)
            document, result = load_openapi(path)
            self.assertIsNone(document)
            self.assertEqual(result['status'], 'unsupported')
            self.assertIn('JSON', result['message'])
            process, receipt = self.cli('validate-openapi', path)
            self.assertEqual(process.returncode, 0)
            self.assertEqual(receipt['status'], 'unsupported')

    def test_field_map_required_constraints_array_no_invented_ui_db(self):
        document = self.document()
        result = extract_field_map(document)
        self.assertEqual(result['status'], 'ok')
        sheet = result['sheets'][0]
        records = [dict(zip(sheet['headers'], row)) for row in sheet['rows']]
        identifier = next(r for r in records if r['Field'] == 'id' and r['Direction'].startswith('response:'))
        self.assertTrue(identifier['Required'])
        self.assertIn('pattern', identifier['Constraints'])
        self.assertTrue(any(r['Field'] == 'lines[].sku' for r in records))
        self.assertTrue(all(r['UI Field'] == r['DB Column'] == 'TBD' for r in records))
        self.assertTrue(any(r['Field'] == 'amount' and 'minimum' in r['Constraints'] for r in records))

    def test_field_map_request_body_and_composition(self):
        document = self.document()
        document['paths']['/orders/{id}']['post'] = {'summary': 'Tạo', 'responses': {'201': {'description': 'OK'}, '400': {'description': 'Lỗi'}},
            'requestBody': {'required': True, 'content': {'application/json': {'schema': {'allOf': [
                {'type': 'object', 'required': ['name'], 'properties': {'name': {'type': 'string', 'maxLength': 50}}},
                {'type': 'object', 'properties': {'count': {'type': 'integer', 'minimum': 1}}}]}}}}}
        result = extract_field_map(document)
        self.assertTrue(any(r[1] == 'POST' and r[4] == 'name' and r[6] is True for r in result['sheets'][0]['rows']))
        self.assertTrue(any(r[4] == 'count' for r in result['sheets'][0]['rows']))

    def test_field_map_invalid_input_does_not_emit_table(self):
        document = self.document()
        document['openapi'] = '2.0'
        result = extract_field_map(document)
        self.assertEqual(result['status'], 'invalid')
        self.assertNotIn('sheets', result)

    def test_mermaid_all_headers_multiple_fences_and_empty(self):
        for source in ['flowchart TD\nA[Đầu] --> B[Cuối]', 'graph LR\nA --> B', 'sequenceDiagram\nA->>B: Xin chào',
                       'erDiagram\nORDER ||--o{ LINE : has', 'stateDiagram-v2\n[*] --> Ready', 'stateDiagram\n[*] --> Ready']:
            # ER cardinality dùng brace làm ký hiệu; lint bracket chỉ áp dụng label đối với ER.
            if source.startswith('erDiagram'):
                source = 'erDiagram\nORDER {\n string id\n}'
            self.assertFalse(lint_diagram(source), source)
        path = self.source('multi.md', '# Sơ đồ\n```mermaid\nflowchart TD\nA --> B\n```\n```mermaid\nsequenceDiagram\nA->>B: Đọc\n```\n')
        self.assertEqual(len(validate_mermaid(path)['diagrams']), 2)
        self.assertEqual(validate_mermaid(path)['status'], 'valid')
        self.assertEqual(validate_mermaid(self.source('empty.md', '# Không có block'))['status'], 'invalid')
        self.assertTrue(lint_diagram(''))

    def test_mermaid_bad_header_quotes_brackets_and_special_label(self):
        for source in ['pie\nA: 1', 'flowchart TD\nA[Open', 'flowchart TD\nA["Unclosed]',
                       'flowchart TD\nA[Click (now)]', 'flowchart TD\nA[<img>]']:
            self.assertTrue(lint_diagram(source), source)
        self.assertFalse(lint_diagram('flowchart TD\nA["Click (now)"] --> B["Đóng & giữ"]'))

    def test_svg_dag_td_lr_and_escaped_text(self):
        for direction in ('TD', 'LR'):
            source = f'flowchart {direction}\nA["<img onerror=alert(1)>"] --> B["Đóng & giữ"]\nB --> C'
            svg = render_svg(source)
            self.assertIsNotNone(svg)
            self.assertIn('&lt;img', svg)
            self.assertNotIn('<img', svg)
            self.assertEqual(svg.count('<rect'), 3)
        for source in ['flowchart TD\nA --> B\nB --> A', 'flowchart TD\nsubgraph S\nA-->B\nend',
                       'flowchart TD\nA --> B\nclick A "https://example.invalid"',
                       'sequenceDiagram\nA->>B: Hi', 'flowchart TD\n' + '\n'.join('N' + str(i) for i in range(31))]:
            self.assertIsNone(render_svg(source), source)

    def test_diagram_html_offline_fallback_csp_copy_download(self):
        path = self.source('source.mmd', 'flowchart TD\nA["Đầu"] --> B["Cuối"]')
        output, lint = diagram_html(path)
        inventory = HTMLInventory(output)
        self.assertIn('Offline Diagram Preview', output)
        self.assertIn('Download SVG', output)
        self.assertIn('Copy', output)
        self.assertTrue(any(t == 'svg' for t, a in inventory.tags))
        self.assertFalse(any(t == 'script' and 'src' in a for t, a in inventory.tags))
        self.assertTrue(any(t == 'meta' and a.get('content') == CSP for t, a in inventory.tags))
        for source in ['sequenceDiagram\nA->>B: Đọc', 'erDiagram\nORDER {}', 'stateDiagram-v2\n[*] --> Ready', 'flowchart TD\nA-->B\nB-->A']:
            output, lint = diagram_html(self.source('source.mmd', source))
            self.assertNotIn('Download SVG', output)
            self.assertIn('Copy', output)
            self.assertNotIn('<svg', output)

    def test_diagram_html_source_script_injection_is_escaped(self):
        path = self.source('source.mmd', 'flowchart TD\nA["</script><img src=x onerror=alert(1)>"] --> B')
        output, lint = diagram_html(path)
        inventory = HTMLInventory(output)
        self.assertEqual(sum(t == 'script' for t, a in inventory.tags), 1)
        self.assertFalse(any(t == 'img' for t, a in inventory.tags))
        self.assertIn('&lt;/script&gt;', output)

    def test_wireframe_all_components_csp_native_dom_form_checks(self):
        spec = self.wireframe()
        output = build_wireframe(spec)
        inventory = HTMLInventory(output)
        self.assertIn('Interactive Wireframe Prototype — Sample Data', output)
        self.assertIn('document.createElement', output)
        self.assertIn('.textContent', output)
        self.assertIn('reportValidity', output)
        self.assertNotIn('innerHTML', output)
        self.assertTrue(any(t == 'meta' and a.get('content') == CSP for t, a in inventory.tags))
        self.assertFalse(any(t in {'iframe', 'object', 'embed', 'img'} or t == 'script' and 'src' in a for t, a in inventory.tags))
        self.assertLessEqual(len(output.encode('utf-8')), 200 * 1024)

    def test_wireframe_script_terminator_and_attribute_injection_roundtrip(self):
        payload = '</script><img src=x onerror="alert(1)"><svg onload=alert(1)> & Đ'
        spec = self.wireframe()
        spec['title'] = payload
        spec['screens'][0]['components'][3]['rows'][0][0] = payload
        output = build_wireframe(spec)
        inventory = HTMLInventory(output)
        self.assertFalse(any(t in {'img', 'svg'} for t, a in inventory.tags))
        self.assertEqual(sum(t == 'script' for t, a in inventory.tags), 2)
        embedded = re.search(r'<script id="wireframe-data" type="application/json">(.*?)</script>', output, re.S)[1]
        self.assertNotIn('</', embedded)
        self.assertEqual(json.loads(embedded)['title'], payload)
        self.assertIn(html.escape(payload, quote=True), output)

    def test_wireframe_reject_dangerous_schemes_everywhere(self):
        for value in ['javascript:alert(1)', 'JaVaScRiPt:alert(1)', 'data:text/html,x', 'vbscript:msgbox(1)', 'java\nscript:alert(1)']:
            spec = self.wireframe()
            spec['screens'][0]['components'][3]['rows'][0][0] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'scheme'):
                build_wireframe(spec)

    def test_wireframe_strict_schema_names_components_and_table_cap(self):
        invalid = []
        spec = self.wireframe(); spec['extra'] = True; invalid.append(spec)
        spec = self.wireframe(); spec['screens'][0]['components'][0]['href'] = 'x'; invalid.append(spec)
        spec = self.wireframe(); spec['screens'][0]['components'][0]['items'][0]['screen'] = 'absent'; invalid.append(spec)
        spec = self.wireframe(); spec['screens'][1]['id'] = 'orders'; invalid.append(spec)
        spec = self.wireframe(); spec['screens'][0]['components'].append({'type': 'raw-html', 'html': 'x'}); invalid.append(spec)
        spec = self.wireframe(); spec['screens'][0]['components'][3]['rows'] = [['x', 'y']] * 51; invalid.append(spec)
        spec = self.wireframe(); spec['screens'][0]['components'][3]['rows'] = [['x']]; invalid.append(spec)
        spec = self.wireframe(); spec['screens'][1]['components'][0]['fields'][0]['required'] = 'true'; invalid.append(spec)
        spec = self.wireframe(); spec['screens'] = [{'id': 's' + str(i), 'title': 'x', 'components': []} for i in range(9)]; invalid.append(spec)
        for spec in invalid:
            with self.assertRaises(ValueError):
                build_wireframe(spec)

    def test_wireframe_output_size_cap(self):
        spec = self.wireframe()
        spec['screens'][0]['components'][3]['rows'] = [['x' * 8000, 'y' * 8000]] * 50
        with self.assertRaisesRegex(ValueError, '200 KB'):
            build_wireframe(spec)

    def test_cli_openapi_field_mapping_utf8_and_no_bytecode_without_B(self):
        source = self.source('api.json', self.document())
        result, receipt = self.cli('validate-openapi', source)
        self.assertEqual(result.returncode, 0, receipt)
        output = self.root / 'Đặc tả.json'
        result, receipt = self.cli('extract-field-map', source, '--output', output)
        self.assertEqual(result.returncode, 0, receipt)
        spec = json.loads(output.read_text(encoding='utf-8'))
        self.assertIn('TBD', str(spec))
        before = output.read_bytes()
        result, receipt = self.cli('extract-field-map', source, '--output', output)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(output.read_bytes(), before)
        self.assertFalse(list(PACK.rglob('__pycache__')))

    def test_cli_diagram_and_wireframe_atomic_overwrite_and_invalid_input(self):
        for command, name, spec in [('diagram-html', 'diagram.mmd', 'flowchart TD\nA --> B'), ('build-wireframe', 'wireframe.json', self.wireframe())]:
            source = self.source(name, spec)
            output = self.root / (name + '.html')
            result, receipt = self.cli(command, '--input', source, '--output', output)
            self.assertEqual(result.returncode, 0, receipt)
            first = output.read_bytes()
            result, receipt = self.cli(command, '--input', source, '--output', output)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(first, output.read_bytes())
            result, receipt = self.cli(command, '--input', source, '--output', output, '--force')
            self.assertEqual(result.returncode, 0, receipt)
            self.assertFalse(list(self.root.glob('.spec-*')))
        source = self.source('invalid.json', {'screens': []})
        output = self.root / 'invalid.html'
        result, receipt = self.cli('build-wireframe', '--input', source, '--output', output)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(output.exists())

    def test_openapi_bad_path_object_and_operation_parameter_override(self):
        document = self.document()
        document['paths']['/bad'] = []
        self.assertEqual(validate_openapi(document)['status'], 'invalid')
        del document['paths']['/bad']
        item = document['paths']['/orders/{id}']
        item['parameters'][0]['required'] = False
        item['get']['parameters'] = [{'in': 'path', 'name': 'id', 'required': True}]
        self.assertEqual(validate_openapi(document)['status'], 'valid')

    def test_mermaid_er_cardinalities_and_apostrophe_text(self):
        self.assertFalse(lint_diagram('erDiagram\nORDER ||--o{ LINE : has'))
        self.assertFalse(lint_diagram("sequenceDiagram\nA->>B: It's ready"))

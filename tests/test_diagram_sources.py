# SPDX-License-Identifier: MIT
"""Kiểm tra trích Mermaid và biên đầu vào HTML/DOCX bằng fixture sinh tại chỗ."""
import html
import json
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tests.helpers import ROOT

PACK = ROOT / 'packs/tools/spec-validators'
if str(PACK) not in sys.path:
    sys.path.insert(0, str(PACK))

from diagram_checker import check_diagram
from mermaid_parser import extract_diagrams, parse_diagram, _parse_fc_arrow
from mermaid_sources import MAX_DOCUMENT_XML_BYTES, MAX_DOCX_BYTES, MAX_ZIP_ENTRIES
from mermaid_tools import diagram_html

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
MC = 'http://schemas.openxmlformats.org/markup-compatibility/2006'


def paragraph(text):
    return '<w:p><w:r><w:t>' + html.escape(text) + '</w:t></w:r></w:p>'


class DiagramSourcesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.req = self.write('requirements.json', json.dumps({
            'scope': ['step'], 'requirements': [
                {'id': 'R1', 'kind': 'step', 'name': 'Duyệt', 'terminal': True, 'quote': 'Duyệt'}]}))

    def write(self, name, content):
        path = self.root / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding='utf-8')
        return path

    def docx(self, body='', name='sample.docx', raw=None, entries=None, compression=zipfile.ZIP_DEFLATED):
        path = self.root / name
        with zipfile.ZipFile(path, 'w', compression) as archive:
            archive.writestr('word/document.xml', raw if raw is not None else (
                f'<w:document xmlns:w="{W}" xmlns:mc="{MC}"><w:body>{body}</w:body></w:document>'))
            for key, value in (entries or {}).items():
                archive.writestr(key, value)
        return path

    def cli(self, path):
        proc = subprocess.run([sys.executable, '-B', str(PACK / 'spec_validators.py'),
                               'check-diagram', '--input', str(path), '--requirements', str(self.req)],
                              capture_output=True, text=True, encoding='utf-8', timeout=10)
        self.assertNotIn('Traceback', proc.stdout + proc.stderr)
        self.assertEqual(proc.stderr, '')
        return proc.returncode, json.loads(proc.stdout)

    def test_html_classes_entities_breaks_and_order(self):
        source = ('<!-- <pre class="mermaid">graph TD</pre> -->\n'
                  '<pre><code class="highlight language-mermaid">graph TD\n'
                  'A[&quot;Duyệt &amp; kiểm&lt;br/&gt;lại&quot;]--&gt;B</code></pre>\n'
                  '<div class="other mermaid">sequenceDiagram\nA-&gt;&gt;B: Gửi</div>\n'
                  '<code class="lang-mermaid">stateDiagram-v2\n[*] --&gt; A</code>\n'
                  '<aside class="mermaid">graph TD\nA["Đầu<br>cuối"]</aside>')
        diagrams = extract_diagrams(self.write('sources.HTML', source))
        self.assertEqual([d.index for d in diagrams], [1, 2, 3, 4])
        self.assertEqual(diagrams[0].start_line, 2)
        self.assertEqual(diagrams[0].lines[-1][0], 3)
        self.assertEqual(parse_diagram(diagrams[0]).nodes['A'].label, 'Duyệt & kiểm<br/>lại')
        self.assertEqual(parse_diagram(diagrams[3]).nodes['A'].label, 'Đầu<br>cuối')
        self.assertTrue(all(parse_diagram(d).supported for d in diagrams))

    def test_html_ignored_and_plain_pre_fences(self):
        path = self.write('sources.htm', '''<template class="mermaid"><pre class="mermaid">graph TD</pre></template>
<script type="text/plain" class="mermaid">graph TD\nA</script>
<style>.mermaid {}</style>
<div class="mermaid">graph TD<svg><text>A</text></svg></div>
<pre>```mermaid\ngraph TD\nA[Duyệt]\n```</pre>
<pre>graph TD\nB</pre>''')
        diagrams = extract_diagrams(path)
        self.assertEqual(len(diagrams), 1)
        self.assertEqual(set(parse_diagram(diagrams[0]).nodes), {'A'})

    def test_html_pack_preview_roundtrip(self):
        md = self.write('sources.md', '```mermaid\ngraph TD\nA[Duyệt]-->B[Xong]\n```\n'
                        '```mermaid\nsequenceDiagram\nA->>B: Gửi\n```')
        preview, _ = diagram_html(md)
        diagrams = extract_diagrams(self.write('preview.html', preview))
        original = extract_diagrams(md)
        self.assertEqual([[text for _, text in d.lines] for d in diagrams],
                         [[text for _, text in d.lines] for d in original])

    def test_html_source_class_requires_header_or_pack_signature(self):
        path = self.write('unrelated.html', '<pre class="source">print(42)</pre>')
        self.assertEqual(extract_diagrams(path), [])
        self.assertEqual(check_diagram(path, self.req)['status'], 'invalid')
        path = self.write('header.html', '<pre class="source">\nflowchart TD\nA[Duyệt]</pre>')
        self.assertEqual(len(extract_diagrams(path)), 1)
        path = self.write('er.html', '<pre class="source">erDiagram\nA ||--o{ B : có</pre>')
        self.assertEqual(check_diagram(path, self.req)['status'], 'unsupported')
        # Preview của pack vẫn giữ sơ đồ sai header để báo unsupported và giữ số thứ tự.
        md = self.write('bad.md', '```mermaid\nnot-a-header\n```')
        preview, _ = diagram_html(md)
        result = check_diagram(self.write('preview.html', preview), self.req)
        self.assertEqual(result['status'], 'unsupported')
        # Các phần tử cùng dòng vẫn giữ đúng số thứ tự, kể cả nguồn sai header.
        md.write_text('```mermaid\nwrong\n```\n```mermaid\ngraph TD;A[Duyệt]\n```', encoding='utf-8')
        preview, _ = diagram_html(md)
        diagrams = extract_diagrams(self.write('preview.html', preview))
        self.assertEqual([parse_diagram(d).supported for d in diagrams], [False, True])
        lookalike = '<title>Offline Diagram Preview</title><h1>Offline Diagram Preview</h1>'
        self.assertEqual(extract_diagrams(self.write('unrelated.html', lookalike +
                         '<pre class="source">print(42)</pre>')), [])

    def test_docx_runs_tables_breaks_changes_and_fallback(self):
        body = (paragraph('Mở đầu') + paragraph('```mermaid') +
                '<w:p><w:r><w:t>gra</w:t></w:r><w:r><w:t>ph TD</w:t><w:br/>'
                '<w:t>A["Duyệt</w:t><w:noBreakHyphen/><w:t>lại"]</w:t><w:cr/>'
                '<w:t>A</w:t><w:tab/><w:t>--&gt; B</w:t></w:r>'
                '<w:del><w:r><w:delText>mã đã xóa</w:delText><w:t>sai</w:t></w:r></w:del>'
                '<w:ins><w:r><w:br/><w:t>B --&gt; C</w:t></w:r></w:ins></w:p>' +
                paragraph('```') + '<w:tbl><w:tr><w:tc>' + paragraph('sequenceDiagram') +
                paragraph('A->>B: Gửi') + '</w:tc></w:tr></w:tbl>' + paragraph('') +
                '<mc:AlternateContent><mc:Choice Requires="w">' + paragraph('graph LR;X-->Y') +
                '</mc:Choice><mc:Fallback>' + paragraph('graph LR;X-->Y') +
                '</mc:Fallback></mc:AlternateContent>')
        diagrams = extract_diagrams(self.docx(body))
        self.assertEqual([d.index for d in diagrams], [1, 2, 3])
        self.assertEqual(diagrams[0].lines[0], (3, 'graph TD'))
        self.assertEqual(diagrams[1].start_line, 5)
        self.assertTrue(all(parse_diagram(d).supported for d in diagrams))
        first = parse_diagram(diagrams[0])
        self.assertEqual(first.nodes['A'].label, 'Duyệt‑lại')
        self.assertEqual(set(first.nodes), {'A', 'B', 'C'})

    def test_docx_fallback_without_choice_and_non_mermaid_fences(self):
        body = (paragraph('```text') + paragraph('graph TD') + paragraph('A') + paragraph('```') +
                '<mc:AlternateContent><mc:Fallback>' + paragraph('graph TD;A[Duyệt]') +
                '</mc:Fallback></mc:AlternateContent>')
        self.assertEqual(len(extract_diagrams(self.docx(body))), 1)

    def test_docx_unfenced_endings_and_prose(self):
        body = ''.join(paragraph(t) for t in ['graph databases hỗ trợ tìm kiếm', 'graph TD',
                    'A[Duyệt]', 'Đây là phần giải thích tiếp theo.', 'A[Không lấy]',
                    'sequenceDiagram', 'A->>B: Gửi', '', 'stateDiagram-v2', '[*] --> A'])
        diagrams = extract_diagrams(self.docx(body))
        self.assertEqual(len(diagrams), 3)
        self.assertFalse(parse_diagram(diagrams[0]).supported)
        self.assertIn('Đoạn 5', diagrams[0].error_reason)
        self.assertEqual(len(diagrams[0].lines), 2)
        self.assertEqual([d.start_line for d in diagrams], [2, 6, 9])

    def test_docx_multiline_text_blocks_and_positions(self):
        body = ''.join(paragraph(t) for t in ['graph TD', 'A["Duyệt', 'lại"];B[Xong]',
                                              '', 'sequenceDiagram', 'Note over A,B',
                                              'Nội dung tự do', 'end note', 'A->>B: Gửi'])
        diagrams = extract_diagrams(self.docx(body))
        self.assertEqual(len(diagrams), 2)
        first = parse_diagram(diagrams[0])
        self.assertTrue(first.supported)
        self.assertEqual(first.nodes['B'].first_line, 3)
        self.assertTrue(parse_diagram(diagrams[1]).supported)
        single = self.docx(paragraph('graph TD') + paragraph('A["Duyệt\nlại"];B[Xong]'))
        first = parse_diagram(extract_diagrams(single)[0])
        self.assertEqual(first.nodes['B'].first_line, 2)

    def test_docx_xml_encoding_and_missing_document(self):
        xml = f'<w:document xmlns:w="{W}"><w:body>{paragraph("graph TD;A[Duyệt]")}</w:body></w:document>'
        path = self.docx(raw=('<?xml version="1.0" encoding="utf-16"?>' + xml).encode('utf-16'))
        self.assertEqual(check_diagram(path, self.req)['status'], 'ok')
        path = self.docx(raw=b'<w:document>\xff</w:document>')
        self.assertEqual(self.cli(path)[0], 1)
        path = self.root / 'missing.docx'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('other.xml', '<x/>')
        self.assertIn('thiếu word/document.xml', check_diagram(path, self.req)['message'])
        dtd = '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE x [<!ENTITY x "bad">]><x/>'
        self.assertIn('DTD/ENTITY', check_diagram(self.docx(raw=dtd.encode('utf-16')), self.req)['message'])

    def test_docx_blank_paragraphs_do_not_truncate_source(self):
        path = self.docx(''.join(paragraph(t) for t in
                         ['flowchart TD', 'A[X] --> B[Y]', '', '', 'B --> C[Z]']))
        raw, = extract_diagrams(path)
        parsed = parse_diagram(raw)
        self.assertTrue(parsed.supported)
        self.assertEqual(set(parsed.nodes), {'A', 'B', 'C'})
        self.assertEqual([(e.srcs, e.dsts, e.line) for e in parsed.edges],
                         [(('A',), ('B',), 2), (('B',), ('C',), 5)])
        result = check_diagram(path, self.req)
        self.assertFalse(any(f['code'] == 'dead_end' and f['text'] == 'Y'
                             for f in result['findings']), result)
        req = self.write('steps.json', json.dumps({'scope': ['step'], 'requirements': [
            {'id': text, 'kind': 'step', 'name': text, 'quote': text, 'terminal': text == 'Z'}
            for text in ['X', 'Y', 'Z']]}))
        self.assertEqual(check_diagram(path, req)['status'], 'ok')

    def test_docx_mermaid_after_prose_is_reported_before_next_boundary(self):
        for tail in ['B --> C[Z]', 'C[Z]', 'subgraph S', 'end', 'A->>B: Gửi']:
            with self.subTest(tail=tail):
                path = self.docx(''.join(paragraph(t) for t in
                                 ['flowchart TD', 'A[X] --> B[Y]',
                                  'Phần giải thích bằng văn xuôi.', '', tail,
                                  'graph TD;D[Duyệt]']))
                result = check_diagram(path, self.req)
                self.assertFalse(result['diagrams'][0]['supported'], result)
                self.assertTrue(result['diagrams'][1]['supported'], result)
                reason = next(i['reason'] for i in result['not_checked'] if i['what'] == 'diagram')
                self.assertIn('Đoạn 5', reason)
                self.assertIn('Mermaid', reason)
                self.assertFalse(any(f['diagram'] == 1 for f in result['findings']), result)

    def test_docx_word_symbols_are_preserved_and_named(self):
        for font, char in [('Wingdings', 'F0E0'), ('Symbol', 'F061')]:
            with self.subTest(font=font):
                path = self.docx(paragraph('flowchart TD') + '<w:p><w:r><w:t>A</w:t>' +
                                 f'<w:sym w:font="{font}" w:char="{char}"/>' +
                                 '<w:t>B</w:t></w:r></w:p>')
                raw, = extract_diagrams(path)
                self.assertIn('w:sym', str(raw.lines))
                result = check_diagram(path, self.req)
                self.assertEqual(result['status'], 'unsupported', result)
                reason = next(i['reason'] for i in result['not_checked'] if i['what'] == 'diagram')
                for expected in ['w:sym', font, char, 'Đoạn 2']:
                    self.assertIn(expected, reason)

    def test_docx_typography_inside_labels_matches_markdown(self):
        for text in ['Cấp 1 – trưởng phòng', 'Cấp 1 — trưởng phòng',
                     'Gửi “đơn” và ‘phiếu’', 'Gửi → duyệt ⇒ xong', '“đơn” và “phiếu”']:
            for source in [f'graph TD\nA[{text}] -->|{text}| B[Xong]',
                           f'graph TD\nA -- {text} --> B']:
                with self.subTest(source=source):
                    docx = self.docx(''.join(paragraph(t) for t in source.split('\n')))
                    md = self.write('labels.md', '```mermaid\n' + source + '\n```')
                    actual = parse_diagram(extract_diagrams(docx)[0])
                    expected = parse_diagram(extract_diagrams(md)[0])
                    self.assertTrue(actual.supported, actual.error_reason)
                    self.assertEqual([n.label for n in actual.nodes.values()],
                                     [n.label for n in expected.nodes.values()])
                    self.assertEqual([e.condition for e in actual.edges],
                                     [e.condition for e in expected.edges])

    def test_docx_quoted_text_and_free_text_typography_are_preserved(self):
        for source in ['graph TD\nA["Gửi “đơn” – (x) → y"]',
                       'sequenceDiagram\nA->>B: Gửi “đơn” – x → y',
                       'stateDiagram-v2\nA: Gửi “đơn” – x → y']:
            with self.subTest(source=source):
                path = self.docx(''.join(paragraph(t) for t in source.split('\n')))
                raw, = extract_diagrams(path)
                self.assertEqual('\n'.join(t for _, t in raw.lines), source)
                self.assertTrue(parse_diagram(raw).supported)

    def test_docx_restored_delimiters_in_fences_and_declarations(self):
        for source in ['%% Ghi chú\ngraph TD\nA[“Gửi (đơn)”] -->|“Duyệt”| B',
                       'graph TD %% Ghi chú\nA[“Gửi đơn”];B[Cấp 1 – trưởng phòng]',
                       'graph TD\nsubgraph “Phòng ban”\nA[“Gửi đơn”]\nend',
                       'stateDiagram-v2\nstate “Gửi đơn” as A',
                       'graph TD\nA -- “Duyệt” --> B']:
            with self.subTest(source=source):
                path = self.docx(paragraph('```mermaid') +
                                 ''.join(paragraph(t) for t in source.split('\n')) + paragraph('```'))
                result = check_diagram(path, self.req)
                self.assertTrue(result['diagrams'][0]['supported'], result)
                self.assertTrue(result.get('restorations'), result)

    def test_c07_flowchart_note_id_does_not_open_note_block(self):
        for header in ['flowchart TD', 'graph LR']:
            for node in ['note', 'note1']:
                with self.subTest(header=header, node=node):
                    lines = [header, f'{node}[Ghi chú] --> B[Duyệt]',
                             'Phần giải thích bằng văn xuôi.', 'sequenceDiagram', 'A->>B: Gửi']
                    raws = extract_diagrams(self.docx(''.join(map(paragraph, lines))))
                    self.assertEqual(len(raws), 2)
                    self.assertEqual(raws[0].lines, list(enumerate(lines[:2], 1)))
                    self.assertEqual(raws[1].start_line, 4)
                    self.assertTrue(all(parse_diagram(raw).supported for raw in raws))

    def test_c10_word_rectangle_slash_prefix_matches_parser(self):
        for label in ['/api/v1/duyet', '\\api\\duyet']:
            for closing in [']', '/]', '\\]']:
                with self.subTest(label=label, closing=closing):
                    node = f'A[{label}{closing}'
                    source = 'flowchart TD\n' + node + ' --> B[“Phê duyệt”]'
                    md = self.write('control.md', '```mermaid\n' + source.replace('“', '"').replace('”', '"') + '\n```')
                    expected = parse_diagram(extract_diagrams(md)[0])
                    self.assertTrue(expected.supported, expected.error_reason)
                    raw, = extract_diagrams(self.docx(''.join(map(paragraph, source.split('\n')))))
                    actual = parse_diagram(raw)
                    self.assertTrue(actual.supported, actual.error_reason)
                    self.assertEqual({key: node.label for key, node in actual.nodes.items()},
                                     {key: node.label for key, node in expected.nodes.items()})
                    self.assertEqual(raw.restorations, [{'paragraph': 2, 'original': '“Phê duyệt”',
                                                        'replacement': '"Phê duyệt"'}])

    def test_c12_word_note_end_whitespace_matches_parser(self):
        for kind in ['sequenceDiagram', 'stateDiagram-v2']:
            for end in ['end note', 'end  note', 'END\tNOTE']:
                with self.subTest(kind=kind, end=end):
                    lines = [kind, 'note right of A', 'Ghi chú “nội dung” – giữ nguyên', end,
                             'Phần giải thích bằng văn xuôi.', 'flowchart TD', 'C[Xong]']
                    raws = extract_diagrams(self.docx(''.join(map(paragraph, lines))))
                    self.assertEqual(len(raws), 2)
                    self.assertEqual(raws[0].lines, list(enumerate(lines[:4], 1)))
                    self.assertEqual(raws[1].start_line, 6)
                    self.assertTrue(all(parse_diagram(raw).supported for raw in raws))
                    # Phục hồi cũng phải thoát note trước khai báo state tiếp theo.
                    body = lines[:4] + (['state “Duyệt” as B'] if kind == 'stateDiagram-v2'
                                        else ['participant B as Người duyệt'])
                    raw, = extract_diagrams(self.docx(''.join(map(paragraph, body))))
                    self.assertTrue(parse_diagram(raw).supported, raw.error_reason)
                    if kind == 'stateDiagram-v2':
                        self.assertEqual(raw.restorations, [{'paragraph': 5, 'original': '“Duyệt”',
                                                            'replacement': '"Duyệt"'}])

    def test_c05_word_bare_headers_need_body_or_direction(self):
        for header in ['flowchart', 'graph']:
            with self.subTest(header=header):
                body = paragraph('Danh mục thuật ngữ.') + '<w:tbl><w:tr><w:tc>' + paragraph(header)
                body += paragraph('%% ghi chú') + paragraph('') + '</w:tc></w:tr></w:tbl>'
                body += paragraph('Phần giải thích bằng văn xuôi.')
                self.assertEqual(extract_diagrams(self.docx(body)), [])
                self.assertEqual(extract_diagrams(self.docx(paragraph(header))), [])
                # Nguồn bị loại không chiếm số thứ tự của sơ đồ tiếp theo.
                raw, = extract_diagrams(self.docx(paragraph(header) + paragraph('sequenceDiagram') +
                                                   paragraph('A->>B: Gửi')))
                self.assertEqual((raw.index, raw.start_line), (1, 2))
                self.assertTrue(parse_diagram(raw).supported, raw.error_reason)
                for lines in [[header, 'A[Xong]'], [header + ';A[Xong]'], [header + ' TD'],
                              ['```mermaid', header, '```']]:
                    raw, = extract_diagrams(self.docx(''.join(map(paragraph, lines))))
                    self.assertTrue(parse_diagram(raw).supported, raw.error_reason)

    def test_word_bare_header_with_later_source_is_reported(self):
        for header in ['graph', 'flowchart']:
            with self.subTest(header=header):
                raw, = extract_diagrams(self.docx(''.join(map(paragraph, [
                    header, 'Luồng duyệt hồ sơ', 'A[Nộp] --> B[Duyệt]', 'B --> C[Lưu]']))))
                self.assertEqual((raw.index, raw.start_line, raw.error_line), (1, 1, 3))
                self.assertIn('ranh giới nguồn mơ hồ', raw.error_reason)
                self.assertFalse(parse_diagram(raw).supported)
                first, second = extract_diagrams(self.docx(''.join(map(paragraph, [
                    header, 'Luồng duyệt hồ sơ', 'A[Nộp] --> B[Duyệt]', 'graph TD', 'C --> D']))))
                self.assertEqual((first.index, second.index, second.start_line), (1, 2, 4))
                self.assertTrue(parse_diagram(second).supported, second.error_reason)
                # Văn xuôi có mũi tên menu vẫn là văn xuôi.
                self.assertEqual(extract_diagrams(self.docx(''.join(map(paragraph, [
                    header, 'Thuật ngữ.', 'Menu → Báo cáo', 'Đơn hàng']))), ), [])

    def test_word_state_note_opener_with_comment_or_semicolon(self):
        for opener in ['note right of A', 'note right of A %% ghi chú', 'note right of A;',
                       'NOTE left of A ; %% ghi chú']:
            with self.subTest(opener=opener):
                lines = ['stateDiagram-v2', 'A --> B', opener, 'Nội dung văn xuôi',
                         'state "chưa đóng', '“trích dẫn” – chú thích', 'end note', 'B --> C']
                raw, = extract_diagrams(self.docx(''.join(map(paragraph, lines))))
                self.assertIsNone(raw.error_line, raw.error_reason)
                self.assertEqual([text for _, text in raw.lines], lines)
                parsed = parse_diagram(raw)
                self.assertTrue(parsed.supported, parsed.error_reason)
                self.assertEqual(len(parsed.edges), 2)

    def test_c16_word_curly_declarations_with_inline_comment(self):
        for lines in [['flowchart TD', 'subgraph “Phòng kế toán” %% ghi chú', 'A[Xong]', 'end'],
                      ['stateDiagram-v2', 'state “Phòng kế toán” as A %% ghi chú']]:
            with self.subTest(lines=lines):
                raw, = extract_diagrams(self.docx(''.join(map(paragraph, lines))))
                self.assertTrue(parse_diagram(raw).supported, raw.error_reason)
                self.assertEqual(raw.restorations, [{'paragraph': 2, 'original': '“Phòng kế toán”',
                                                    'replacement': '"Phòng kế toán"'}])
                self.assertTrue(raw.lines[1][1].endswith(' %% ghi chú'))

    def test_docx_unambiguous_delimiters_are_restored_and_reported(self):
        for dash in ['–', '—']:
            with self.subTest(dash=dash):
                path = self.docx(paragraph('flowchart TD') +
                                 paragraph(f'A[“Gửi đơn”] {dash}>|“Duyệt”| B[Xong]'))
                result = check_diagram(path, self.req)
                self.assertTrue(result['diagrams'][0]['supported'], result)
                restored = result.get('restorations', [])
                self.assertEqual(len(restored), 3, result)
                self.assertTrue(all(r['paragraph'] == 2 and r['diagram'] == 1 for r in restored))
                self.assertEqual({(r['original'], r['replacement']) for r in restored},
                                 {('“Gửi đơn”', '"Gửi đơn"'), (dash + '>', '-->'),
                                  ('“Duyệt”', '"Duyệt"')})
                parsed = parse_diagram(extract_diagrams(path)[0])
                self.assertEqual(parsed.nodes['A'].label, 'Gửi đơn')
                self.assertEqual(parsed.edges[0].condition, 'Duyệt')

    def test_docx_ambiguous_autocorrect_names_cause(self):
        for source, symbol in [('graph TD\nA[“Duyệt“]', '“'),
                               ('graph TD\nA[“Duyệt]', '“'),
                               ('graph TD\nA → B', '→'),
                               ('graph TD\nA – B', '–'),
                               ('sequenceDiagram\nA–>B: Gửi', '–')]:
            with self.subTest(source=source):
                result = check_diagram(self.docx(''.join(paragraph(t) for t in source.split('\n'))), self.req)
                self.assertEqual(result['status'], 'unsupported', result)
                reason = next(i['reason'] for i in result['not_checked'] if i['what'] == 'diagram')
                self.assertIn('Word autocorrect', reason)
                self.assertIn(f'U+{ord(symbol):04X}', reason)
                self.assertIn('Đoạn 2', reason)

    def test_docx_subgraph_dashes_cannot_hide_quote_restoration(self):
        self.assertIsNone(_parse_fc_arrow('-- Tiêu đề\nA[X] --> B', 0, True))
        source = 'flowchart TD\nsubgraph Quy trình -- Bản 1\nA[“Gửi đơn”] --> B[Duyệt đơn]\nend'
        path = self.docx(''.join(paragraph(t) for t in source.split('\n')))
        req = self.write('steps.json', json.dumps({'scope': ['step'], 'requirements': [
            {'id': str(i), 'kind': 'step', 'name': name, 'quote': name, 'terminal': i == 1}
            for i, name in enumerate(['Gửi đơn', 'Duyệt đơn'])]}))
        result = check_diagram(path, req)
        self.assertEqual(result['status'], 'ok', result)
        self.assertEqual(result['findings'], [])
        self.assertEqual(result['restorations'][0]['paragraph'], 3)
        self.assertEqual(parse_diagram(extract_diagrams(path)[0]).nodes['A'].label, 'Gửi đơn')

    def test_docx_punctuated_prose_ends_unfenced_source(self):
        for tail in [['Lưu ý: trưởng phòng duyệt trong 2 ngày.'],
                     ['Giải thích.', 'Áp dụng cho nhân viên (trừ thực tập sinh).'],
                     ['Lưu ý [nội bộ].'], ['Giải thích; áp dụng sau.'],
                     ['Áp dụng cho “nhân viên”.'], ['Áp dụng cho "nhân viên".']]:
            with self.subTest(tail=tail):
                source = ['flowchart TD', 'A[Gửi đơn] --> B[Duyệt đơn]']
                raw, = extract_diagrams(self.docx(''.join(paragraph(t) for t in source + tail)))
                self.assertEqual([t for _, t in raw.lines], source)
                self.assertTrue(parse_diagram(raw).supported, raw.error_reason)
                for broken in ['B --> C[Lưu', 'B --> C[Xong]']:
                    raw, = extract_diagrams(self.docx(''.join(paragraph(t) for t in source + tail + [broken])))
                    self.assertFalse(parse_diagram(raw).supported)
                    self.assertIn('ranh giới', raw.error_reason)
        raw, = extract_diagrams(self.docx(paragraph('flowchart TD') + paragraph('B --> C[Lưu')))
        self.assertFalse(parse_diagram(raw).supported)

    def test_docx_ordinary_document_text_after_source_is_not_mermaid(self):
        # Ô bảng, tên hàm và đường dẫn menu có ở hầu hết tài liệu Word thật.
        ordinary = ['STT', '1', 'BR-01', 'ma_don', 'A', 'getUser()', 'Khách(KH)', 'x>5',
                    'Menu → Báo cáo', 'Vào Menu -> Báo cáo', '9.1 Cấu hình (Quản trị → Hệ thống)',
                    'Có', 'note', 'style', 'Trạng thái: Đã duyệt', 'title', 'A gửi đơn → chờ duyệt', 'A (mới) gửi đơn', '⟦w:sym⟧', '-----']
        sources = {
            'flowchart': ['flowchart TD', 'A[Gửi đơn] --> B[Duyệt đơn]'],
            'state': ['stateDiagram-v2', '[*] --> Nhap', 'Nhap --> Xong: Khách(KH) gửi'],
            'sequence': ['sequenceDiagram', 'participant A', 'A->>B: Khách(KH) gửi'],
        }
        for name, source in sources.items():
            for text in ordinary:
                with self.subTest(kind=name, text=text):
                    raw, = extract_diagrams(self.docx(''.join(
                        paragraph(t) for t in source + ['Phần giải thích bằng văn xuôi.', text])))
                    self.assertEqual([t for _, t in raw.lines], source)
                    self.assertTrue(parse_diagram(raw).supported, raw.error_reason)
        resumed = {
            'flowchart': ['B --> C', 'C --- D', 'C ==> D', 'C –> D', 'B(Duyệt lại)', 'B → C',
                          'C{Đạt?}', 'C([Xong])', 'subgraph S', 'end', 'B & C'],
            'state': ['Xong --> [*]', '[*] --> X', 'Xong: Đã duyệt', 'Xong → Nhap', 'state X {', '}'],
            'sequence': ['B-->>A: Trả lời', 'C->>D: Gửi', 'B-xA: Hủy', 'participant C', 'actor C', 'end'],
        }
        for name, tails in resumed.items():
            for text in tails:
                with self.subTest(kind=name, text=text):
                    raw, = extract_diagrams(self.docx(''.join(
                        paragraph(t) for t in sources[name] + ['Phần giải thích bằng văn xuôi.', text])))
                    self.assertFalse(parse_diagram(raw).supported)
                    self.assertIn('ranh giới', raw.error_reason)

    def test_docx_supported_statement_forms_match_markdown(self):
        # Mỗi mẫu giữ nguyên vị trí văn bản tự do mà parser thật chấp nhận.
        text = 'Cấp 1 – trưởng phòng — gửi “đơn” và ‘phiếu’ → duyệt'
        cases = {
            'flowchart TD': [
                'subgraph ' + text + '\nA[X]\nend',
                'subgraph S[' + text + ']\nA[X]\nend',
                'subgraph "' + text + '"\nA[X]\nend',
                'subgraph "' + text + '\n' + text + '"\nA[X]\nend',
                'A["' + text + '\n' + text + '"] --> B',
                'A[' + text + '] -->|' + text + '| B[Xong]',
                'A -- ' + text + ' --> B', 'A -. ' + text + ' .-> B',
                'A == ' + text + ' ==> B',
                'direction LR\nA\nclassDef c fill:red\nclass A c\nstyle A fill:red\n'
                'linkStyle default stroke:red\nclick A "' + text + '"',
                'A:::c\nB & C\nD;E\nA[' + text + ']:::c',
            ],
            'sequenceDiagram': [
                'participant A as ' + text + '\nactor B as ' + text + '\nA->>B: ' + text,
                'create participant A as ' + text + '\ncreate actor B as ' + text + '\nA->>B: ' + text,
                'title ' + text + '\nlink A: ' + text + '\nlinks A: {"x": "' + text + '"}',
                'alt ' + text + '\nelse ' + text + '\nend',
                'opt ' + text + '\nend', 'break ' + text + '\nend',
                'loop ' + text + '\nend', 'par ' + text + '\nand ' + text + '\nend',
                'critical ' + text + '\noption ' + text + '\nend',
                'rect rgb(1,2,3)\nend\nbox ' + text + '\nparticipant A\nend',
                'Note over A,B: ' + text, 'Note left of A: ' + text,
                'Note right of A\n' + text + '\nend note',
                'autonumber\nautonumber 2 3\nautonumber off\nactivate A\ndeactivate A\ndestroy A',
            ],
            'stateDiagram-v2': [
                'A: ' + text, 'state "' + text + '" as A',
                'state "' + text + '\n' + text + '" as A',
                'state "' + text + '" as A {\nstate B\n--\nstate C\n}',
                '[*] --> A\nA --> B: ' + text + '\nB --> [*]',
                'note left of A: ' + text, 'note right of A\n' + text + '\nend note',
                'state A <<choice>>\nstate B <<fork>>\nstate C <<join>>',
                'state A [[choice]]\nstate B [[fork]]\nstate C [[join]]',
                'state A\ndirection LR\nclassDef c fill:red\nclass A c\nstyle A fill:red',
            ],
        }
        for opening, closing in [('(((', ')))'), ('((', '))'), ('([', '])'),
                                 ('[[', ']]'), ('[(', ')]'), ('[/', '/]'), ('[/', '\\]'),
                                 ('[\\', '\\]'), ('[\\', '/]'), ('{{', '}}'),
                                 ('>', ']'), ('[', ']'), ('(', ')'), ('{', '}')]:
            cases['flowchart TD'].append('A' + opening + text + closing)
        cases['flowchart TD'].append('A[' + text + '] ~~~ B[' + text + ']')
        for arrow in ['-->', '<-->', 'o--o', 'x--x', '---', '-.-', '===']:
            cases['flowchart TD'].append('A ' + arrow + '|' + text + '| B')
        for arrow in ['<<-->>', '<<->>', '-->>', '->>', '--x', '-x', '--)', '-)', '-->', '->']:
            cases['sequenceDiagram'].append('A' + arrow + 'B: ' + text)
        for kind in ['sequenceDiagram', 'stateDiagram-v2']:
            for side in ['left', 'right']:
                cases[kind] += ['note ' + side + ' of A: ' + text,
                                'note ' + side + ' of A\n' + text + '\nend note']
        for kind in cases:
            cases[kind] += ['accTitle: ' + text, 'accDescr: ' + text,
                            'accDescr {\n' + text + '\n}']

        def semantics(parsed):
            return ({key: (n.label, n.order, n.parent, n.is_pseudo, n.is_end_shape)
                     for key, n in parsed.nodes.items()},
                    [(r.name, r.order) for r in parsed.roles],
                    [(e.srcs, e.dsts, e.condition, e.order) for e in parsed.edges],
                    [(name, order) for name, _, order in parsed.seq_steps])

        for kind, statements in cases.items():
            for statement in statements:
                with self.subTest(kind=kind, statement=statement):
                    source = kind + '\n' + statement
                    md = self.write('forms.md', '```mermaid\n' + source + '\n```')
                    expected = parse_diagram(extract_diagrams(md)[0])
                    self.assertTrue(expected.supported, expected.error_reason)
                    raw, = extract_diagrams(self.docx(''.join(paragraph(t) for t in source.split('\n'))))
                    actual = parse_diagram(raw)
                    self.assertTrue(actual.supported, actual.error_reason)
                    self.assertEqual(raw.restorations, [])
                    self.assertEqual(semantics(actual), semantics(expected))

    def test_docx_many_punctuated_labels_and_prose_is_bounded(self):
        lines = ['flowchart TD']
        for index in range(1500):
            lines += [f'subgraph Quy trình -- Bản {index}',
                      f'A{index}[“Gửi đơn”] --> B{index}[Cấp 1 – trưởng phòng]', 'end']
        path = self.docx(''.join(paragraph(t) for t in lines +
                                ['Giải thích.', 'Áp dụng cho nhân viên (trừ thực tập sinh).']))
        started = time.monotonic()
        raw, = extract_diagrams(path)
        parsed = parse_diagram(raw)
        self.assertTrue(parsed.supported, parsed.error_reason)
        self.assertEqual(len(parsed.nodes), 3000)
        self.assertEqual(len(raw.restorations), 1500)
        self.assertLess(time.monotonic() - started, 5)

    def test_positions_numbering_and_requirements(self):
        self.req.write_text(json.dumps({'scope': ['step'], 'requirements': [
            {'id': 'R1', 'kind': 'step', 'name': 'Duyệt', 'terminal': True, 'quote': 'Duyệt', 'diagram': 2}]}))
        for suffix in ['.html', '.htm', '.docx']:
            with self.subTest(suffix=suffix):
                if suffix == '.docx':
                    path = self.docx(paragraph('graph TD;A[Duyệt]') + paragraph('') +
                                     paragraph('graph TD;B[Duyệt]'))
                else:
                    path = self.write('sources' + suffix, '\n<pre class="mermaid">graph TD;A[Duyệt]</pre>\n'
                                      '<pre class="mermaid">graph TD;B[Duyệt]</pre>')
                result = check_diagram(path, self.req)
                self.assertEqual(result['position_unit'], 'paragraph' if suffix == '.docx' else 'line')
                self.assertIn('DOCX' if suffix == '.docx' else 'HTML', result['position_note'])
                extras = [f for f in result['findings'] if f['code'] == 'extra_step']
                self.assertEqual([(f['diagram'], f['line']) for f in extras], [(1, 1 if suffix == '.docx' else 2)])

    def test_empty_sources_are_counted_like_markdown_fences(self):
        for path in [self.write('empty.html', '<pre class="mermaid"></pre><pre class="mermaid">graph TD;A[Duyệt]</pre>'),
                     self.docx(paragraph('```mermaid') + paragraph('```') + paragraph('graph TD;A[Duyệt]'))]:
            result = check_diagram(path, self.req)
            self.assertEqual(result['status'], 'unsupported', result)
            self.assertEqual([d['supported'] for d in result['diagrams']], [False, True])

    def test_no_mermaid_is_not_pass_and_md_unchanged(self):
        for path in [self.write('none.html', '<img src="remote.svg"><p>Sơ đồ</p>'),
                     self.write('none.htm', '<!-- Mermaid -->'), self.docx(paragraph('Nội dung'))]:
            code, result = self.cli(path)
            self.assertEqual(code, 1)
            self.assertIn('Không tìm thấy nguồn Mermaid', result['message'])
            self.assertIn('ảnh sơ đồ', result['message'])
            self.assertIn('bằng cách đọc', result['message'])
        result = check_diagram(self.write('none.md', 'Nội dung'), self.req)
        self.assertEqual(result, {'status': 'invalid', 'message': 'Tệp Markdown không có khối sơ đồ Mermaid nào'})

    def test_invalid_inputs_give_one_error_without_traceback(self):
        invalid = [self.write('broken.docx', b'PK\x03\x04broken'),
                   self.write('legacy.doc', b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'),
                   self.write('encrypted.docx', b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'),
                   self.write('wrong.txt', 'graph TD;A'), self.write('bad.html', b'\xff'),
                   self.write('doctype.html', '<!DOCTYPE html [<!ENTITY x "abc">]><pre class="mermaid">&x;</pre>'),
                   self.docx(raw=b'<!DOCTYPE x [<!ENTITY x "graph TD">]><x>&x;</x>', name='dtd.docx'),
                   self.docx(raw=b'<broken>', name='xml.docx'),
                   self.docx(raw=b'<?xml version="1.0" encoding="unknown-codec"?><x/>', name='encoding.docx')]
        encrypted = self.docx(paragraph('graph TD'), name='zip-encrypted.docx')
        raw = bytearray(encrypted.read_bytes())
        for signature, offset in [(b'PK\x03\x04', 6), (b'PK\x01\x02', 8)]:
            pos = raw.index(signature) + offset
            struct.pack_into('<H', raw, pos, struct.unpack_from('<H', raw, pos)[0] | 1)
        encrypted.write_bytes(raw)
        invalid.append(encrypted)
        for path in invalid:
            with self.subTest(path=path.name):
                code, result = self.cli(path)
                self.assertEqual(code, 1)
                self.assertEqual(result['status'], 'error', result)
                self.assertEqual(set(result), {'status', 'message'})

    def test_docx_zip_security_and_limits(self):
        for entries in [{'../outside.xml': 'x'}, {'WORD/document.xml': 'x'}, {'word/_rels/document.xml.rels':
                         '<Relationships><Relationship Target="https://invalid.example/" TargetMode="External"/></Relationships>'}]:
            path = self.docx(paragraph('graph TD;A[Duyệt]'), entries=entries)
            if '../outside.xml' in entries or 'WORD/document.xml' in entries:
                self.assertEqual(check_diagram(path, self.req)['status'], 'error')
            else:
                self.assertEqual(check_diagram(path, self.req)['status'], 'ok')
        path = self.docx(paragraph('graph TD;A[Duyệt]'))
        for constant, value, expected in [('MAX_DOCX_BYTES', 1, '50 MiB'),
                                           ('MAX_ZIP_ENTRIES', 0, '2000'),
                                           ('MAX_DOCUMENT_XML_BYTES', 32, '8 MiB')]:
            with patch('mermaid_sources.' + constant, value):
                self.assertIn(expected, check_diagram(path, self.req)['message'])
        self.assertEqual((MAX_DOCX_BYTES, MAX_ZIP_ENTRIES, MAX_DOCUMENT_XML_BYTES),
                         (50 * 1024 * 1024, 2000, 8 * 1024 * 1024))
        path = self.docx(paragraph('graph TD;A[Duyệt]'), entries={'word/media/image.bin': b'0' * (2 * 1024 * 1024)},
                         compression=zipfile.ZIP_STORED)
        self.assertGreater(path.stat().st_size, 1024 * 1024)
        self.assertEqual(check_diagram(path, self.req)['status'], 'ok')
        nested = self.docx('<w:div>' * 65 + paragraph('graph TD') + '</w:div>' * 65)
        self.assertIn('độ sâu', check_diagram(nested, self.req)['message'])

    def test_text_limit_and_unclosed_fences(self):
        self.assertIn('1 MiB', check_diagram(self.write('huge.html', ' ' * (1024 * 1024 + 1)), self.req)['message'])
        for path in [self.write('open.html', '<pre>```mermaid\ngraph TD\nA[Duyệt]'),
                     self.docx(paragraph('```mermaid') + paragraph('graph TD') + paragraph('A[Duyệt]'))]:
            result = check_diagram(path, self.req)
            self.assertEqual(result['status'], 'unsupported')
            self.assertIn('không được đóng', str(result['not_checked']))

    def test_deep_and_unclosed_html_is_bounded(self):
        for body in ['<div>' * 25000 + '<pre class="mermaid">graph TD\nA[Duyệt]</pre>' + '</div>' * 25000,
                     '<div>' * 25000 + '<pre class="mermaid">graph TD\nA[Duyệt]',
                     '</unknown>' * 25000 + '<pre class="mermaid">graph TD\nA[Duyệt]</pre>',
                     '<pre class="mermaid">graph TD\nA[Duyệt]</pre><div ' + '<' * 200000]:
            started = time.monotonic()
            result = check_diagram(self.write('deep.html', body), self.req)
            self.assertEqual(result['status'], 'ok', result)
            self.assertLess(time.monotonic() - started, 5)


if __name__ == '__main__':
    unittest.main()

# SPDX-License-Identifier: MIT
"""Fixture Office chỉ tồn tại trong TemporaryDirectory; kiểm cả đường fail."""
import contextlib
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from tests.helpers import ROOT

PACK = ROOT / 'packs/tools/office-docs'
sys.path.insert(0, str(PACK))
import ooxml_security as security
from ooxml_common import NS, q, xml
from docx_writer import write_docx, parse_markdown
from xlsx_writer import write_xlsx, build_audit_workbook_spec
from pptx_writer import write_pptx
from reader import read_office, read_xlsx_table
from verifier import verify_office


class OfficeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def office(self, kind, spec):
        path = self.root / ('fixture.' + kind)
        path.write_bytes({'docx': write_docx, 'xlsx': write_xlsx, 'pptx': write_pptx}[kind](spec))
        return path

    def rewrite(self, path, updates=None, remove=()):
        with zipfile.ZipFile(path) as archive:
            parts = {n: archive.read(n) for n in archive.namelist() if n not in remove}
        parts.update(updates or {})
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in parts.items():
                archive.writestr(name, data)

    def part(self, path, name):
        with zipfile.ZipFile(path) as archive:
            return security.parse_safe_xml(archive.read(name))

    def cli(self, *args):
        env = dict(os.environ, PYTHONIOENCODING='cp1252', PYTHONDONTWRITEBYTECODE='')
        result = subprocess.run([sys.executable, str(PACK / 'office_docs.py'), *map(str, args)], capture_output=True, env=env)
        return result, json.loads(result.stdout.decode('utf-8'))

    def test_deterministic_all_formats_and_fixed_zip_metadata(self):
        for kind, writer, spec in [('docx', write_docx, {'title': 'Đặc tả'}),
                                   ('xlsx', write_xlsx, {'sheets': [{'name': 'Đ', 'rows': [[1]]}]}),
                                   ('pptx', write_pptx, {'slides': [{'layout': 'title', 'title': 'Đ'}]})]:
            with self.subTest(kind=kind):
                first = writer(spec)
                self.assertEqual(first, writer(spec))
                path = self.root / ('output.' + kind)
                path.write_bytes(first)
                verification = verify_office(path)
                self.assertTrue(verification['ok'], verification)
                with zipfile.ZipFile(path) as archive:
                    self.assertEqual(archive.namelist(), sorted(archive.namelist()))
                    self.assertTrue(all(i.date_time == security.ZIP_FIXED_TIME for i in archive.infolist()))
                    self.assertTrue(all(i.compress_type == zipfile.ZIP_DEFLATED for i in archive.infolist()))

    def test_cfb_and_invalid_zip(self):
        for content, expected in [(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1', 'CFB'), (b'plain', 'ZIP')]:
            path = self.root / 'bad.docx'
            path.write_bytes(content)
            with self.assertRaisesRegex(ValueError, expected):
                security.open_safe_zip(path)
            self.assertFalse(verify_office(path)['ok'])

    def test_archive_paths_symlinks_collisions(self):
        names = [('/abs.xml',), ('../escape.xml',), ('a/../b.xml',), ('a\\b.xml',), ('C:/abs.xml',),
                 ('a//b.xml',), ('one.xml', 'ONE.xml'), ('e\u0301.xml', 'é.xml'), ('same.xml', 'same.xml')]
        for entries in names:
            with self.subTest(entries=entries):
                path = self.root / 'bad.zip'
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', UserWarning)
                    with zipfile.ZipFile(path, 'w') as archive:
                        for name in entries:
                            archive.writestr(name, '<a/>')
                with self.assertRaises(ValueError):
                    security.open_safe_zip(path)
        info = zipfile.ZipInfo('link.xml')
        info.create_system = 3
        info.external_attr = 0o120777 << 16
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr(info, 'target')
        with self.assertRaises(ValueError):
            security.open_safe_zip(path)

    def test_archive_entry_count_actual_bytes_and_ratio(self):
        path = self.root / 'bad.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            for i in range(4):
                archive.writestr(str(i), b'1234567890')
        with patch.object(security, 'MAX_ZIP_ENTRIES', 3):
            with self.assertRaisesRegex(ValueError, 'entry'):
                security.open_safe_zip(path)
        with patch.object(security, 'MAX_UNCOMPRESSED_BYTES', 35):
            with self.assertRaisesRegex(ValueError, 'giải nén'):
                security.open_safe_zip(path)
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('bomb.xml', 'a' * (1024 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, 'ratio'):
            security.open_safe_zip(path)

    def test_xml_dtd_all_encodings_and_depth(self):
        source = '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY e "unsafe">]><a>&e;</a>'
        for encoding in ('utf-8', 'utf-16', 'utf-16-le', 'utf-16-be', 'utf-32', 'utf-32-le', 'utf-32-be'):
            with self.subTest(encoding=encoding):
                with self.assertRaisesRegex(ValueError, 'DTD/ENTITY'):
                    security.parse_safe_xml(source.encode(encoding))
        with self.assertRaisesRegex(ValueError, 'độ sâu'):
            security.parse_safe_xml(('<a>' * 65 + '</a>' * 65).encode('utf-8'))
        self.assertEqual(security.parse_safe_xml('<a>Đ</a>'.encode('utf-16')).text, 'Đ')

    def test_text_nfc_controls_and_csv_boundary(self):
        self.assertEqual(security.clean_xml_text('e\u0301\x00\x7f\ud800\tĐ'), 'é\tĐ')
        for prefix in ('=', '+', '-', '@', '\t', '\r'):
            self.assertEqual(security.csv_safe_cell(prefix + 'x'), "'" + prefix + 'x')
        self.assertEqual(security.csv_safe_cell('Đ'), 'Đ')

    def test_formula_allowlist_and_adversarial_syntax(self):
        for formula in ['=SUM(A1:B20)', 'COUNTIF(Findings!B2:B5,"HIGH")', "IF('Dữ liệu'!A1>=2,ROUND(AVERAGE(A1:A3),2),0)",
                        'MIN($A$1,$B2)+MAX(C1:C4)*2', 'COUNT(A1)', 'COUNTA(A1:A8)', '1+2/3']:
            self.assertTrue(security.validate_safe_formula(formula))
        for formula in ['HYPERLINK("x","y")', 'SUM(WEBSERVICE("x"))', 'IMPORTXML(A1)', 'IMPORTDATA(A1)',
                        'IMPORTRANGE(A1)', 'FILTERXML(A1)', 'RTD(A1)', 'CALL(A1)', 'EXEC(A1)', 'REGISTER(A1)',
                        "cmd|' /C calc'!A0", 'SUM(A1;A2)', 'SUM([other.xlsx]Sheet1!A1)', 'SUM(A1) garbage',
                        'SUM(A1', 'SUM(A0)', 'SUM(XFE1)', 'SUM(A1048577)', '', 'UNKNOWN(A1)', '1,2', 'SUM(A1:A2:A3)']:
            with self.subTest(formula=formula):
                with self.assertRaises(ValueError):
                    security.validate_safe_formula(formula)

    def test_docx_unicode_order_tables_fonts_and_fields(self):
        path = self.office('docx', {'title': 'Đặc tả & <x>', 'subtitle': 'Mở đầu', 'metadata': {'Mã': 'REQ-01'},
            'sections': [{'heading': 'Phải giữ e\u0301', 'level': 2, 'paragraphs': ['  Đầu và cuối  ', 'A\x01B'],
                          'bullets': ['Một'], 'table': {'headers': ['A', 'B'], 'rows': [['', 'dòng 1\ndòng 2']], 'col_widths_pct': [30, 70]}, 'callout': 'Ghi chú'}]})
        result = read_office(path)
        texts = [p['text'] for p in result['content'] if p['type'] == 'paragraph']
        self.assertIn('Phải giữ é', texts)
        self.assertIn('  Đầu và cuối  ', texts)
        self.assertIn('AB', texts)
        self.assertEqual(next(p for p in result['content'] if p['type'] == 'table')['rows'][1], ['', 'dòng 1\ndòng 2'])
        root = self.part(path, 'word/document.xml')
        self.assertEqual(root.find('w:body', NS)[-1].tag, q('w:sectPr'))
        for fonts in root.iter(q('w:rFonts')):
            self.assertEqual(set(fonts.attrib), {q('w:' + a) for a in ('ascii', 'hAnsi', 'cs', 'eastAsia')})
        fields = [n.text.strip() for n in self.part(path, 'word/footer1.xml').iter(q('w:instrText'))]
        self.assertEqual(fields, ['PAGE', 'NUMPAGES'])
        self.assertTrue(verify_office(path)['ok'])

    def test_markdown_headings_lists_code_callout_and_table(self):
        source = '# Đặc tả\nNội dung\n- Một\n1. Hai\n> Phải giữ\n```python\na < b\n```\n## Dữ liệu\n| A | B |\n| --- | --- |\n| 1 | Đ |\n'
        spec = parse_markdown(source)
        path = self.office('docx', spec)
        result = read_office(path)
        self.assertEqual(verify_office(path)['metrics']['headings'], 2)
        self.assertIn('a < b', str(result))
        self.assertIn('Phải giữ', str(result))
        self.assertEqual(spec['sections'][1]['table']['rows'], [['1', 'Đ']])

    def test_docx_verifier_catches_invalid_body_table_and_order(self):
        path = self.office('docx', {'sections': [{'table': {'headers': ['A'], 'rows': [['']]}}]})
        root = self.part(path, 'word/document.xml')
        body = root.find('w:body', NS)
        sect = body[-1]
        body.remove(sect)
        body.insert(0, sect)
        cell = root.find('.//w:tc', NS)
        cell.remove(cell.find('w:p', NS))
        self.rewrite(path, {'word/document.xml': xml(root)})
        errors = verify_office(path)['errors']
        self.assertTrue(any('sectPr' in e for e in errors))
        self.assertTrue(any('cell' in e for e in errors))

    def test_xlsx_strings_numbers_formula_styles_and_name_dedupe(self):
        spec = {'sheets': [{'name': 'A:/?*[]', 'headers': ['Đ', 'Giá trị'], 'rows': [['=1+1', 3], ['+x', True], ['@x', {'formula': 'SUM(B2:B2)'}], ['PASS', 'WARN']]},
                           {'name': 'a', 'rows': [['-text']]}, {'name': 'x' * 40, 'rows': [[None]]}]}
        path = self.office('xlsx', spec)
        result = read_office(path)
        self.assertEqual([s['name'] for s in result['sheets']], ['A', 'a (2)', 'x' * 31])
        cells = {c['ref']: c for c in result['sheets'][0]['cells']}
        self.assertEqual(cells['A2']['value'], '=1+1')
        self.assertEqual(cells['B2']['value'], 3)
        self.assertFalse(cells['A2']['has_formula'])
        self.assertEqual(cells['B4']['formula'], 'SUM(B2:B2)')
        self.assertIsNone(cells['B4']['cached_value'])
        sheet = self.part(path, 'xl/worksheets/sheet1.xml')
        self.assertEqual([n.tag.rsplit('}', 1)[-1] for n in sheet], ['sheetViews', 'sheetFormatPr', 'cols', 'sheetData', 'autoFilter'])
        fills = self.part(path, 'xl/styles.xml').findall('s:fills/s:fill/s:patternFill', NS)
        self.assertEqual([n.get('patternType') for n in fills[:2]], ['none', 'gray125'])
        for col in sheet.findall('s:cols/s:col', NS):
            self.assertTrue(10 <= float(col.get('width')) <= 60)
        self.assertTrue(verify_office(path)['ok'])

    def test_xlsx_merges_reject_overlap_and_non_top_left_values(self):
        for sheet in [{'rows': [['a', 'b']], 'merges': ['A1:B1']},
                      {'rows': [['a']], 'merges': ['A1:B2', 'B2:C3']},
                      {'rows': [['a']], 'merges': ['B2:A1']}]:
            with self.assertRaises(ValueError):
                write_xlsx({'sheets': [sheet]})
        path = self.office('xlsx', {'sheets': [{'rows': [['Đ', None]], 'merges': ['A1:B1']}]})
        self.assertTrue(verify_office(path)['ok'])
        self.assertEqual(len(read_office(path)['sheets'][0]['cells']), 1)

    def test_xlsx_reader_sparse_rich_strings_dates_and_untrusted_cache(self):
        path = self.office('xlsx', {'sheets': [{'name': 'First', 'rows': [['stub']]}, {'name': 'Second', 'rows': [[2]]}]})
        sheet = f'<worksheet xmlns="{NS["s"]}"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="inlineStr"><is><r><t>Đ</t></r><r><t>ơn</t></r></is></c></row><row r="5"><c r="C5" s="1"><v>45292</v></c><c r="D5"><f>SUM(A1:A2)</f><v>99</v></c><c r="E5" t="b"><v>1</v></c><c r="F5" t="str"><v>Đúng</v></c></row></sheetData></worksheet>'
        shared = f'<sst xmlns="{NS["s"]}"><si><r><t>é</t></r><r><t>Đ</t></r></si></sst>'
        styles = f'<styleSheet xmlns="{NS["s"]}"><numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'
        self.rewrite(path, {'xl/worksheets/sheet1.xml': sheet, 'xl/sharedStrings.xml': shared, 'xl/styles.xml': styles})
        sheets = read_office(path)['sheets']
        self.assertEqual([s['name'] for s in sheets], ['First', 'Second'])
        cells = {c['ref']: c for c in sheets[0]['cells']}
        self.assertEqual(cells['A1']['value'], 'éĐ')
        self.assertEqual(cells['C1']['value'], 'Đơn')
        self.assertEqual(cells['C5']['value'], '2024-01-01T00:00:00')
        self.assertEqual(cells['D5']['cached_value'], 99)
        self.assertFalse(cells['D5']['cache_verified'])
        self.assertTrue(cells['E5']['value'])
        headers, rows, meta = read_xlsx_table(path, 'First')
        self.assertEqual(headers[:3], ['éĐ', '', 'Đơn'])
        self.assertEqual(rows[0], [''] * 6)
        self.assertEqual(rows[3][3], '=SUM(A1:A2)')
        self.assertEqual(read_xlsx_table(path, '2')[0], [2])

    def test_xlsx_cell_cap_and_extreme_sparse_csv_cap(self):
        path = self.office('xlsx', {'sheets': [{'rows': [[1, 2, 3]]}]})
        with patch('reader.MAX_SHEET_CELLS', 2):
            with self.assertRaisesRegex(ValueError, 'giới hạn'):
                read_office(path)
        with patch('xlsx_writer.MAX_SHEET_CELLS', 2):
            with self.assertRaises(ValueError):
                write_xlsx({'sheets': [{'rows': [[1, 2, 3]]}]})
        root = self.part(path, 'xl/worksheets/sheet1.xml')
        root.find('.//s:c', NS).set('r', 'XFD1048576')
        self.rewrite(path, {'xl/worksheets/sheet1.xml': xml(root)})
        self.assertEqual(read_office(path)['sheets'][0]['cells'][0]['column'], 16384)
        with self.assertRaisesRegex(ValueError, 'sparse'):
            read_xlsx_table(path)

    def test_xlsx_verifier_detects_order_counts_calc_and_merges(self):
        path = self.office('xlsx', {'sheets': [{'headers': ['A', 'B'], 'rows': [['1', '2']]}]})
        sheet = self.part(path, 'xl/worksheets/sheet1.xml')
        child = sheet.find('s:cols', NS)
        sheet.remove(child)
        sheet.append(child)
        styles = self.part(path, 'xl/styles.xml')
        styles.find('s:fills', NS).set('count', '99')
        styles.find('s:fills/s:fill/s:patternFill', NS).set('patternType', 'solid')
        workbook = self.part(path, 'xl/workbook.xml')
        workbook.remove(workbook.find('s:calcPr', NS))
        self.rewrite(path, {'xl/worksheets/sheet1.xml': xml(sheet), 'xl/styles.xml': xml(styles), 'xl/workbook.xml': xml(workbook)})
        errors = verify_office(path)['errors']
        for needle in ('thứ tự', 'count', 'fills', 'calcPr'):
            self.assertTrue(any(needle in e for e in errors), errors)

    def test_xlsx_verifier_accepts_optional_parts_left_out_by_other_tools(self):
        path = self.office('xlsx', {'sheets': [{'headers': ['A', 'B'], 'rows': [['1', '2']]}]})
        name = 'xl/worksheets/sheet1.xml'
        styles = self.part(path, 'xl/styles.xml')
        del styles.find('s:fills/s:fill/s:patternFill', NS).attrib['patternType']
        self.rewrite(path, {'xl/styles.xml': xml(styles)})
        for tag in ('cols', 'sheetFormatPr', 'sheetViews'):
            sheet = self.part(path, name)
            sheet.remove(sheet.find('s:' + tag, NS))
            self.rewrite(path, {name: xml(sheet)})
            result = verify_office(path)
            self.assertTrue(result['ok'], (tag, result['errors']))
        sheet = self.part(path, name)
        sheet.remove(sheet.find('s:sheetData', NS))
        self.rewrite(path, {name: xml(sheet)})
        self.assertTrue(any('thiếu sheetData' in e for e in verify_office(path)['errors']))

    def test_audit_partial_coverage_is_prominent_and_formula_safe(self):
        audit = {'partial': True, 'audit_ready': True, 'coverage_note': 'Chỉ có mẫu', 'available_fields': ['id'],
                 'missing_fields': ['owner'], 'unassessable_fields': ['status'],
                 'findings': [{'id': 'ISS-01', 'severity': 'HIGH', 'message': '=HYPERLINK("x")'}]}
        path = self.office('xlsx', build_audit_workbook_spec(audit))
        readback = read_office(path)
        self.assertEqual([s['name'] for s in readback['sheets']], ['Summary', 'Findings', 'Coverage_and_Limits'])
        headers, rows, meta = read_xlsx_table(path, 'Summary')
        self.assertEqual(rows[0], ['audit_ready', 'False'])
        self.assertEqual(rows[1], ['coverage_note', 'Chỉ có mẫu'])
        self.assertEqual(verify_office(path)['metrics']['formulas'], 2)
        finding = read_office(path)['sheets'][1]['cells'][-1]
        self.assertEqual(finding['value'], '=HYPERLINK("x")')
        self.assertFalse(finding['has_formula'])

    def test_pptx_paginate_long_bullet_tables_and_exact_slide_order(self):
        spec = {'slides': [{'layout': 'title', 'title': 'Mở đầu', 'subtitle': 'Đặc tả'},
                           {'layout': 'kpi_summary', 'title': 'KPI', 'kpis': [{'label': 'Tổng', 'value': '12'}], 'key_points': ['Phải kiểm tra']},
                           {'layout': 'bullets', 'title': 'Nội dung', 'bullets': ['Một dòng dài ' * 300]},
                           {'layout': 'table', 'title': 'Bảng', 'headers': ['ID', 'Mô tả'], 'rows': [[str(i), 'Đây là dòng ' * 12] for i in range(20)]}]}
        path = self.office('pptx', spec)
        result = read_office(path)
        self.assertGreater(len(result['slides']), 10)
        self.assertEqual(result['slides'][0]['title'], 'Mở đầu')
        self.assertTrue(any('(tiếp)' in s['title'] for s in result['slides']))
        self.assertTrue(verify_office(path)['ok'], verify_office(path))
        presentation = self.part(path, 'ppt/presentation.xml')
        slideids = presentation.find('p:sldIdLst', NS)
        first, last = slideids[0], slideids[-1]
        slideids.remove(last)
        slideids.insert(0, last)
        self.rewrite(path, {'ppt/presentation.xml': xml(presentation)})
        self.assertEqual(read_office(path)['slides'][0]['title'], result['slides'][-1]['title'])
        with zipfile.ZipFile(path) as archive:
            self.assertFalse(any('notes' in n.lower() for n in archive.namelist()))

    def test_pptx_single_long_table_row_splits_and_shape_bounds(self):
        path = self.office('pptx', {'slides': [{'layout': 'table', 'title': 'Bảng', 'headers': ['ID', 'Chi tiết'], 'rows': [['REQ-01', 'dài ' * 1500]]}]})
        self.assertGreater(len(read_office(path)['slides']), 2)
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if name.startswith('ppt/slides/slide') and name.endswith('.xml'):
                    root = security.parse_safe_xml(archive.read(name))
                    for transform in root.findall('.//p:graphicFrame/p:xfrm', NS) + root.findall('.//p:sp/p:spPr/a:xfrm', NS):
                        off = transform.find('a:off', NS)
                        ext = transform.find('a:ext', NS)
                        self.assertLessEqual(int(off.get('y')) + int(ext.get('cy')), 6858000)
                        self.assertLessEqual(int(off.get('x')) + int(ext.get('cx')), 12192000)

    def test_pptx_verifier_bad_ids_missing_chain_and_autofit(self):
        path = self.office('pptx', {'slides': [{'layout': 'title', 'title': 'Đ'}]})
        presentation = self.part(path, 'ppt/presentation.xml')
        presentation.find('p:sldIdLst/p:sldId', NS).set('id', '2')
        slide = self.part(path, 'ppt/slides/slide1.xml')
        bp = slide.find('.//a:bodyPr', NS)
        bp.remove(bp.find('a:normAutofit', NS))
        self.rewrite(path, {'ppt/presentation.xml': xml(presentation), 'ppt/slides/slide1.xml': xml(slide)}, remove=['ppt/theme/theme1.xml'])
        errors = verify_office(path)['errors']
        self.assertTrue(any('theme' in e for e in errors))
        # Kiểm từng lỗi độc lập để required-part gate không che invariant.
        self.rewrite(path, {'ppt/theme/theme1.xml': '<a/>'})
        errors = verify_office(path)['errors']
        self.assertTrue(any('sldId' in e for e in errors), errors)
        self.assertTrue(any('normAutofit' in e for e in errors), errors)

    def test_verifier_every_xml_rels_content_types_and_external_no_fetch(self):
        path = self.office('docx', {'title': 'Đ'})
        rels = self.part(path, 'word/_rels/document.xml.rels')
        ET.SubElement(rels, q('rel:Relationship'), {'Id': 'rIdX', 'Type': NS['r'] + '/hyperlink', 'TargetMode': 'External', 'Target': 'https://example.invalid/resource'})
        self.rewrite(path, {'word/_rels/document.xml.rels': xml(rels), 'unlisted.bin': b'unknown'})
        result = verify_office(path)
        self.assertFalse(result['ok'])
        self.assertEqual(result['external_links'], ['https://example.invalid/resource'])
        self.assertTrue(any('Content Types' in e for e in result['errors']))
        self.assertTrue(read_office(path)['external_links'])
        self.rewrite(path, {'unused.xml': b'<!DOCTYPE a><a/>'})
        self.assertTrue(any('DTD/ENTITY' in e for e in verify_office(path)['errors']))

    def test_verifier_missing_internal_relationship_and_path_escape(self):
        for target in ('missing.xml', '../../../escape.xml'):
            path = self.office('docx', {})
            rels = self.part(path, 'word/_rels/document.xml.rels')
            rels[0].set('Target', target)
            self.rewrite(path, {'word/_rels/document.xml.rels': xml(rels)})
            self.assertFalse(verify_office(path)['ok'])

    def test_spec_lock_exact_tokens_and_failure(self):
        source = self.root / 'source.md'
        source.write_text('REQ-01 MUST NOT mất `user_id`; phải giữ 15 ms và cấm đổi AC-01.', encoding='utf-8')
        path = self.office('docx', {'sections': [{'paragraphs': ['REQ-01 MUST NOT mất user_id; phải giữ 15 ms và cấm đổi AC-01.']}]})
        result = verify_office(path, source)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['spec_lock']['coverage'], 1)
        path = self.office('docx', {'sections': [{'paragraphs': ['REQ-01 MUST mất user_id; phải giữ 15 ms và cấm đổi AC-01.']}]})
        self.assertIn('MUST NOT', verify_office(path, source)['spec_lock']['missing'])

    def test_cli_utf8_atomic_overwrite_csv_and_no_bytecode_without_B(self):
        source = self.root / 'input.json'
        source.write_text(json.dumps({'sheets': [{'headers': ['Đầu'], 'rows': [['=1+1'], ['+Đ']]}]}, ensure_ascii=False), encoding='utf-8')
        output = self.root / 'Đơn.xlsx'
        result, receipt = self.cli('write-xlsx', '--input', source, '--output', output)
        self.assertEqual(result.returncode, 0, receipt)
        original = output.read_bytes()
        result, receipt = self.cli('write-xlsx', '--input', source, '--output', output)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(output.read_bytes(), original)
        self.assertFalse(list(self.root.glob('.office-*')))
        result, receipt = self.cli('write-xlsx', '--input', source, '--output', output, '--force')
        self.assertEqual(result.returncode, 0, receipt)
        csvpath = self.root / 'out.csv'
        result, receipt = self.cli('read-table', output, '--to-csv', csvpath)
        self.assertEqual(result.returncode, 0, receipt)
        self.assertTrue(csvpath.read_bytes().startswith(b'\xef\xbb\xbf'))
        with csvpath.open(encoding='utf-8-sig', newline='') as stream:
            self.assertEqual(list(csv.reader(stream)), [['Đầu'], ["'=1+1"], ["'+Đ"]])
        self.assertFalse(list(PACK.rglob('__pycache__')))

    def test_cli_markdown_docx_pptx_read_verify_audit(self):
        md = self.root / 'source.md'
        md.write_text('# REQ-01\nĐây là yêu cầu phải giữ 5 ms.', encoding='utf-8')
        docx = self.root / 'source.docx'
        result, receipt = self.cli('write-docx', '--from-markdown', md, '--output', docx, '--title', 'Đặc tả')
        self.assertEqual(result.returncode, 0, receipt)
        result, receipt = self.cli('verify', docx, '--spec-lock-source', md)
        self.assertEqual(result.returncode, 0, receipt)
        result, receipt = self.cli('read', docx, '--format', 'markdown')
        self.assertIn('Đặc tả', receipt['markdown'])
        for command, spec, suffix in [('write-pptx', {'slides': [{'layout': 'title', 'title': 'Đ'}]}, 'pptx'), ('audit-to-xlsx', {'partial': True}, 'xlsx')]:
            src = self.root / (command + '.json')
            src.write_text(json.dumps(spec, ensure_ascii=False), encoding='utf-8')
            result, receipt = self.cli(command, '--input', src, '--output', self.root / ('out.' + suffix))
            self.assertEqual(result.returncode, 0, receipt)

    def test_cli_reject_unsafe_formula_without_replacing_existing_output(self):
        source = self.root / 'input.json'
        source.write_text(json.dumps({'sheets': [{'rows': [[{'formula': 'WEBSERVICE("x")'}]]}]}), encoding='utf-8')
        output = self.root / 'existing.xlsx'
        output.write_bytes(b'keep')
        result, receipt = self.cli('write-xlsx', '--input', source, '--output', output, '--force')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(output.read_bytes(), b'keep')

    def test_audit_tracker_envelope_items_and_partial_status_never_claim_ready(self):
        spec = build_audit_workbook_spec({'status': 'partial', 'pagination_complete': False,
            'audit_ready': True, 'items': [{'id': 'REQ-01', 'title': 'Cần xác minh'}],
            'available_fields': ['id', 'title'], 'missing_fields': ['status']})
        summary = dict(spec['sheets'][0]['rows'])
        self.assertFalse(summary['audit_ready'])
        self.assertTrue(summary['partial'])
        # Item chưa qua audit không phải finding; vẫn giữ trong sheet Items.
        self.assertEqual(spec['sheets'][1]['rows'], [])
        self.assertIn('Chưa có kết quả audit', summary['Đánh giá'])
        self.assertEqual(spec['sheets'][3]['name'], 'Items')
        self.assertEqual(spec['sheets'][3]['rows'][0][0], 'REQ-01')
        empty = build_audit_workbook_spec({})
        self.assertFalse(dict(empty['sheets'][0]['rows'])['audit_ready'])

    def tracker_audit(self, source, *extra):
        script = ROOT / 'packs/tools/csv-json-tracker/tracker.py'
        result = subprocess.run([sys.executable, '-B', str(script), 'audit', str(source), '--require',
                                 'owner,acceptance_criteria', *extra], capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.root / 'audit.json'
        path.write_text(result.stdout, encoding='utf-8')
        return path

    def audit_sheets(self, source, *extra, flags=()):
        audit = self.tracker_audit(source, *extra)
        output = self.root / 'audit.xlsx'
        result, receipt = self.cli('audit-to-xlsx', '--input', audit, '--output', output, '--force', *flags)
        self.assertEqual(result.returncode, 0, receipt)
        self.assertTrue(verify_office(output)['ok'])
        spec = build_audit_workbook_spec(json.loads(audit.read_text(encoding='utf-8')), fields_only=bool(flags))
        tables = {name: read_xlsx_table(output, name)[:2] for name in ('Findings', 'Coverage_and_Limits', 'Items')}
        return dict(spec['sheets'][0]['rows']), tables

    def test_homecare_audit_workbook_matches_answer_key(self):
        source = ROOT / 'sample-project/backlog.csv'
        summary, tables = self.audit_sheets(source, '--as-of', '2026-12-14', flags=('--fields-only',))
        headers, rows = tables['Findings']
        self.assertNotIn('severity', headers)
        self.assertEqual([(r[0], r[1]) for r in rows], [
            ('HC-003', 'owner'), ('HC-003', 'acceptance_criteria'), ('HC-004', 'owner'),
            ('HC-007', 'acceptance_criteria'), ('HC-010', 'owner'), ('HC-012', 'acceptance_criteria')])
        self.assertTrue(all(r[2] for r in rows))
        self.assertEqual((summary['ID có finding'], summary['Thiếu owner'], summary['Thiếu acceptance_criteria']), (5, 3, 3))
        self.assertNotIn('HIGH', summary)
        self.assertEqual(summary['Findings'], {'formula': 'COUNTA(Findings!C2:C7)'})
        self.assertNotIn('Lâu chưa cập nhật', summary)
        self.assertNotIn('updated_at', [r[1] for r in rows])
        self.assertEqual(len(tables['Items'][1]), 12)

    def test_homecare_audit_workbook_includes_in_progress_stale(self):
        summary, tables = self.audit_sheets(ROOT / 'sample-project/backlog.csv', '--as-of', '2026-12-14')
        stale = [r for r in tables['Findings'][1] if r[1] == 'updated_at']
        self.assertEqual([r[0] for r in stale], ['HC-002', 'HC-004', 'HC-007', 'HC-010'])
        self.assertIn('74 ngày', stale[0][2])
        self.assertEqual((summary['Lâu chưa cập nhật'], summary['ID có finding']), (4, 6))

    def test_audit_workbook_missing_column_is_not_a_finding(self):
        summary, tables = self.audit_sheets(ROOT / 'sample-project/backlog-missing-owner-col.csv',
                                            '--as-of', '2026-12-14', flags=('--fields-only',))
        self.assertEqual([(r[0], r[1]) for r in tables['Findings'][1]],
                         [(i, 'acceptance_criteria') for i in ('HC-003', 'HC-007', 'HC-012')])
        self.assertIn('Không đánh giá được', summary['Thiếu owner'])
        self.assertFalse(summary['audit_ready'])
        self.assertIn(['unassessable_fields', 'owner'], tables['Coverage_and_Limits'][1])

    def test_audit_workbook_reports_placeholders_duplicates_and_other_stale(self):
        source = self.root / 'edge.csv'
        source.write_text('id,title,status,owner,acceptance_criteria,updated_at\n'
                          'A1,x,in_progress,An,ok,2026-12-10\nA2,ngắn\nA3,y,done,TBD,-,2026-01-01\n'
                          'A1,trùng,todo,An,ok,2026-12-10\n,không mã,todo,,ok,2026-12-10\n', encoding='utf-8')
        summary, tables = self.audit_sheets(source, '--as-of', '2026-12-14')
        found = [(r[0], r[1]) for r in tables['Findings'][1]]
        self.assertEqual(found, [('A1', 'id'), ('A2', 'owner'), ('A2', 'acceptance_criteria'),
                                 ('A3', 'owner'), ('A3', 'acceptance_criteria'), ('', 'owner')])
        messages = [r[2] for r in tables['Findings'][1]]
        self.assertIn('TBD', messages[3])
        self.assertIn('2 lần', messages[0])
        self.assertIn('mục thứ 5', messages[5])
        self.assertEqual((summary['Thiếu owner'], summary['Giá trị giữ chỗ'], summary['ID trùng']), (2, 2, 1))
        limits = tables['Coverage_and_Limits'][1]
        self.assertTrue(any('A3' in r[1] and 'done' in r[1] for r in limits), limits)
        self.assertTrue(any(r[1] == 'A2' for r in limits), limits)

    def test_audit_workbook_padded_duplicate_id_and_stale_row_title(self):
        source = self.root / 'pad.csv'
        source.write_text('id,title,status,owner,acceptance_criteria,updated_at\n'
                          ' A1,mới,todo,An,ok,2026-12-10\nA1,cũ,In Progress,An,ok,2026-01-01\n', encoding='utf-8')
        summary, tables = self.audit_sheets(source, '--as-of', '2026-12-14')
        rows = tables['Findings'][1]
        self.assertEqual([r[1] for r in rows], ['id', 'updated_at'])
        self.assertEqual(rows[1][3], 'cũ')
        self.assertEqual((summary['ID trùng'], summary['Lâu chưa cập nhật']), (1, 1))

    def test_audit_workbook_unreadable_source_never_claims_clean(self):
        source = self.root / 'bad.csv'
        source.write_text('id,id\n1,2\n', encoding='utf-8')
        spec = build_audit_workbook_spec(json.loads(self.tracker_audit(source).read_text(encoding='utf-8')))
        summary = dict(spec['sheets'][0]['rows'])
        self.assertFalse(summary['audit_ready'])
        for key in ('Thiếu owner', 'Thiếu acceptance_criteria', 'Giá trị giữ chỗ', 'ID trùng'):
            self.assertIn('Không đánh giá được', summary[key])

    def test_audit_workbook_clean_backlog_has_zero_findings(self):
        source = self.root / 'clean.csv'
        source.write_text('id,owner,acceptance_criteria,updated_at\nA1,An,ok,2026-12-10\n', encoding='utf-8')
        summary, tables = self.audit_sheets(source, '--as-of', '2026-12-14')
        self.assertEqual(tables['Findings'][1], [])
        self.assertEqual((summary['ID có finding'], summary['Thiếu owner']), (0, 0))

    def test_audit_workbook_envelope_without_tracker_extras(self):
        # Tracker khác có thể chỉ trả contract + stale_check, thiếu placeholder_values/duplicate_ids.
        spec = build_audit_workbook_spec({'status': 'ok', 'pagination_complete': True, 'fetched_count': 1, 'total_known': 1,
            'audit_ready': True, 'available_fields': ['id', 'owner'], 'missing_fields': [], 'unassessable_fields': [],
            'items': [{'id': 'TEST-1', 'title': 'Đ', 'owner': None, 'status': 'in_progress'}],
            'field_assessments': {'owner': {'assessment': 'Đã đánh giá giá trị', 'missing_value_count': 1}},
            'missing_values_by_field': {'owner': 1},
            'stale_check': {'as_of': '2026-12-14', 'stale_days': 30, 'assessment': 'Đã đánh giá',
                            'stale_items': [{'id': 'TEST-1', 'age_days': 40, 'status': 'in_progress'}], 'unassessable_ids': []}})
        self.assertEqual([(r[0], r[1]) for r in spec['sheets'][1]['rows']], [('TEST-1', 'owner'), ('TEST-1', 'updated_at')])
        self.assertNotIn('ID trùng', dict(spec['sheets'][0]['rows']))

    def test_spec_lock_numeric_boundaries_signed_values_and_dates(self):
        source = self.root / 'locked.md'
        source.write_text('REQ-01 MUST giữ 100 ms, -5 kg và 2026-12-14.', encoding='utf-8')
        path = self.office('docx', {'sections': [{'paragraphs': ['REQ-01 MUST giữ 2100 ms, -5 kg và 2026-12-15.']}]})
        result = verify_office(path, source)
        self.assertIn('100 ms', result['spec_lock']['missing'])
        self.assertIn('2026-12-14', result['spec_lock']['missing'])

    def test_xml_declaration_and_every_unused_rels_are_guarded(self):
        for encoding in ('UTF-8', 'UTF-16', 'UTF-32'):
            with self.subTest(encoding=encoding):
                declaration = '<?xml version="1.0" encoding="' + encoding + '"?>'
                self.assertEqual(security.parse_safe_xml((declaration + '<a>Đ</a>').encode(encoding)).text, 'Đ')
                with self.assertRaisesRegex(ValueError, 'DTD/ENTITY'):
                    security.parse_safe_xml((declaration + '<!DOCTYPE a><a/>').encode(encoding))
        path = self.office('docx', {})
        self.rewrite(path, {'unused/_rels/part.xml.rels': b'<!DOCTYPE a><a/>'})
        self.assertTrue(any('DTD/ENTITY' in e for e in verify_office(path)['errors']))

    def test_stdlib_imports_and_mit_headers_for_both_new_packs(self):
        import ast
        for directory in [PACK, ROOT / 'packs/tools/spec-validators']:
            siblings = {p.stem for p in directory.glob('*.py')}
            for path in directory.glob('*.py'):
                source = path.read_text(encoding='utf-8')
                self.assertTrue(source.startswith('# SPDX-License-Identifier: MIT\n'), path)
                for node in ast.walk(ast.parse(source)):
                    names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) else []
                    for name in names:
                        self.assertIn(name.split('.')[0], sys.stdlib_module_names | siblings, (path, name))

    def test_markdown_preserves_interleaved_body_block_order(self):
        source = '# Đặc tả\nĐầu\n- Một\nSau bullet\n| A | B |\n| --- | --- |\n| 1 | 2 |\nSau bảng\n> Ghi chú\nCuối\n'
        path = self.office('docx', parse_markdown(source))
        blocks = read_office(path)['content']
        observed = [b['text'] if b['type'] == 'paragraph' else 'TABLE' for b in blocks]
        self.assertEqual(observed, ['Đặc tả', 'Đầu', 'Một', 'Sau bullet', 'TABLE', 'Sau bảng', 'Ghi chú', 'Cuối'])

    def test_verifier_wrong_part_roots_and_uppercase_unused_xml(self):
        path = self.office('docx', {})
        self.rewrite(path, {'_rels/.rels': b'<fake/>'})
        result = verify_office(path)
        self.assertFalse(result['ok'])
        self.assertTrue(any('Relationships' in e for e in result['errors']))
        path = self.office('docx', {})
        self.rewrite(path, {'unused.XML': b'<!DOCTYPE a><a/>'})
        self.assertTrue(any('DTD/ENTITY' in e for e in verify_office(path)['errors']))

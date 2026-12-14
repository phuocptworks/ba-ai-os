# SPDX-License-Identifier: MIT
"""Đọc nội dung Office theo relationship và thứ tự gốc."""
import math
import re
from datetime import datetime, timedelta
from pathlib import Path

from ooxml_common import NS, q, rels_name, resolve_target
from ooxml_security import (MAX_SHEET_CELLS, check_external_relationships,
                            clean_xml_text, open_safe_zip, parse_safe_xml)


def text_of(node, tag):
    if tag == 'w:t':
        return clean_xml_text(''.join((n.text or '') if n.tag == q(tag) else '\n' if n.tag in {q('w:br'), q('w:cr')} else '\t' if n.tag == q('w:tab') else '' for n in node.iter()))
    return clean_xml_text(''.join(t.text or '' for t in node.iter(q(tag))))


def relationships_for(archive, source):
    name = rels_name(source)
    if name not in archive.namelist():
        return {}
    root = parse_safe_xml(archive.read(name))
    return {r.get('Id'): (r.get('Type', ''), resolve_target(source, r.get('Target', '')))
            for r in root if r.get('TargetMode') != 'External'}


def cell_position(reference):
    match = re.fullmatch(r'([A-Za-z]{1,3})([1-9][0-9]*)', reference or '')
    if not match:
        raise ValueError('Tọa độ cell không hợp lệ')
    column = 0
    for char in match[1].upper():
        column = column * 26 + ord(char) - 64
    row = int(match[2])
    if column > 16384 or row > 1048576:
        raise ValueError('Tọa độ cell vượt giới hạn Excel')
    return row, column


def _date_styles(archive):
    if 'xl/styles.xml' not in archive.namelist():
        return set()
    styles = parse_safe_xml(archive.read('xl/styles.xml'))
    formats = {int(n.get('numFmtId')): n.get('formatCode', '') for n in styles.findall('s:numFmts/s:numFmt', NS)}
    def is_date(identifier):
        if identifier in set(range(14, 23)) | {45, 46, 47}:
            return True
        code = formats.get(identifier, '')
        code = re.sub(r'"[^"]*"|\\.|\[(?![hms]+\])[^\]]*\]', '', code, flags=re.I)
        return bool(re.search(r'[ymdhs]', code, flags=re.I))
    return {i for i, xf in enumerate(styles.findall('s:cellXfs/s:xf', NS)) if is_date(int(xf.get('numFmtId', '0')))}


def _xlsx(archive):
    workbook = parse_safe_xml(archive.read('xl/workbook.xml'))
    rels = relationships_for(archive, 'xl/workbook.xml')
    shared = []
    if 'xl/sharedStrings.xml' in archive.namelist():
        shared = [text_of(si, 's:t') for si in parse_safe_xml(archive.read('xl/sharedStrings.xml'))]
    dates = _date_styles(archive)
    properties = workbook.find('s:workbookPr', NS)
    date1904 = properties is not None and properties.get('date1904') in {'1', 'true'}
    sheets, total = [], 0
    for sheet in workbook.findall('s:sheets/s:sheet', NS):
        rid = sheet.get(q('r:id'))
        if rid not in rels or not rels[rid][0].endswith('/worksheet'):
            raise ValueError('Sheet thiếu relationship worksheet nội bộ')
        root = parse_safe_xml(archive.read(rels[rid][1]))
        cells, seen = [], set()
        for cell in root.findall('s:sheetData/s:row/s:c', NS):
            total += 1
            if total > MAX_SHEET_CELLS:
                raise ValueError('Workbook vượt giới hạn số cell')
            ref = cell.get('r', '')
            row, column = cell_position(ref)
            if (row, column) in seen:
                raise ValueError('Cell trùng tọa độ')
            seen.add((row, column))
            kind, raw = cell.get('t', 'n'), cell.findtext('s:v', default='', namespaces=NS)
            value = raw
            if kind == 's':
                idx = int(raw)
                if not 0 <= idx < len(shared):
                    raise ValueError('Shared string index không hợp lệ')
                value = shared[idx]
            elif kind == 'inlineStr':
                value = text_of(cell, 's:t')
            elif kind == 'b':
                value = raw == '1'
            elif kind == 'n' and raw:
                value = float(raw)
                if not math.isfinite(value):
                    raise ValueError('Cell số không hữu hạn')
                if int(cell.get('s', '0')) in dates:
                    base = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30 if value >= 60 else 31)
                    value = (base + timedelta(days=value)).isoformat()
                    kind = 'date'
                elif value.is_integer():
                    value = int(value)
            value = clean_xml_text(value) if isinstance(value, str) else value
            formula = cell.find('s:f', NS)
            record = {'ref': ref, 'row': row, 'column': column, 'type': kind,
                      'value': value, 'has_formula': formula is not None}
            if formula is not None:
                record.update(formula=clean_xml_text(formula.text or ''),
                              cached_value=value if cell.find('s:v', NS) is not None else None,
                              cache_verified=False)
            cells.append(record)
        sheets.append({'name': clean_xml_text(sheet.get('name', '')), 'cells': cells})
    return {'sheets': sheets}


def _docx(archive):
    root = parse_safe_xml(archive.read('word/document.xml'))
    body = root.find('w:body', NS)
    if body is None:
        raise ValueError('DOCX thiếu body')
    content = []
    for node in body:
        if node.tag == q('w:p'):
            style = node.find('w:pPr/w:pStyle', NS)
            name = style.get(q('w:val'), '') if style is not None else ''
            match = re.fullmatch(r'Heading([1-9])', name, re.I)
            content.append({'type': 'paragraph', 'text': text_of(node, 'w:t'),
                            'heading_level': int(match[1]) if match else None})
        elif node.tag == q('w:tbl'):
            rows = []
            for row in node.findall('w:tr', NS):
                rows.append(['\n'.join(text_of(p, 'w:t') for p in cell.findall('w:p', NS))
                             for cell in row.findall('w:tc', NS)])
            content.append({'type': 'table', 'rows': rows})
    return {'content': content}


def _pptx(archive):
    presentation = parse_safe_xml(archive.read('ppt/presentation.xml'))
    rels = relationships_for(archive, 'ppt/presentation.xml')
    slides = []
    for item in presentation.findall('p:sldIdLst/p:sldId', NS):
        rid = item.get(q('r:id'))
        if rid not in rels or not rels[rid][0].endswith('/slide'):
            raise ValueError('Slide thiếu relationship nội bộ')
        source = rels[rid][1]
        root = parse_safe_xml(archive.read(source))
        frames, title, tables = [], '', []
        for shape in root.findall('.//p:sp', NS):
            paragraphs = [''.join(t.text or '' for t in p.iter(q('a:t'))) for p in shape.findall('p:txBody/a:p', NS)]
            frame = clean_xml_text('\n'.join(paragraphs))
            placeholder = shape.find('p:nvSpPr/p:nvPr/p:ph', NS)
            if placeholder is not None and placeholder.get('type') in {'title', 'ctrTitle'}:
                title = frame
            if paragraphs:
                frames.append(frame)
        for table in root.findall('.//a:tbl', NS):
            tables.append([['\n'.join(text_of(p, 'a:t') for p in c.findall('a:txBody/a:p', NS))
                            for c in row.findall('a:tc', NS)] for row in table.findall('a:tr', NS)])
        notes = []
        for kind, target in relationships_for(archive, source).values():
            if kind.endswith('/notesSlide'):
                notes.append(text_of(parse_safe_xml(archive.read(target)), 'a:t'))
        slides.append({'title': title, 'text_frames': frames,
                       'body': '\n'.join(f for f in frames if f != title), 'tables': tables, 'notes': notes})
    return {'slides': slides}


def read_office(path):
    path = Path(path)
    kind = path.suffix.lower().lstrip('.')
    if kind not in {'docx', 'xlsx', 'pptx'}:
        raise ValueError('Chỉ hỗ trợ .docx/.xlsx/.pptx')
    with open_safe_zip(path) as archive:
        external = []
        for name in archive.namelist():
            if name.endswith('.rels'):
                external.extend(check_external_relationships(parse_safe_xml(archive.read(name))))
        result = {'format': kind, 'path': str(path), 'warnings': [], 'external_links': external}
        if external:
            result['warnings'].append('Có external relationship; không truy cập hoặc tải nội dung ngoài')
        result.update({'docx': _docx, 'xlsx': _xlsx, 'pptx': _pptx}[kind](archive))
        if kind == 'xlsx' and any(c['has_formula'] for s in result['sheets'] for c in s['cells']):
            result['warnings'].append('Formula cache chưa xác minh; engine không tính công thức')
        return result


def read_xlsx_table(path, sheet=None):
    result = read_office(path)
    if result['format'] != 'xlsx':
        raise ValueError('read-table yêu cầu XLSX')
    sheets = result['sheets']
    if not sheets:
        raise ValueError('Workbook không có sheet')
    selected = next((s for s in sheets if s['name'] == sheet), None)
    if selected is None:
        index = 1 if sheet is None else int(sheet) if str(sheet).isdigit() else 0
        if not 1 <= index <= len(sheets):
            raise ValueError('Sheet không tồn tại; chỉ số bắt đầu từ 1')
        selected = sheets[index - 1]
    cells = selected['cells']
    height = max((c['row'] for c in cells), default=0)
    width = max((c['column'] for c in cells), default=0)
    if height * width > MAX_SHEET_CELLS:
        raise ValueError('Bảng sparse quá lớn để xuất CSV dạng ma trận')
    matrix = [[''] * width for _ in range(height)]
    for cell in cells:
        # Không xuất giá trị cache như dữ kiện đã được xác minh.
        value = '=' + cell.get('formula', '') if cell['has_formula'] else cell['value']
        matrix[cell['row'] - 1][cell['column'] - 1] = value
    meta = {'sheet': selected['name'], 'warnings': result['warnings'], 'external_links': result['external_links']}
    return (matrix[0], matrix[1:], meta) if matrix else ([], [], meta)

# SPDX-License-Identifier: MIT
"""Sinh Word OOXML xác định với style, numbering, header và footer."""
import re
from xml.etree import ElementTree as ET

from ooxml_common import el, sub, q, xml, package, relationships
from ooxml_security import clean_xml_text

WORD_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.'
FONT = {'w:ascii': 'Calibri', 'w:hAnsi': 'Calibri', 'w:cs': 'Calibri', 'w:eastAsia': 'Calibri'}


def run(parent, text, bold=False, size=22):
    node = sub(parent, 'w:r')
    props = sub(node, 'w:rPr')
    sub(props, 'w:rFonts', FONT)
    if bold:
        sub(props, 'w:b')
    sub(props, 'w:sz', {'w:val': size})
    sub(props, 'w:szCs', {'w:val': size})
    for i, line in enumerate(clean_xml_text(text).split('\n')):
        if i:
            sub(node, 'w:br')
        t = sub(node, 'w:t', text=line)
        if line[:1].isspace() or line[-1:].isspace():
            t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
    return node


def paragraph(parent, text='', style=None, number=None, callout=False, bold=False):
    node = sub(parent, 'w:p')
    props = sub(node, 'w:pPr')
    if style:
        sub(props, 'w:pStyle', {'w:val': style})
    if number:
        num = sub(props, 'w:numPr')
        sub(num, 'w:ilvl', {'w:val': 0})
        sub(num, 'w:numId', {'w:val': number})
    if callout:
        sub(props, 'w:shd', {'w:fill': 'EFF6FF', 'w:val': 'clear'})
    sub(props, 'w:spacing', {'w:after': 120})
    size = {'Title': 40, 'Subtitle': 26}.get(style, 34 - int(style[-1]) * 2 if style and style.startswith('Heading') else 22)
    run(node, text, bold, size)
    return node


def table(parent, spec):
    headers, rows = spec.get('headers', []), spec.get('rows', [])
    count = max([len(headers)] + [len(r) for r in rows])
    if not count or count > 63 or any(len(r) != count for r in ([headers] if headers else []) + rows):
        raise ValueError('Table cần 1..63 cột, các hàng cùng số cột')
    percentages = spec.get('col_widths_pct', [100 / count] * count)
    if len(percentages) != count or any(not isinstance(v, (int, float)) or v <= 0 for v in percentages) or abs(sum(percentages) - 100) > .1:
        raise ValueError('col_widths_pct phải có tổng 100 và khớp số cột')
    widths = [round(9360 * p / 100) for p in percentages]
    node = sub(parent, 'w:tbl')
    props = sub(node, 'w:tblPr')
    sub(props, 'w:tblW', {'w:w': 9360, 'w:type': 'dxa'})
    borders = sub(props, 'w:tblBorders')
    for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        sub(borders, 'w:' + side, {'w:val': 'single', 'w:sz': 4, 'w:color': 'CBD5E1'})
    margins = sub(props, 'w:tblCellMar')
    for side in ('top', 'left', 'bottom', 'right'):
        sub(margins, 'w:' + side, {'w:w': 100, 'w:type': 'dxa'})
    grid = sub(node, 'w:tblGrid')
    for width in widths:
        sub(grid, 'w:gridCol', {'w:w': width})
    for index, row in enumerate(([headers] if headers else []) + rows):
        tr = sub(node, 'w:tr')
        if index == 0 and headers:
            sub(sub(tr, 'w:trPr'), 'w:tblHeader')
        for value, width in zip(row, widths):
            cell = sub(tr, 'w:tc')
            cp = sub(cell, 'w:tcPr')
            sub(cp, 'w:tcW', {'w:w': width, 'w:type': 'dxa'})
            paragraph(cell, '' if value is None else value, bold=index == 0 and bool(headers))


def parse_markdown(source):
    lines = clean_xml_text(source).splitlines()
    spec, current = {'sections': []}, None
    def section():
        nonlocal current
        if current is None:
            current = {}
            spec['sections'].append(current)
        return current
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith('```'):
            code = []
            i += 1
            while i < len(lines) and not lines[i].lstrip().startswith('```'):
                code.append(lines[i])
                i += 1
            section().setdefault('paragraphs', []).append('\n'.join(code))
            section().setdefault('_blocks', []).append(('paragraph', '\n'.join(code)))
        elif match := re.match(r'^(#{1,4})\s+(.+)$', line):
            current = {'heading': match[2], 'level': len(match[1])}
            spec['sections'].append(current)
        elif '|' in line and i + 1 < len(lines) and re.fullmatch(r'\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*', lines[i + 1]):
            def row(text):
                return [c.strip() for c in text.strip().strip('|').split('|')]
            grid = {'headers': row(line), 'rows': []}
            i += 2
            while i < len(lines) and '|' in lines[i] and lines[i].strip():
                grid['rows'].append(row(lines[i]))
                i += 1
            if 'table' in section():
                current = {}
                spec['sections'].append(current)
            section()['table'] = grid
            section().setdefault('_blocks', []).append(('table', grid))
            continue
        elif match := re.match(r'^\s*([-*+] |\d+[.)] )(.+)$', line):
            key = 'numbered' if match[1][0].isdigit() else 'bullets'
            section().setdefault(key, []).append(match[2])
            section().setdefault('_blocks', []).append((key, match[2]))
        elif line.startswith('>'):
            previous = section().get('callout', '')
            section()['callout'] = (previous + '\n' if previous else '') + line[1:].lstrip()
            section().setdefault('_blocks', []).append(('callout', line[1:].lstrip()))
        elif line.strip():
            section().setdefault('paragraphs', []).append(line)
            section().setdefault('_blocks', []).append(('paragraph', line))
        i += 1
    return spec


def write_docx(spec):
    if not isinstance(spec, dict) or not isinstance(spec.get('sections', []), list):
        raise ValueError('DOCX spec phải là object với sections dạng list')
    root = el('w:document')
    body = sub(root, 'w:body')
    if spec.get('title'):
        paragraph(body, spec['title'], 'Title')
    if spec.get('subtitle'):
        paragraph(body, spec['subtitle'], 'Subtitle')
    for key, value in spec.get('metadata', {}).items():
        paragraph(body, str(key) + ': ' + str(value))
    for section in spec.get('sections', []):
        if 'heading' in section:
            level = section.get('level', 1)
            if type(level) is not int or not 1 <= level <= 4:
                raise ValueError('Heading level cần nằm trong 1..4')
            paragraph(body, section['heading'], 'Heading' + str(level))
        if '_blocks' in section:
            for kind, value in section['_blocks']:
                if kind == 'table':
                    table(body, value)
                elif kind in {'paragraph', 'bullets', 'numbered', 'callout'}:
                    paragraph(body, value, number={'bullets': 1, 'numbered': 2}.get(kind), callout=kind == 'callout')
                else:
                    raise ValueError('Markdown block không hỗ trợ')
            continue
        for text in section.get('paragraphs', []):
            paragraph(body, text)
        for key, number in [('bullets', 1), ('numbered', 2)]:
            for text in section.get(key, []):
                paragraph(body, text, number=number)
        if 'table' in section:
            table(body, section['table'])
        if section.get('callout'):
            paragraph(body, section['callout'], callout=True)
    sect = sub(body, 'w:sectPr')
    sub(sect, 'w:headerReference', {'w:type': 'default', 'r:id': 'rId3'})
    sub(sect, 'w:footerReference', {'w:type': 'default', 'r:id': 'rId4'})
    sub(sect, 'w:pgSz', {'w:w': 12240, 'w:h': 15840})
    sub(sect, 'w:pgMar', {'w:top': 1440, 'w:right': 1440, 'w:bottom': 1440,
                        'w:left': 1440, 'w:header': 720, 'w:footer': 720, 'w:gutter': 0})
    styles = el('w:styles')
    defaults = sub(styles, 'w:docDefaults')
    dp = sub(sub(defaults, 'w:rPrDefault'), 'w:rPr')
    sub(dp, 'w:rFonts', FONT)
    sub(dp, 'w:sz', {'w:val': 22})
    sub(dp, 'w:szCs', {'w:val': 22})
    for name, size in [('Normal', 22), ('Title', 40), ('Subtitle', 26)] + [('Heading' + str(i), 34 - i * 2) for i in range(1, 5)]:
        style = sub(styles, 'w:style', {'w:type': 'paragraph', 'w:styleId': name})
        if name == 'Normal':
            style.set(q('w:default'), '1')
        sub(style, 'w:name', {'w:val': name})
        if name.startswith('Heading'):
            sub(sub(style, 'w:pPr'), 'w:outlineLvl', {'w:val': int(name[-1]) - 1})
        rp = sub(style, 'w:rPr')
        sub(rp, 'w:rFonts', FONT)
        if name.startswith('Heading'):
            sub(rp, 'w:b')
        sub(rp, 'w:sz', {'w:val': size})
        sub(rp, 'w:szCs', {'w:val': size})
    numbering = el('w:numbering')
    for numid, fmt, text in [(1, 'bullet', '•'), (2, 'decimal', '%1.')]:
        abstract = sub(numbering, 'w:abstractNum', {'w:abstractNumId': numid})
        lvl = sub(abstract, 'w:lvl', {'w:ilvl': 0})
        sub(lvl, 'w:start', {'w:val': 1})
        sub(lvl, 'w:numFmt', {'w:val': fmt})
        sub(lvl, 'w:lvlText', {'w:val': text})
        pp = sub(lvl, 'w:pPr')
        sub(pp, 'w:ind', {'w:left': 720, 'w:hanging': 360})
    for numid in (1, 2):
        sub(sub(numbering, 'w:num', {'w:numId': numid}), 'w:abstractNumId', {'w:val': numid})
    header, footer = el('w:hdr'), el('w:ftr')
    paragraph(header, spec.get('title', ''))
    foot = paragraph(footer, 'Trang ')
    for index, code in enumerate(('PAGE', 'NUMPAGES')):
        if index:
            run(foot, ' / ')
        for kind in ('begin', 'instruction', 'separate', 'result', 'end'):
            r = sub(foot, 'w:r')
            if kind == 'instruction':
                sub(r, 'w:instrText', text=' ' + code + ' ')
            elif kind == 'result':
                sub(r, 'w:t', text='1')
            else:
                sub(r, 'w:fldChar', {'w:fldCharType': kind})
    parts = {'word/document.xml': xml(root), 'word/styles.xml': xml(styles),
             'word/numbering.xml': xml(numbering), 'word/header1.xml': xml(header), 'word/footer1.xml': xml(footer),
             'word/_rels/document.xml.rels': relationships([('rId1', 'styles', 'styles.xml'),
                 ('rId2', 'numbering', 'numbering.xml'), ('rId3', 'header', 'header1.xml'), ('rId4', 'footer', 'footer1.xml')])}
    types = {name: WORD_TYPE + kind + '+xml' for name, kind in [('word/document.xml', 'document.main'),
             ('word/styles.xml', 'styles'), ('word/numbering.xml', 'numbering'), ('word/header1.xml', 'header'), ('word/footer1.xml', 'footer')]}
    return package(parts, types, spec.get('title', ''), spec.get('timestamp'))

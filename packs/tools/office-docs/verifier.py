# SPDX-License-Identifier: MIT
"""Kiểm package, relationship, cấu trúc và token spec-lock bằng readback."""
import re
from pathlib import Path

from ooxml_common import NS, q, rels_source, resolve_target
from ooxml_security import open_safe_zip, parse_safe_xml, clean_xml_text
from reader import read_office, relationships_for
from xlsx_writer import check_merges

REQUIRED = {
    'docx': {'word/document.xml', 'word/styles.xml', 'word/numbering.xml', 'word/header1.xml',
             'word/footer1.xml', 'word/_rels/document.xml.rels'},
    'xlsx': {'xl/workbook.xml', 'xl/_rels/workbook.xml.rels', 'xl/styles.xml', 'xl/worksheets/sheet1.xml'},
    'pptx': {'ppt/presentation.xml', 'ppt/_rels/presentation.xml.rels',
             'ppt/slideMasters/slideMaster1.xml', 'ppt/slideMasters/_rels/slideMaster1.xml.rels',
             'ppt/slideLayouts/slideLayout1.xml', 'ppt/slideLayouts/_rels/slideLayout1.xml.rels',
             'ppt/theme/theme1.xml', 'ppt/slides/slide1.xml', 'ppt/slides/_rels/slide1.xml.rels'}}
COMMON = {'[Content_Types].xml', '_rels/.rels', 'docProps/core.xml', 'docProps/app.xml'}


def locked_tokens(source):
    source = clean_xml_text(source)
    pattern = (r'`([^`\n]+)`|\b(?:MUST NOT|SHALL NOT|MUST|SHALL)\b|'
               r'không được|bắt buộc|phải|cấm|\b[A-Z][A-Z0-9_]*-\d+[A-Za-z0-9_-]*\b|'
               r'\b\d{4}-\d{2}-\d{2}\b|(?<![\w])[+-]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?'
               r'(?:\s*(?:(?:ms|MB|GB|KB|TB|KiB|MiB|GiB|kg|cm|mm|km|Hz|kHz|MHz|GHz|Mbps|Kbps|px|pt|m|s|h|g|V|W|A|giây|phút|giờ|ngày|tháng|năm|bytes?|seconds?|minutes?|hours?|days?|records?|requests?)(?:/s)?\b|%|°C))?')
    return list(dict.fromkeys(m[1] if m[1] is not None else m[0] for m in re.finditer(pattern, source, re.I)))


def _content_text(result):
    if result['format'] == 'docx':
        return '\n'.join(n['text'] if n['type'] == 'paragraph' else '\n'.join('\n'.join(r) for r in n['rows']) for n in result['content'])
    if result['format'] == 'xlsx':
        return '\n'.join(str(c.get('formula') if c['has_formula'] else c['value']) for s in result['sheets'] for c in s['cells'])
    return '\n'.join('\n'.join(s['text_frames']) + '\n' + '\n'.join('\n'.join('\n'.join(r) for r in t) for t in s['tables']) + '\n' + '\n'.join(s['notes']) for s in result['slides'])


def _ordered(node, names, errors, label):
    positions = {q(name): i for i, name in enumerate(names)}
    order = [positions[c.tag] for c in node if c.tag in positions]
    if order != sorted(order) or len(order) != len(set(order)):
        errors.append(label + ': sai thứ tự hoặc trùng child')


def _docx(roots, archive, errors):
    body = roots['word/document.xml'].find('w:body', NS)
    if body is None or not len(body) or body[-1].tag != q('w:sectPr') or len(body.findall('w:sectPr', NS)) != 1:
        errors.append('sectPr phải là child cuối và duy nhất trong body')
    rels = relationships_for(archive, 'word/document.xml')
    if body is not None:
        for name in ('headerReference', 'footerReference'):
            ref = body.find('w:sectPr/w:' + name, NS)
            if ref is None or ref.get(q('r:id')) not in rels or not rels[ref.get(q('r:id'))][0].endswith('/' + name.removesuffix('Reference')):
                errors.append('sectPr thiếu relationship ' + name)
    for root in roots.values():
        for cell in root.iter(q('w:tc')):
            if cell.find('w:p', NS) is None or cell.find('w:tcPr/w:tcW', NS) is None:
                errors.append('Table cell thiếu paragraph hoặc tcW')
        for table in root.iter(q('w:tbl')):
            grid = table.find('w:tblGrid', NS)
            if grid is None or not len(grid):
                errors.append('Table thiếu tblGrid/gridCol')
        for font in root.iter(q('w:rFonts')):
            if any(font.get(q('w:' + a)) != 'Calibri' for a in ('ascii', 'hAnsi', 'cs', 'eastAsia')):
                errors.append('rFonts thiếu thuộc tính Calibri')
        for tag, names in [('pPr', ['pStyle', 'numPr', 'pBdr', 'shd', 'spacing', 'jc']),
                            ('rPr', ['rFonts', 'b', 'i', 'color', 'sz', 'szCs']),
                            ('tblPr', ['tblW', 'tblBorders', 'tblCellMar'])]:
            for node in root.iter(q('w:' + tag)):
                _ordered(node, ['w:' + n for n in names], errors, tag)


def _xlsx(roots, errors):
    calc = roots['xl/workbook.xml'].find('s:calcPr', NS)
    if calc is None or calc.get('fullCalcOnLoad') != '1' or not calc.get('calcId'):
        errors.append('Workbook thiếu calcPr/fullCalcOnLoad')
    styles = roots['xl/styles.xml']
    fills = styles.findall('s:fills/s:fill/s:patternFill', NS)
    # patternType vắng mặt nghĩa là none theo OOXML; openpyxl ghi fill đầu theo cách này.
    if len(fills) < 2 or [f.get('patternType', 'none') for f in fills[:2]] != ['none', 'gray125']:
        errors.append('fills[0..1] phải là none/gray125')
    for root in roots.values():
        for node in root.iter():
            if 'count' in node.attrib and int(node.get('count')) != len(node):
                errors.append('count không khớp số child')
    for name, root in roots.items():
        if not name.startswith('xl/worksheets/') or not name.endswith('.xml'):
            continue
        _ordered(root, ['s:sheetViews', 's:sheetFormatPr', 's:cols', 's:sheetData', 's:autoFilter', 's:mergeCells'], errors, name)
        # OOXML chỉ bắt buộc sheetData; file không đặt độ rộng cột sẽ không có cols.
        if root.find('s:sheetData', NS) is None:
            errors.append(name + ': thiếu sheetData')
        refs = [m.get('ref', '') for m in root.findall('s:mergeCells/s:mergeCell', NS)]
        try:
            bounds = check_merges(refs)
            from reader import cell_position
            for cell in root.findall('s:sheetData/s:row/s:c', NS):
                row, col = cell_position(cell.get('r'))
                if any(r1 <= row <= r2 and c1 <= col <= c2 and (row, col) != (r1, c1) for r1, c1, r2, c2 in bounds):
                    if cell.find('s:v', NS) is not None or cell.find('s:is', NS) is not None or cell.find('s:f', NS) is not None:
                        errors.append('Merge có giá trị ngoài cell đầu')
        except ValueError as exc:
            errors.append(str(exc))


def _pptx(roots, archive, errors):
    presentation = roots['ppt/presentation.xml']
    for tag, minimum in [('sldId', 256), ('sldMasterId', 2147483648), ('sldLayoutId', 2147483648)]:
        values = [int(n.get('id', '0')) for root in roots.values() for n in root.iter(q('p:' + tag))]
        if not values or any(v < minimum for v in values) or len(values) != len(set(values)):
            errors.append(tag + ': id không hợp lệ hoặc trùng')
    size = presentation.find('p:sldSz', NS)
    if size is None or (size.get('cx'), size.get('cy')) != ('12192000', '6858000'):
        errors.append('Slide size không phải 16:9 widescreen')
    for name, root in roots.items():
        if name.startswith('ppt/notesSlides/') and name.endswith('.xml'):
            if not any(k.endswith('/notesMaster') and t in roots for k, t in relationships_for(archive, name).values()):
                errors.append(name + ': notesSlide thiếu notesMaster')
        if not name.startswith('ppt/slides/') or not name.endswith('.xml'):
            continue
        ids = [n.get('id') for n in root.iter(q('p:cNvPr'))]
        if len(ids) != len(set(ids)):
            errors.append(name + ': shape id trùng')
        for bp in root.iter(q('a:bodyPr')):
            if bp.find('a:normAutofit', NS) is None:
                errors.append(name + ': thiếu normAutofit')
        current = name
        for kind in ('slideLayout', 'slideMaster', 'theme'):
            targets = [t for k, t in relationships_for(archive, current).values() if k.endswith('/' + kind)]
            if len(targets) != 1 or targets[0] not in roots:
                errors.append(name + ': thiếu chain ' + kind)
                break
            current = targets[0]


def verify_office(path, spec_lock_source=None):
    result = {'status': 'fail', 'ok': False, 'path': str(path), 'errors': [], 'warnings': [], 'external_links': [], 'metrics': {}}
    errors = result['errors']
    try:
        kind = Path(path).suffix.lower().lstrip('.')
        if kind not in REQUIRED:
            raise ValueError('Định dạng Office không hỗ trợ')
        with open_safe_zip(path) as archive:
            if archive.testzip() is not None:
                errors.append('ZIP CRC không hợp lệ')
            names = set(archive.namelist())
            missing = (COMMON | REQUIRED[kind]) - names
            if missing:
                errors.append('Thiếu required parts: ' + ', '.join(sorted(missing)))
            roots = {}
            for name in names:
                if not name.lower().endswith(('.xml', '.rels')):
                    continue
                raw_part = archive.read(name)
                if (name == '[Content_Types].xml' or name.lower().endswith('.rels')) and (b'<ns0:' in raw_part or b'xmlns:ns0=' in raw_part):
                    errors.append(name + ': OPC part không được dùng tiền tố ns0:')
                roots[name] = parse_safe_xml(raw_part)
            expected_roots = {'[Content_Types].xml': 'ct:Types', 'word/document.xml': 'w:document',
                              'word/styles.xml': 'w:styles', 'word/numbering.xml': 'w:numbering',
                              'word/header1.xml': 'w:hdr', 'word/footer1.xml': 'w:ftr',
                              'xl/workbook.xml': 's:workbook', 'xl/styles.xml': 's:styleSheet',
                              'ppt/presentation.xml': 'p:presentation', 'ppt/theme/theme1.xml': 'a:theme'}
            for name, root in roots.items():
                expected = expected_roots.get(name)
                if expected and root.tag != q(expected):
                    errors.append(name + ': XML root sai namespace hoặc loại part')
                if name.startswith('xl/worksheets/') and name.endswith('.xml') and root.tag != q('s:worksheet'):
                    errors.append(name + ': XML root không phải worksheet')
                for prefix, tag in [('ppt/slides/', 'p:sld'), ('ppt/slideLayouts/', 'p:sldLayout'), ('ppt/slideMasters/', 'p:sldMaster')]:
                    if name.startswith(prefix) and name.endswith('.xml') and root.tag != q(tag):
                        errors.append(name + ': XML root không khớp loại slide part')
                if not name.lower().endswith('.rels'):
                    continue
                if root.tag != q('rel:Relationships'):
                    errors.append(name + ': XML root không phải Relationships')
                ids = set()
                for rel in root:
                    rid, target = rel.get('Id'), rel.get('Target', '')
                    if rel.tag != q('rel:Relationship') or not target or not rel.get('Type') or rel.get('TargetMode') not in {None, 'Internal', 'External'}:
                        errors.append(name + ': Relationship thiếu thuộc tính hoặc sai loại')
                    if not rid or rid in ids:
                        errors.append(name + ': relationship Id thiếu hoặc trùng')
                    ids.add(rid)
                    if rel.get('TargetMode') == 'External':
                        result['external_links'].append(target)
                        result['warnings'].append('External relationship không được tải: ' + target)
                        errors.append('External relationship cần được loại bỏ hoặc review')
                    elif resolve_target(rels_source(name), target) not in names:
                        errors.append(name + ': relationship target không tồn tại: ' + target)
            package_rels = roots.get('_rels/.rels')
            expected_main = {'docx': 'word/document.xml', 'xlsx': 'xl/workbook.xml', 'pptx': 'ppt/presentation.xml'}[kind]
            if package_rels is not None and not any(r.get('Type', '').endswith('/officeDocument') and r.get('TargetMode') != 'External' and resolve_target('', r.get('Target', '')) == expected_main for r in package_rels):
                errors.append('Root relationship thiếu officeDocument đúng định dạng')
            types = roots.get('[Content_Types].xml')
            if types is not None:
                overrides = {n.get('PartName', '').lstrip('/') for n in types.findall('ct:Override', NS)}
                defaults = {n.get('Extension') for n in types.findall('ct:Default', NS)}
                for name in names - {'[Content_Types].xml'}:
                    if not name.endswith('/') and name not in overrides and name.rsplit('.', 1)[-1] not in defaults:
                        errors.append('Part không được khai báo Content Types: ' + name)
            if not missing:
                if kind == 'docx':
                    _docx(roots, archive, errors)
                elif kind == 'xlsx':
                    _xlsx(roots, errors)
                else:
                    _pptx(roots, archive, errors)
        readback = read_office(path)
        result['warnings'].extend(readback['warnings'])
        metrics = dict(headings=0, tables=0, sheets=0, slides=0, formulas=0)
        if kind == 'docx':
            metrics['headings'] = sum(bool(n.get('heading_level')) for n in readback['content'])
            metrics['tables'] = sum(n['type'] == 'table' for n in readback['content'])
        elif kind == 'xlsx':
            metrics['sheets'] = len(readback['sheets'])
            metrics['formulas'] = sum(c['has_formula'] for s in readback['sheets'] for c in s['cells'])
        else:
            metrics['slides'] = len(readback['slides'])
            metrics['tables'] = sum(len(s['tables']) for s in readback['slides'])
        result['metrics'] = metrics
        if spec_lock_source is not None:
            tokens = locked_tokens(Path(spec_lock_source).read_text(encoding='utf-8'))
            content = clean_xml_text(_content_text(readback))
            content = re.sub(r'\s+', ' ', content)
            absent = []
            for token in tokens:
                text = re.sub(r'\s+', ' ', token)
                numeric = bool(re.match(r'[+-]?\d', text))
                leading = r'(?<![\w.+-])' if numeric else r'(?<![\w])' if re.match(r'\w', text) else ''
                trailing = r'(?![\w])' if re.search(r'\w$', text) else ''
                if not re.search(leading + re.escape(text) + trailing, content):
                    absent.append(token)
            result['spec_lock'] = {'total': len(tokens), 'missing': absent, 'coverage': (len(tokens) - len(absent)) / len(tokens) if tokens else 1.0}
            if absent:
                errors.append('Spec-lock thiếu token: ' + ', '.join(absent))
    except Exception as exc:
        # Verifier trả receipt fail-closed, kể cả package hỏng giữa các bước.
        errors.append(str(exc))
    result['ok'] = not errors
    result['status'] = 'pass' if result['ok'] else 'fail'
    return result

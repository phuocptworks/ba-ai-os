# SPDX-License-Identifier: MIT
"""Sinh Excel inline strings; chỉ công thức allowlist được ghi vào f."""
import math
import re
import unicodedata

from ooxml_common import NS, el, sub, xml, package, relationships, column_name
from ooxml_security import MAX_SHEET_CELLS, clean_xml_text, validate_safe_formula
from reader import cell_position

SHEET_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
STATUS = {'PASS': 3, 'OK': 3, 'DONE': 3, 'FAIL': 4, 'HIGH': 4, 'BLOCKED': 4,
          'MEDIUM': 5, 'IN_PROGRESS': 5, 'WARN': 5, 'LOW': 6, 'OPEN': 6, 'TBD': 6}


def _styles():
    root = el('s:styleSheet')
    fonts = sub(root, 's:fonts', {'count': 2})
    for color in ('0F172A', 'FFFFFF'):
        font = sub(fonts, 's:font')
        sub(font, 's:sz', {'val': 11})
        sub(font, 's:color', {'rgb': 'FF' + color})
        sub(font, 's:name', {'val': 'Calibri'})
    sub(font, 's:b')
    fills = sub(root, 's:fills', {'count': 8})
    for pattern, color in [('none', None), ('gray125', None), ('solid', '0F172A'),
                            ('solid', 'F1F5F9'), ('solid', 'DCFCE7'), ('solid', 'FEE2E2'),
                            ('solid', 'FEF3C7'), ('solid', 'E2E8F0')]:
        fill = sub(fills, 's:fill')
        pf = sub(fill, 's:patternFill', {'patternType': pattern})
        if color:
            sub(pf, 's:fgColor', {'rgb': 'FF' + color})
            sub(pf, 's:bgColor', {'indexed': 64})
    borders = sub(root, 's:borders', {'count': 1})
    border = sub(borders, 's:border')
    for side in ('left', 'right', 'top', 'bottom', 'diagonal'):
        sub(border, 's:' + side)
    base = sub(root, 's:cellStyleXfs', {'count': 1})
    sub(base, 's:xf', {'numFmtId': 0, 'fontId': 0, 'fillId': 0, 'borderId': 0})
    xfs = sub(root, 's:cellXfs', {'count': 7})
    for i, fill in enumerate((0, 2, 3, 4, 5, 6, 7)):
        xf = sub(xfs, 's:xf', {'numFmtId': 0, 'fontId': 1 if i == 1 else 0,
                              'fillId': fill, 'borderId': 0, 'xfId': 0, 'applyAlignment': 1,
                              'applyFill': 1, 'applyFont': 1})
        sub(xf, 's:alignment', {'vertical': 'top', 'wrapText': 1})
    named = sub(root, 's:cellStyles', {'count': 1})
    sub(named, 's:cellStyle', {'name': 'Normal', 'xfId': 0, 'builtinId': 0})
    return xml(root)


def merge_bounds(reference):
    pieces = reference.split(':')
    if len(pieces) != 2:
        raise ValueError('Merge phải có dạng A1:C2')
    r1, c1 = cell_position(pieces[0])
    r2, c2 = cell_position(pieces[1])
    if r2 < r1 or c2 < c1 or (r1 == r2 and c1 == c2):
        raise ValueError('Merge không hợp lệ')
    return r1, c1, r2, c2


def check_merges(references):
    if len(references) > 2000:
        raise ValueError('Quá nhiều merge')
    bounds = []
    for reference in references:
        item = merge_bounds(reference)
        r1, c1, r2, c2 = item
        if any(r1 <= br2 and br1 <= r2 and c1 <= bc2 and bc1 <= c2 for br1, bc1, br2, bc2 in bounds):
            raise ValueError('Merge chồng lấn')
        bounds.append(item)
    return bounds


def _width(value):
    text = clean_xml_text(value)
    return max((sum(2 if unicodedata.east_asian_width(c) in {'W', 'F'} else 1 for c in line)
                for line in text.split('\n')), default=0)


def write_xlsx(spec):
    if not isinstance(spec, dict) or not isinstance(spec.get('sheets'), list) or not spec['sheets']:
        raise ValueError('XLSX spec cần sheets không rỗng')
    if len(spec['sheets']) > 100:
        raise ValueError('Tối đa 100 sheet')
    parts, overrides, rels, names = {'xl/styles.xml': _styles()}, {}, [], set()
    root = el('s:workbook')
    sheets = sub(root, 's:sheets')
    total = 0
    for idx, sheet in enumerate(spec['sheets'], 1):
        name = re.sub(r'[:\\/*?\[\]]', '', clean_xml_text(sheet.get('name', 'Sheet'))).strip().strip("'")[:31] or 'Sheet'
        base, suffix = name, 2
        while name.casefold() in names:
            tail = ' (' + str(suffix) + ')'
            name, suffix = base[:31 - len(tail)] + tail, suffix + 1
        names.add(name.casefold())
        sub(sheets, 's:sheet', {'name': name, 'sheetId': idx, 'r:id': 'rId' + str(idx)})
        rels.append(('rId' + str(idx), 'worksheet', f'worksheets/sheet{idx}.xml'))
        headers, rows = sheet.get('headers', []), sheet.get('rows', [])
        if not isinstance(headers, list) or not isinstance(rows, list) or any(not isinstance(row, list) for row in rows):
            raise ValueError('headers và rows phải là list')
        matrix = ([headers] if headers else []) + rows
        total += sum(len(row) for row in matrix)
        if total > MAX_SHEET_CELLS or len(matrix) > 1048576:
            raise ValueError('Workbook vượt giới hạn số cell')
        width = max((len(row) for row in matrix), default=1)
        if width > 16384:
            raise ValueError('Sheet vượt giới hạn cột')
        merges = sheet.get('merges', [])
        bounds = check_merges(merges)
        worksheet = el('s:worksheet')
        view = sub(sub(worksheet, 's:sheetViews'), 's:sheetView', {'workbookViewId': 0})
        if headers:
            sub(view, 's:pane', {'ySplit': 1, 'topLeftCell': 'A2', 'activePane': 'bottomLeft', 'state': 'frozen'})
        sub(worksheet, 's:sheetFormatPr', {'defaultRowHeight': 15})
        cols = sub(worksheet, 's:cols')
        for col in range(width):
            estimate = max((_width(row[col]) for row in matrix if col < len(row)), default=8)
            sub(cols, 's:col', {'min': col + 1, 'max': col + 1, 'width': min(60, max(10, estimate + 2)), 'customWidth': 1})
        data = sub(worksheet, 's:sheetData')
        for ri, values in enumerate(matrix, 1):
            row = sub(data, 's:row', {'r': ri})
            for ci, value in enumerate(values, 1):
                if any(r1 <= ri <= r2 and c1 <= ci <= c2 and (ri, ci) != (r1, c1) for r1, c1, r2, c2 in bounds):
                    if value not in ('', None):
                        raise ValueError('Chỉ cell đầu merge được có giá trị')
                    continue
                style = 1 if ri == 1 and headers else STATUS.get(str(value).upper(), 2 if ri % 2 == 0 else 0)
                attrs = {'r': column_name(ci) + str(ri), 's': style}
                if isinstance(value, dict):
                    if set(value) != {'formula'}:
                        raise ValueError('Cell object chỉ hỗ trợ formula')
                    cell = sub(row, 's:c', attrs)
                    sub(cell, 's:f', text=validate_safe_formula(value['formula']))
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    if not math.isfinite(value):
                        raise ValueError('Số phải hữu hạn')
                    sub(sub(row, 's:c', attrs), 's:v', text=value)
                else:
                    cell = sub(row, 's:c', dict(attrs, t='inlineStr'))
                    text = sub(sub(cell, 's:is'), 's:t', text='' if value is None else value)
                    text.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
        if headers:
            sub(worksheet, 's:autoFilter', {'ref': 'A1:' + column_name(width) + str(max(1, len(matrix)))})
        if merges:
            merged = sub(worksheet, 's:mergeCells', {'count': len(merges)})
            for reference in merges:
                sub(merged, 's:mergeCell', {'ref': reference})
        namepart = f'xl/worksheets/sheet{idx}.xml'
        parts[namepart] = xml(worksheet)
        overrides[namepart] = SHEET_TYPE + 'worksheet+xml'
    sub(root, 's:calcPr', {'calcId': 191029, 'fullCalcOnLoad': 1})
    parts['xl/workbook.xml'] = xml(root)
    parts['xl/_rels/workbook.xml.rels'] = relationships(rels + [('rIdStyles', 'styles', 'styles.xml')])
    overrides.update({'xl/workbook.xml': SHEET_TYPE + 'sheet.main+xml', 'xl/styles.xml': SHEET_TYPE + 'styles+xml'})
    return package(parts, overrides, spec.get('title', ''), spec.get('timestamp'))


def build_audit_workbook_spec(audit_json):
    if not isinstance(audit_json, dict):
        raise ValueError('Audit phải là object')
    findings = audit_json.get('findings', audit_json.get('items', []))
    if not isinstance(findings, list) or any(not isinstance(f, dict) for f in findings):
        raise ValueError('findings phải là list object')
    fields = ['id', 'severity', 'field', 'message']
    fields += sorted({k for f in findings for k in f} - set(fields))
    def value(v):
        if isinstance(v, (list, dict)):
            import json
            return json.dumps(v, ensure_ascii=False, sort_keys=True)
        return '' if v is None else v
    partial = bool(audit_json.get('partial') or audit_json.get('status') == 'partial' or
                   audit_json.get('pagination_complete') is False or audit_json.get('unassessable_fields'))
    note = audit_json.get('coverage_note') or ('Chưa đủ dữ liệu; cần xem Coverage_and_Limits.' if partial else 'Phạm vi theo dữ liệu audit đầu vào.')
    end = max(2, len(findings) + 1)
    summary = [['audit_ready', audit_json.get('audit_ready') is True and not partial and not audit_json.get('missing_fields')],
               ['coverage_note', note], ['partial', partial],
               ['Findings', {'formula': f'COUNTA(Findings!A2:A{end})'}],
               ['HIGH', {'formula': f'COUNTIF(Findings!B2:B{end},"HIGH")'}]]
    summary.extend([[key, value(audit_json[key])] for key in ('status', 'pagination_complete', 'fetched_count', 'total_known') if key in audit_json])
    limits = []
    for key in ('available_fields', 'missing_fields', 'unassessable_fields'):
        data = audit_json.get(key, [])
        if not isinstance(data, (list, dict)):
            data = [data]
        limits.extend([[key, value(item)] for item in data] or [[key, '']])
    return {'title': 'Audit', 'sheets': [
        {'name': 'Summary', 'headers': ['Metric', 'Value'], 'rows': summary},
        {'name': 'Findings', 'headers': fields, 'rows': [[value(f.get(k)) for k in fields] for f in findings]},
        {'name': 'Coverage_and_Limits', 'headers': ['Coverage', 'Field'], 'rows': limits}]}

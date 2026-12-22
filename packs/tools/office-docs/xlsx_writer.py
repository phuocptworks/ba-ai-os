# SPDX-License-Identifier: MIT
"""Sinh Excel inline strings; chỉ công thức allowlist được ghi vào f."""
import json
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


def _cell(value):
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return '' if value is None else value


def _is_blank(value):
    # Cùng quy tắc ô trống với contract.evaluate_audit_readiness.
    return value is None or isinstance(value, str) and not value.strip()


def _derive_findings(audit, items, fields_only):
    """Dựng finding từ kết quả đã đánh giá trong envelope; không gán severity.

    Trả (findings, summary, limits). Item không có lỗi không phải finding.
    """
    assessments = audit.get('field_assessments') or {}
    if not isinstance(assessments, dict) or not assessments:
        return [], [['Đánh giá', 'Chưa có kết quả audit; xem status, coverage_note hoặc chạy lệnh audit']], []
    found, summary, limits = [], [], []

    def locate(item_id, status=None):
        # ID có thể trùng; ưu tiên dòng khớp cả status để không gán nhầm tiêu đề.
        same = [(n, item) for n, item in enumerate(items, 1) if str(item.get('id')).strip() == str(item_id).strip()]
        return next((pair for pair in same if status is not None and pair[1].get('status') == status), same[0])

    def add(position, item, field, message):
        if _is_blank(item.get('id')):
            message += f' (mục thứ {position}, không có ID)'
        found.append((position, {'id': item.get('id'), 'field': field, 'message': message,
                                 'title': item.get('title'), 'status': item.get('status')}))

    for field, result in assessments.items():
        if result.get('missing_value_count') is None:
            summary.append(['Thiếu ' + field, result.get('assessment') or 'Không đánh giá được'])
            continue
        blank = [(n, item) for n, item in enumerate(items, 1) if _is_blank(item.get(field))]
        summary.append(['Thiếu ' + field, len(blank)])
        for position, item in blank:
            add(position, item, field, 'Thiếu giá trị')
    if 'placeholder_values' in audit:
        for entry in audit['placeholder_values']:
            position = entry['position']
            add(position, items[position - 1], entry['field'],
                f'Giá trị giữ chỗ "{entry["value"]}", cần xác nhận')
        checked = any(a.get('missing_value_count') is not None for a in assessments.values())
        summary.append(['Giá trị giữ chỗ', len(audit['placeholder_values']) if checked else 'Không đánh giá được'])
    if 'duplicate_ids' in audit:
        duplicates = audit['duplicate_ids']
        for entry in duplicates['items']:
            position, item = locate(entry['id'])
            add(position, item, 'id', f'ID xuất hiện {entry["count"]} lần')
        assessed = duplicates['assessment'].startswith('Đã đánh giá')
        summary.append(['ID trùng', len(duplicates['items']) if assessed else duplicates['assessment']])
    stale = audit.get('stale_check')
    if isinstance(stale, dict) and not fields_only:
        active, assessment = 0, stale.get('assessment') or ''
        for entry in stale.get('stale_items', []):
            status = str(entry.get('status') or '')
            if re.sub(r'[\s-]+', '_', status.strip().casefold()) == 'in_progress':
                position, item = locate(entry.get('id'), entry.get('status'))
                add(position, item, 'updated_at', f'Chưa cập nhật {entry["age_days"]} ngày '
                    f'(ngưỡng {stale.get("stale_days")}, tính đến {stale.get("as_of")})')
                active += 1
            else:
                limits.append(['Lâu chưa cập nhật, ngoài in_progress',
                               f'{_cell(entry.get("id"))} ({status or "không có status"}, {entry["age_days"]} ngày)'])
        unassessed = assessment.startswith('Không đánh giá được (')
        summary.append(['Lâu chưa cập nhật', assessment if unassessed else active])
        limits.extend([['Ngày cập nhật không đánh giá được', _cell(i)] for i in stale.get('unassessable_ids', [])])
    # sorted ổn định: giữ thứ tự kiểm tra trong cùng một item.
    findings = [finding for _, finding in sorted(found, key=lambda pair: pair[0])]
    affected = {str(f['id']) for f in findings if not _is_blank(f['id'])}
    return findings, [['ID có finding', len(affected)]] + summary, limits


def build_audit_workbook_spec(audit_json, fields_only=False):
    if not isinstance(audit_json, dict):
        raise ValueError('Audit phải là object')
    explicit = 'findings' in audit_json
    findings, items = audit_json.get('findings', []), audit_json.get('items', [])
    for name, rows in (('findings', findings), ('items', items)):
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError(name + ' phải là list object')
    derived, extra_limits = [], []
    if explicit:
        fields = ['id', 'severity', 'field', 'message']
        fields += sorted({k for f in findings for k in f} - set(fields))
    else:
        findings, derived, extra_limits = _derive_findings(audit_json, items, fields_only)
        fields = ['id', 'field', 'message', 'title', 'status']
    partial = bool(audit_json.get('partial') or audit_json.get('status') == 'partial' or
                   audit_json.get('pagination_complete') is False or audit_json.get('unassessable_fields'))
    note = audit_json.get('coverage_note') or ('Chưa đủ dữ liệu; cần xem Coverage_and_Limits.' if partial else 'Phạm vi theo dữ liệu audit đầu vào.')
    end = max(2, len(findings) + 1)
    # Finding tự dựng luôn có message; ID có thể trống nên không dùng để đếm.
    counted = 'A' if explicit else 'C'
    summary = [['audit_ready', audit_json.get('audit_ready') is True and not partial and not audit_json.get('missing_fields')],
               ['coverage_note', note], ['partial', partial],
               ['Findings', {'formula': f'COUNTA(Findings!{counted}2:{counted}{end})'}]]
    if explicit:
        summary.append(['HIGH', {'formula': f'COUNTIF(Findings!B2:B{end},"HIGH")'}])
    summary += derived
    summary.extend([[key, _cell(audit_json[key])] for key in ('status', 'pagination_complete', 'fetched_count', 'total_known') if key in audit_json])
    limits = []
    for key in ('available_fields', 'missing_fields', 'unassessable_fields'):
        data = audit_json.get(key, [])
        if not isinstance(data, (list, dict)):
            data = [data]
        limits.extend([[key, _cell(item)] for item in data] or [[key, '']])
    sheets = [
        {'name': 'Summary', 'headers': ['Metric', 'Value'], 'rows': summary},
        {'name': 'Findings', 'headers': fields, 'rows': [[_cell(f.get(k)) for k in fields] for f in findings]},
        {'name': 'Coverage_and_Limits', 'headers': ['Coverage', 'Field'], 'rows': limits + extra_limits}]
    if items and not explicit:
        keys = list(dict.fromkeys(k for item in items for k in item))
        sheets.append({'name': 'Items', 'headers': keys, 'rows': [[_cell(item.get(k)) for k in keys] for item in items]})
    return {'title': 'Audit', 'sheets': sheets}

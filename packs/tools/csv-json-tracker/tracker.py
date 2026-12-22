# SPDX-License-Identifier: MIT
"""Tracker CSV/JSON chỉ đọc; không suy diễn coverage đầy đủ từ một trang."""
import argparse
import csv
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path
from datetime import date, datetime

# Import cục bộ hỗ trợ tên thư mục pack có dấu gạch nối qua importlib.
_spec = importlib.util.spec_from_file_location('ba_tracker_contract', Path(__file__).with_name('contract.py'))
_contract = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _contract
_spec.loader.exec_module(_contract)
Envelope = _contract.Envelope

# Có chữ nhưng chưa phải dữ liệu. Báo riêng để người dùng xác nhận, không tính là ô trống.
PLACEHOLDERS = frozenset({'tbd', 'tba', 'tbc', 'n/a', 'na', 'none', 'null', 'nil', '-', '--', '---', '–', '—',
                          '?', '??', '???', '...', '…', 'chưa có', 'chưa rõ', 'chưa xác định'})


def load(source):
    path = Path(source)
    try:
        with path.open(encoding='utf-8-sig', newline='') as stream:
            if path.suffix.lower() == '.csv':
                reader = csv.DictReader(stream)
                fields = reader.fieldnames or []
                if len(fields) != len(set(fields)):
                    raise ValueError('CSV có tên cột trùng')
                items = list(reader)
                if any(None in row for row in items):
                    raise ValueError('CSV có dòng thừa giá trị')
            elif path.suffix.lower() == '.json':
                def unique(pairs):
                    result = {}
                    for key, value in pairs:
                        if key in result:
                            raise ValueError('JSON có key trùng')
                        result[key] = value
                    return result
                items = json.load(stream, object_pairs_hook=unique)
                if not isinstance(items, list) or any(not isinstance(i, dict) for i in items):
                    raise ValueError('JSON phải là list[dict]')
                fields = sorted({key for item in items for key in item})
            else:
                return Envelope(status='unsupported', coverage_note='Chỉ hỗ trợ CSV/JSON.')
        return Envelope(status='ok' if items else 'empty', pagination_complete=True,
                        fetched_count=len(items), total_known=len(items), available_fields=fields,
                        coverage_note='Đã đọc toàn bộ file cục bộ.', items=items)
    except PermissionError:
        return Envelope(status='forbidden', coverage_note='Không có quyền đọc file.')
    except (OSError, ValueError, csv.Error):
        return Envelope(status='unknown', coverage_note='Không đọc được hoặc dữ liệu không hợp lệ.')


def list_items(source, limit=None, offset=0, required_fields=()):
    if type(offset) is not int or offset < 0 or (limit is not None and (type(limit) is not int or limit < 0)):
        raise ValueError('limit/offset phải là số nguyên không âm')
    result = load(source)
    if result.status in {'ok', 'empty'}:
        total = result.fetched_count
        result.items = result.items[offset:] if limit is None else result.items[offset:offset + limit]
        result.fetched_count = len(result.items)
        result.pagination_complete = offset == 0 and result.fetched_count == total
        if not result.pagination_complete:
            result.status = 'partial'
            result.coverage_note = 'Chỉ đọc một phần kết quả; chưa đủ coverage để audit.'
        result.missing_fields = [f for f in required_fields if f not in result.available_fields]
    return result.to_dict()


def get_item(source, item_id):
    result = load(source)
    if result.status in {'ok', 'empty'}:
        result.items = [item for item in result.items if str(item.get('id')) == str(item_id)]
        result.fetched_count = len(result.items)
        result.total_known = result.fetched_count
        result.status = 'ok' if result.items else 'empty'
        result.coverage_note = 'Đã xét toàn bộ file cho ID được yêu cầu.'
    return result.to_dict()


def search_items(source, query, limit=None, offset=0):
    if type(offset) is not int or offset < 0 or (limit is not None and (type(limit) is not int or limit < 0)):
        raise ValueError("limit/offset phải là số nguyên không âm")
    result = load(source)
    if result.status in {'ok', 'empty'}:
        result.items = [item for item in result.items if any(str(query).casefold() in str(v).casefold() for v in item.values())]
        result.fetched_count = len(result.items)
        result.total_known = result.fetched_count
        result.status = 'ok' if result.items else 'empty'
        result.coverage_note = 'Đã xét toàn bộ file cho truy vấn được yêu cầu.'
        result.items = result.items[offset:] if limit is None else result.items[offset:offset + limit]
        result.fetched_count = len(result.items)
        result.pagination_complete = offset == 0 and result.fetched_count == result.total_known
        if not result.pagination_complete:
            result.status = 'partial'
            result.coverage_note = 'Chỉ có một phần kết quả tìm kiếm.'
    return result.to_dict()


def find_placeholders(result):
    fields = [f for f, a in result['field_assessments'].items() if a['missing_value_count'] is not None]
    return [{'position': position, 'id': item.get('id'), 'field': name, 'value': item[name].strip()}
            for position, item in enumerate(result['items'], 1) for name in fields
            if isinstance(item.get(name), str) and item[name].strip().casefold() in PLACEHOLDERS]


def find_duplicate_ids(result):
    if 'id' not in result['available_fields']:
        return {'assessment': 'Không đánh giá được (thiếu cột id)', 'items': []}
    counts = Counter(str(item['id']).strip() for item in result['items']
                     if item.get('id') is not None and str(item['id']).strip())
    return {'assessment': 'Đã đánh giá trên các item được trả về',
            'items': [{'id': key, 'count': count} for key, count in counts.items() if count > 1]}


def audit_items(source, required_fields, as_of=None, stale_days=30, limit=None, offset=0):
    if type(stale_days) is not int or stale_days < 0:
        raise ValueError('stale-days phải là số nguyên không âm')
    anchor = date.fromisoformat(as_of) if as_of else None
    if anchor and anchor.isoformat() != as_of:
        raise ValueError('--as-of phải là YYYY-MM-DD')
    envelope = list_items(source, limit, offset, required_fields)
    result = _contract.evaluate_audit_readiness(envelope, required_fields)
    result['placeholder_values'] = find_placeholders(result)
    result['duplicate_ids'] = find_duplicate_ids(result)
    stale = {'as_of': as_of, 'stale_days': stale_days, 'stale_items': [], 'unassessable_ids': []}
    if 'updated_at' not in result['available_fields']:
        stale['assessment'] = 'Không đánh giá được (thiếu cột updated_at)'
    elif anchor is None:
        stale['assessment'] = 'Không đánh giá được (thiếu --as-of)'
    else:
        stale['assessment'] = 'Đã đánh giá trên các item được trả về'
        for item in result['items']:
            try:
                raw_date = str(item.get('updated_at', ''))
                updated = date.fromisoformat(raw_date) if len(raw_date) == 10 else datetime.fromisoformat(raw_date).date()
                age = (anchor - updated).days
                if age < 0:
                    raise ValueError('Ngày cập nhật sau as-of')
            except ValueError:
                stale['unassessable_ids'].append(item.get('id'))
                continue
            if age > stale_days:
                stale['stale_items'].append({'id': item.get('id'), 'age_days': age,
                                             'status': item.get('status')})
        if stale['unassessable_ids']:
            stale['assessment'] = 'Không đánh giá được một số ngày updated_at'
    result['stale_check'] = stale
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # Giữ cú pháp P1: tracker.py source [--limit N] [--offset N].
    command = argv.pop(0) if argv and argv[0] in {'list', 'audit', 'search'} else 'list'
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--offset', type=int, default=0)
    if command == 'audit':
        parser.add_argument('--require', required=True)
        parser.add_argument('--as-of')
        parser.add_argument('--stale-days', type=int, default=30)
    if command == 'search':
        parser.add_argument('--query', required=True)
    args = parser.parse_args(argv)
    try:
        if command == 'audit':
            fields = [f.strip() for f in args.require.split(',') if f.strip()]
            if not fields:
                raise ValueError('--require cần ít nhất một trường')
            value = audit_items(args.source, fields, args.as_of, args.stale_days, args.limit, args.offset)
        elif command == 'search':
            value = search_items(args.source, args.query, args.limit, args.offset)
        else:
            value = list_items(args.source, args.limit, args.offset)
        print(json.dumps(value, ensure_ascii=False, indent=2))
        return 0
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())

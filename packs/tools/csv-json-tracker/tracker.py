# SPDX-License-Identifier: MIT
"""Tracker CSV/JSON chỉ đọc; không suy diễn coverage đầy đủ từ một trang."""
import argparse
import csv
import importlib.util
import json
import sys
from pathlib import Path

# Import cục bộ hỗ trợ tên thư mục pack có dấu gạch nối qua importlib.
_spec = importlib.util.spec_from_file_location('ba_tracker_contract', Path(__file__).with_name('contract.py'))
_contract = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _contract
_spec.loader.exec_module(_contract)
Envelope = _contract.Envelope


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


def search_items(source, query):
    result = load(source)
    if result.status in {'ok', 'empty'}:
        result.items = [item for item in result.items if any(str(query).casefold() in str(v).casefold() for v in item.values())]
        result.fetched_count = len(result.items)
        result.total_known = result.fetched_count
        result.status = 'ok' if result.items else 'empty'
        result.coverage_note = 'Đã xét toàn bộ file cho truy vấn được yêu cầu.'
    return result.to_dict()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--offset', type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(list_items(args.source, args.limit, args.offset), ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()

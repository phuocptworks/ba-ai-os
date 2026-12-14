# SPDX-License-Identifier: MIT
"""Issue Tracker Semantic Contract v1; kiểm tra coverage trước kết luận audit."""
from dataclasses import asdict, dataclass, field

STATUSES = {'ok', 'partial', 'empty', 'forbidden', 'unsupported', 'unknown'}


@dataclass
class Envelope:
    status: str = 'unknown'
    pagination_complete: bool = False
    fetched_count: int = 0
    total_known: int | None = None
    available_fields: list[str] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    coverage_note: str = ''
    items: list[dict] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def evaluate_audit_readiness(envelope, required_fields):
    value = envelope.to_dict() if isinstance(envelope, Envelope) else dict(envelope)
    required = list(dict.fromkeys(required_fields))
    items = value.get('items')
    count = value.get('fetched_count')
    fields = value.get('available_fields')
    missing = value.get('missing_fields')
    valid = (isinstance(value.get('status'), str) and value.get('status') in STATUSES and type(value.get('pagination_complete')) is bool
             and type(count) is int and count >= 0
             and isinstance(items, list) and all(isinstance(i, dict) for i in items)
             and isinstance(fields, list) and all(isinstance(f, str) for f in fields)
             and isinstance(missing, list) and all(isinstance(f, str) for f in missing)
             and isinstance(value.get('coverage_note'), str)
             and (value.get('total_known') is None or
                  type(value.get('total_known')) is int and value['total_known'] >= 0))
    if valid:
        valid = (len(items) == count and not (set(fields) & set(missing))
                 and (value['total_known'] is None or count <= value['total_known'])
                 and not (value['pagination_complete'] and value['total_known'] is not None
                          and count < value['total_known'])
                 and all(set(item) <= set(fields) for item in items))
    if not valid:
        value['status'] = 'unknown'
        value['audit_ready'] = False
        value['coverage_note'] = 'Envelope không nhất quán: fetched_count/items/total_known hoặc pagination_complete không khớp.'
        value['field_assessments'] = {}
        value['unassessable_fields'] = required
        value['missing_values_by_field'] = {}
        return value
    absent = [f for f in required if f not in fields or f in missing]
    value['missing_fields'] = list(dict.fromkeys(missing + absent))
    assessments = {}
    for name in required:
        if name in absent:
            assessments[name] = {'assessment': 'Không đánh giá được (thiếu cột)', 'missing_value_count': None}
        else:
            blank = sum(item.get(name) is None or isinstance(item.get(name), str) and not item[name].strip()
                        for item in items)
            assessments[name] = {'assessment': 'Đã đánh giá giá trị', 'missing_value_count': blank}
    value['field_assessments'] = assessments
    value['unassessable_fields'] = absent
    value['missing_values_by_field'] = {f: a['missing_value_count'] for f, a in assessments.items()}
    value['audit_ready'] = (value['status'] == 'ok' and value['pagination_complete'] is True
                            and len(items) == count and not absent)
    return value

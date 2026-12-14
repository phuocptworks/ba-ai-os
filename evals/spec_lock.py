# SPDX-License-Identifier: MIT
"""So sánh token bị khóa theo từng requirement/AC ID, không gọi AI."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

ID = r'[A-Z]+-\d+'
CLAUSE = re.compile(r'^\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+)?(?:\*\*)?(' + ID + r')\b(?:\*\*)?\s*[:.\-]?\s*(.*)$')
MODAL = re.compile(r'\b(?:MUST\s+NOT|SHALL\s+NOT|MUST|SHALL|không\s+được|bắt\s+buộc|phải|cấm)\b', re.I)
SOFT = re.compile(r'\b(?:nên|có\s+thể|should|may|khoảng)\b', re.I)
NUMBER = re.compile(r'(?<!\w)[+-]?\d+(?:[.,]\d+)*(?:\s*(?:phút|giờ|ngày|tuần|tháng|năm|VND|lần|ký tự|minutes?|hours?|days?|%))?(?!\w)', re.I)


def parse_clauses(text):
    clauses = {}
    current = None
    for line in text.splitlines():
        found = CLAUSE.match(line)
        if found:
            current, body = found.groups()
            if current in clauses:
                raise ValueError('Requirement ID trùng: ' + current)
            clauses[current] = body
        elif line.lstrip().startswith('#'):
            current = None
        elif current:
            clauses[current] += '\n' + line
    if not clauses:
        raise ValueError('Không có requirement/AC ID có cấu trúc')
    return clauses


def locked_tokens(text):
    tokens = Counter()
    # Field/enum và ID được xét độc lập, rồi loại khỏi phần quét số.
    for value in re.findall(r'`[^`\n]+`', text):
        tokens['literal:' + value] += 1
    text = re.sub(r'`[^`\n]+`', '', text)
    for value in re.findall(r'\b' + ID + r'\b', text):
        tokens['id:' + value] += 1
    text = re.sub(r'\b' + ID + r'\b', '', text)
    for value in MODAL.findall(text):
        tokens['modal:' + ' '.join(value.casefold().split())] += 1
    for value in re.findall(r'<=|>=|≤|≥|<|>|=', text):
        tokens['operator:' + value] += 1
    for value in NUMBER.findall(text):
        tokens['number:' + ' '.join(value.split())] += 1
    return tokens


def validate(source, polished):
    errors = []
    try:
        before, after = parse_clauses(source), parse_clauses(polished)
    except ValueError as exc:
        return {'valid': False, 'drift_count': 1, 'errors': [str(exc)]}
    if set(before) != set(after):
        errors.append('Tập requirement/AC ID thay đổi')
    for key in sorted(set(before) & set(after)):
        left, right = locked_tokens(before[key]), locked_tokens(after[key])
        if left != right:
            errors.append({'id': key, 'lost': dict(left - right), 'added': dict(right - left)})
        soft_before = Counter(' '.join(v.casefold().split()) for v in SOFT.findall(before[key]))
        soft_after = Counter(' '.join(v.casefold().split()) for v in SOFT.findall(after[key]))
        if soft_after - soft_before:
            errors.append({'id': key, 'new_softening': dict(soft_after - soft_before)})
    return {'valid': not errors, 'drift_count': len(errors), 'errors': errors}


def golden_check(path=None):
    cases = json.loads((path or Path(__file__).with_name('spec_lock_golden.json')).read_text(encoding='utf-8'))
    return all(validate(c['source'], c['polished'])['valid'] == c['expected_valid'] for c in cases)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path)
    parser.add_argument('--polished', type=Path)
    parser.add_argument('--self-check', action='store_true')
    args = parser.parse_args(argv)
    if args.self_check:
        ok = golden_check()
        print('Spec-Lock golden: ' + ('PASS' if ok else 'FAIL'))
        return int(not ok)
    if not args.source or not args.polished:
        parser.error('Cần --source và --polished hoặc --self-check')
    result = validate(args.source.read_text(encoding='utf-8'), args.polished.read_text(encoding='utf-8'))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(not result['valid'])


if __name__ == '__main__':
    raise SystemExit(main())

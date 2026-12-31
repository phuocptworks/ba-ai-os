# SPDX-License-Identifier: MIT
"""Đối chiếu chỉ mục spec và liên kết tường minh; chỉ đọc, chạy offline."""
import argparse
import hashlib
import json
import re
import sys
from datetime import date
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath

MAX_JSON_BYTES = 1024 * 1024
MAX_DOCUMENT_BYTES = 50 * 1024 * 1024
STATUSES = ('approved', 'draft', 'open', 'deprecated')
DECISIONS = ('system_bug', 'spec_stale', 'undecided')


def _text(value, label, *, identifier=False):
    if not isinstance(value, str) or not value.strip() or (identifier and value != value.strip()):
        suffix = ', không có khoảng trắng ngoài' if identifier else ''
        raise ValueError(f'{label} phải là chuỗi không rỗng{suffix}')
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError(f"{label}: Unicode surrogate không hợp lệ") from None
    return value


@contextmanager
def _location(label, record):
    record_id = record.get("id", record.get("rule_id")) if isinstance(record, dict) else None
    suffix = f" (id={ascii(record_id)})" if record_id is not None else ""
    try:
        yield
    except (ValueError, RuntimeError) as exc:
        raise ValueError(f"{label}{suffix}: {exc}") from None


def _object(value, label, allowed, required=()):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise ValueError(f'{label}: sai khóa hoặc thiếu khóa bắt buộc')
    return value


def _array(value, label):
    if not isinstance(value, list):
        raise ValueError(f'{label} phải là danh sách')
    return value


def _strings(value, label):
    result = [_text(item, f"{label}[{i}]", identifier=True) for i, item in enumerate(_array(value, label))]
    if len(set(result)) != len(result):
        raise ValueError(f'{label} có giá trị trùng')
    return result


def _json(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_JSON_BYTES + 1)
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError('JSON vượt giới hạn 1 MiB')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'JSON có khóa trùng: {ascii(key)}')
            result[key] = value
        return result
    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('JSON có số không hữu hạn')))


def _document_path(base, value):
    value = _text(value, 'document.path')
    # Dùng cùng quy tắc trên Linux/Windows, không đọc qua symlink ra ngoài dự án.
    windows = PureWindowsPath(value)
    if '\\' in value or windows.drive or windows.root or Path(value).is_absolute() or '..' in Path(value).parts:
        raise ValueError('document.path phải tương đối với index, dùng dấu / và không có ..')
    target = base / value
    if not target.resolve().is_relative_to(base):
        raise ValueError('document.path nằm ngoài thư mục index')
    return target


def _digest(path):
    total = 0
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(65536):
            total += len(chunk)
            if total > MAX_DOCUMENT_BYTES:
                raise ValueError('Tài liệu vượt giới hạn 50 MiB')
            digest.update(chunk)
    return digest.hexdigest()


def _check(index_path, trace_path):
    index_path = Path(index_path)
    index = _object(_json(index_path), 'index',
                    ('schema_version', 'documents', 'testcases', 'artifacts', 'observations'),
                    ('schema_version', 'documents'))
    if type(index['schema_version']) is not int or index['schema_version'] != 1:
        raise ValueError('schema_version phải là 1')
    documents, rules, findings, not_checked = {}, {}, [], []
    statuses = {status: [] for status in STATUSES}
    def finding(code, ref, message, **extra):
        findings.append(dict(code=code, ref=ref, message=message, **extra))

    for document_index, document in enumerate(_array(index['documents'], 'documents')):
        with _location(f"documents[{document_index}]", document):
            _object(document, 'document', ('id', 'path', 'version', 'sha256', 'sections', 'rules'),
                    ('id', 'path', 'version', 'rules'))
            doc_id = _text(document['id'], 'document.id', identifier=True)
            if doc_id in documents:
                raise ValueError(f'document.id trùng: {doc_id}')
            _text(document['version'], 'document.version', identifier=True)
            sections = _strings(document.get('sections', []), 'document.sections')
            path = _document_path(index_path.resolve().parent, document['path'])
            if not path.is_file():
                raise ValueError(f'Không tìm thấy tài liệu: {document["path"]}')
            recorded = document.get('sha256')
            if 'sha256' in document:
                if not isinstance(recorded, str) or not re.fullmatch(r'[a-fA-F0-9]{64}', recorded):
                    raise ValueError('sha256 phải gồm 64 ký tự hex')
                if _digest(path) != recorded.lower():
                    finding('hash_drift', doc_id, 'SHA-256 khác chỉ mục; cần kiểm tra thay đổi tài liệu')
            else:
                not_checked.append(dict(ref=doc_id, what='hash', reason='Chưa khai báo sha256'))
            documents[doc_id] = document
            for rule_index, rule in enumerate(_array(document['rules'], 'document.rules')):
                with _location(f"rules[{rule_index}]", rule):
                    _object(rule, 'rule', ('id', 'status', 'section'), ('id', 'status'))
                    rule_id = _text(rule['id'], 'rule.id', identifier=True)
                    if rule_id in rules:
                        raise ValueError(f'rule.id trùng giữa các tài liệu: {rule_id}')
                    if not isinstance(rule['status'], str) or rule['status'] not in STATUSES:
                        raise ValueError('rule.status phải là approved, draft, open hoặc deprecated')
                    if 'section' in rule:
                        section = _text(rule['section'], 'rule.section', identifier=True)
                        if section not in sections:
                            finding('unknown_ref', rule_id, 'Mục spec/HLS không có trong chỉ mục',
                                    document_id=doc_id, section=section)
                    rules[rule_id] = (doc_id, rule)
                    statuses[rule['status']].append(rule_id)

    if not documents:
        raise ValueError('documents phải có ít nhất một tài liệu')
    trace = index
    if trace_path is not None:
        # File bổ sung cho phép gộp nhiều bộ test, giữ nguyên mọi bản ghi để tìm ID trùng.
        extra = _object(_json(trace_path), 'trace', ('testcases', 'artifacts', 'observations'))
        trace = {key: _array(index.get(key, []), key) + _array(extra.get(key, []), key)
                 for key in ('testcases', 'artifacts', 'observations')}

    covered, seen = set(), {}
    def references(item, ref, rule_ids):
        for rule_id in rule_ids:
            if rule_id not in rules:
                finding('unknown_ref', ref, 'Mã quy tắc/AC không tồn tại', rule_id=rule_id)
        for ref_index, spec_ref in enumerate(_array(item.get('spec_refs', []), 'spec_refs')):
            with _location(f"spec_refs[{ref_index}]", spec_ref):
                _object(spec_ref, 'spec_ref', ('document_id', 'version', 'section'), ('document_id', 'version'))
                doc_id = _text(spec_ref['document_id'], 'spec_ref.document_id', identifier=True)
                version = _text(spec_ref['version'], 'spec_ref.version', identifier=True)
                if 'section' in spec_ref:
                    _text(spec_ref['section'], 'spec_ref.section', identifier=True)
                if doc_id not in documents:
                    finding('unknown_ref', ref, 'Tài liệu không tồn tại', document_id=doc_id)
                    continue
                doc = documents[doc_id]
                if version != doc['version']:
                    finding('stale_version', ref, 'Phiên bản dẫn chiếu khác bản gốc; cần đối chiếu',
                            document_id=doc_id, cited_version=version, canonical_version=doc['version'])
                if 'section' in spec_ref and spec_ref['section'] not in doc.get('sections', []):
                    finding('unknown_ref', ref, 'Mục spec/HLS không có trong chỉ mục',
                            document_id=doc_id, section=spec_ref['section'])

    for kind in ('testcases', 'artifacts', 'observations'):
        for position, item in enumerate(_array(trace.get(kind, []), kind), 1):
            with _location(f"{kind}[{position - 1}]", item):
                common = ('id', 'rule_ids', 'spec_refs')
                if kind == 'testcases':
                    _object(item, kind, (*common, 'content'), ('id', 'content'))
                    ref = _text(item['id'], 'testcase.id', identifier=True)
                    _text(item['content'], 'testcase.content')
                elif kind == 'artifacts':
                    _object(item, kind, (*common, 'kind'), ('id', 'kind'))
                    ref = _text(item['id'], 'artifact.id', identifier=True)
                    if item['kind'] not in ('api', 'ui', 'other'):
                        raise ValueError('artifact.kind phải là api, ui hoặc other')
                else:
                    _object(item, kind, ('id', 'rule_id', 'spec_refs', 'environment', 'date',
                                         'observed_result', 'matches_spec', 'decision'),
                            ('rule_id', 'environment', 'date', 'observed_result', 'matches_spec'))
                    ref = _text(item.get('id', f'observation-{position}'), 'observation.id', identifier=True)
                    for key in ('rule_id', 'environment', 'date', 'observed_result'):
                        _text(item[key], 'observation.' + key, identifier=(key == 'rule_id'))
                    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', item['date']):
                        raise ValueError('observation.date phải là YYYY-MM-DD')
                    date.fromisoformat(item['date'])
                    if type(item['matches_spec']) is not bool:
                        raise ValueError('matches_spec phải là boolean')
                    if 'decision' in item and item['decision'] not in DECISIONS:
                        raise ValueError('decision phải là system_bug, spec_stale hoặc undecided')
                rule_ids = ([item['rule_id']] if kind == 'observations' else
                            _strings(item.get('rule_ids', []), kind + '.rule_ids'))
                references(item, ref, rule_ids)
                if kind == 'testcases':
                    if not rule_ids:
                        finding('missing_rule_id', ref, 'Chưa ghi mã quy tắc/BR/AC; chưa thể kết luận độ bao phủ')
                    normalized_content = item['content'].strip()
                    if ref in seen:
                        finding('duplicate_id', ref, 'Mã testcase trùng trong bộ test')
                        if normalized_content != seen[ref]:
                            finding('reused_id_changed_content', ref, 'Mã testcase dùng lại với nội dung khác')
                    else:
                        seen[ref] = normalized_content
                    covered.update(rule_id for rule_id in rule_ids if rule_id in rules)
                elif kind == 'observations' and not item['matches_spec']:
                    decision = item.get('decision', 'undecided')
                    finding('observed_divergence', ref, 'Kết quả quan sát lệch spec; cần phân loại quyết định',
                            rule_id=item['rule_id'], environment=item['environment'], date=item['date'],
                            observed_result=item['observed_result'], decision=decision,
                            requires_decision=(decision == 'undecided'))

    if not statuses['approved']:
        not_checked.append(dict(what='coverage', reason='không có rule approved để kiểm coverage'))
    for rule_id in statuses['approved']:
        if rule_id not in covered:
            finding('missing_coverage', rule_id, 'Quy tắc/AC approved chưa có testcase dẫn chiếu',
                    rule_status='approved')
    not_checked.append(dict(what='semantics_and_execution',
                            reason='Chỉ kiểm liên kết đã ghi; không xác nhận nội dung hoặc testcase đã chạy, không gọi API'))
    return dict(status='findings' if findings else 'ok', findings=findings,
                rules_by_status=statuses, not_checked=not_checked,
                summary=dict(documents=len(documents), rules=len(rules),
                             testcases=len(trace.get('testcases', [])),
                             approved_rules=len(statuses['approved']),
                             linked_approved_rules=len(covered.intersection(statuses['approved']))))


def check_trace(index_path, trace_path=None):
    """Trả JSON-compatible receipt; invalid/error không bị coi là kiểm tra đạt."""
    try:
        return _check(index_path, trace_path)
    except (ValueError, RuntimeError) as exc:
        return dict(status='invalid', message=str(exc))
    except OSError as exc:
        return dict(status='error', message=str(exc))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Kiểm truy vết spec offline, chỉ đọc')
    parser.add_argument('--index', type=Path, required=True)
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args(argv)
    result = check_trace(args.index, args.trace)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result['status'] != 'ok')


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    raise SystemExit(main())

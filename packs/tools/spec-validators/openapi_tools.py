# SPDX-License-Identifier: MIT
"""OpenAPI JSON: kiểm tra cấu trúc, reference nội bộ và field mapping."""
import json
import re
from pathlib import Path

METHODS = {'get', 'put', 'post', 'delete', 'options', 'head', 'patch', 'trace'}
MAX_REF_DEPTH = 16


def load_openapi(path):
    path = Path(path)
    if path.suffix.lower() in {'.yaml', '.yml'}:
        return None, {'status': 'unsupported', 'message': 'Hãy chuyển YAML sang JSON trước; chỉ hỗ trợ OpenAPI JSON.'}
    try:
        return json.loads(path.read_text(encoding='utf-8')), None
    except (json.JSONDecodeError, UnicodeError):
        return None, {'status': 'unsupported', 'message': 'Cú pháp không phải JSON; hãy chuyển YAML sang JSON trước.'}


def pointer(document, reference):
    if not isinstance(reference, str) or not reference.startswith('#/'):
        raise ValueError('External $ref không được tải')
    node = document
    for key in reference[2:].split('/'):
        key = key.replace('~1', '/').replace('~0', '~')
        if isinstance(node, list):
            if not re.fullmatch(r'0|[1-9][0-9]*', key):
                raise ValueError('$ref array index không hợp lệ: ' + reference)
            index = int(key)
            if index >= len(node):
                raise ValueError('$ref không tồn tại: ' + reference)
            node = node[index]
        elif isinstance(node, dict) and key in node:
            node = node[key]
        else:
            raise ValueError('$ref không tồn tại: ' + reference)
    return node


def resolve(document, node, seen=()):
    if not isinstance(node, dict):
        raise ValueError('Object OpenAPI không hợp lệ')
    if '$ref' not in node:
        return node
    ref = node['$ref']
    if len(seen) >= MAX_REF_DEPTH or ref in seen:
        raise ValueError('$ref có cycle hoặc vượt độ sâu 16')
    result = resolve(document, pointer(document, ref), seen + (ref,))
    return dict(result, **{k: v for k, v in node.items() if k != '$ref'})


def validate_openapi(document):
    errors, warnings, unsupported = [], [], []
    if not isinstance(document, dict):
        return {'status': 'invalid', 'errors': ['OpenAPI root phải là object'], 'warnings': []}
    version = document.get('openapi', '')
    if not isinstance(version, str) or not re.fullmatch(r'3\.[01]\.\d+', version):
        errors.append('openapi phải là 3.0.x hoặc 3.1.x')
    info = document.get('info', {})
    if not isinstance(info, dict) or any(not isinstance(info.get(k), str) or not info[k].strip() for k in ('title', 'version')):
        errors.append('Thiếu info.title/info.version dạng chuỗi')
    roots = ['paths']
    if isinstance(version, str) and version.startswith('3.1.'):
        roots.append('webhooks')
    if not any(k in document for k in roots):
        errors.append('Thiếu paths hoặc webhooks cho OpenAPI 3.1')
    visited = set()
    def references(node, stack=(), depth=0):
        if depth > 128:
            errors.append('Document vượt độ sâu cấu trúc 128')
            return
        if isinstance(node, dict):
            if '$ref' in node:
                ref = node['$ref']
                if not isinstance(ref, str):
                    errors.append('$ref phải là chuỗi')
                elif not ref.startswith('#/'):
                    unsupported.append('External $ref không được tải: ' + ref)
                elif ref in stack:
                    errors.append('$ref cycle: ' + ref)
                elif len(stack) >= MAX_REF_DEPTH:
                    errors.append('$ref vượt độ sâu 16: ' + ref)
                else:
                    try:
                        target = pointer(document, ref)
                        # Cache chỉ sau khi hoàn tất; stack vẫn phát hiện cycle.
                        marker = (ref, len(stack))
                        if marker not in visited:
                            references(target, stack + (ref,), depth + 1)
                            visited.add(marker)
                    except ValueError as exc:
                        errors.append(str(exc))
            for key, value in node.items():
                if key != '$ref':
                    references(value, stack, depth + 1)
        elif isinstance(node, list):
            for value in node:
                references(value, stack, depth + 1)
    references(document)
    endpoints = 0
    for rootname in roots:
        if rootname not in document:
            continue
        paths = document[rootname]
        if not isinstance(paths, dict):
            errors.append(rootname + ' phải là object')
            continue
        for path, raw in paths.items():
            if path.startswith('x-'):
                continue
            if rootname == 'paths' and not path.startswith('/'):
                errors.append('Path phải bắt đầu bằng /: ' + path)
            try:
                item = resolve(document, raw)
            except ValueError as exc:
                if not (isinstance(raw, dict) and isinstance(raw.get('$ref'), str) and not raw['$ref'].startswith('#/')):
                    errors.append(rootname + ' ' + path + ': ' + str(exc))
                continue
            for method, operation in item.items():
                if method in {'parameters', 'summary', 'description', 'servers'} or method.startswith('x-'):
                    continue
                if method not in METHODS:
                    errors.append('HTTP method không hợp lệ: ' + method)
                    continue
                endpoints += 1
                if not isinstance(operation, dict):
                    errors.append(method + ' ' + path + ': operation phải là object')
                    continue
                label = method.upper() + ' ' + path
                if not operation.get('summary'):
                    warnings.append(label + ': thiếu summary')
                responses = operation.get('responses')
                if not isinstance(responses, dict) or not responses:
                    errors.append(label + ': thiếu responses')
                else:
                    codes = [k for k in responses if not k.startswith('x-')]
                    if not codes:
                        errors.append(label + ': thiếu response status code')
                    if any(not re.fullmatch(r'[1-5](?:[0-9]{2}|XX)|default', k) for k in codes):
                        errors.append(label + ': response status code không hợp lệ')
                    if not any(re.match(r'[45]', k) for k in codes):
                        warnings.append(label + ': thiếu 4xx/5xx error response')
                    for code in codes:
                        if not isinstance(responses[code], dict):
                            errors.append(label + ': response phải là object')
                parameters = []
                for scope in (item, operation):
                    params = scope.get('parameters', [])
                    if not isinstance(params, list):
                        errors.append(label + ': parameters phải là list')
                    else:
                        for param in params:
                            try:
                                parameters.append(resolve(document, param))
                            except ValueError:
                                pass
                effective = {(p.get('in'), p.get('name')): p for p in parameters}
                parameters = list(effective.values())
                declared = {p.get('name') for p in parameters if p.get('in') == 'path'}
                placeholders = set(re.findall(r'\{([^{}]+)\}', path)) if rootname == 'paths' else set()
                if placeholders - declared:
                    errors.append(label + ': pathParam chưa khai báo: ' + ', '.join(sorted(placeholders - declared)))
                for param in parameters:
                    if param.get('in') == 'path' and param.get('required') is not True:
                        errors.append(label + ': path parameter phải required=true')
                    if rootname == 'paths' and param.get('in') == 'path' and param.get('name') not in placeholders:
                        errors.append(label + ': path parameter không có placeholder')
    warnings.extend(unsupported)
    return {'status': 'invalid' if errors else 'unsupported' if unsupported else 'valid',
            'errors': list(dict.fromkeys(errors)), 'warnings': list(dict.fromkeys(warnings)), 'endpoints': endpoints}


def extract_field_map(document):
    validation = validate_openapi(document)
    if validation['status'] != 'valid':
        return dict(validation, message='Chỉ trích xuất khi OpenAPI JSON và reference nội bộ đã xác minh.')
    headers = ['Endpoint', 'Method', 'Direction', 'Status', 'Field', 'Type', 'Required', 'Constraints', 'UI Field', 'DB Column']
    rows = []
    constraints = {'enum', 'format', 'pattern', 'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum',
                   'minLength', 'maxLength', 'minItems', 'maxItems', 'uniqueItems', 'nullable', 'multipleOf', 'const'}
    def fields(schema, path='', required=False, depth=0):
        if depth > MAX_REF_DEPTH:
            raise ValueError('Schema field vượt độ sâu 16')
        if isinstance(schema, bool):
            yield path or '$', 'any' if schema else 'never', required, {}
            return
        schema = resolve(document, schema)
        kind = schema.get('type', 'object' if 'properties' in schema else 'unknown')
        if isinstance(kind, list):
            kind = '|'.join(kind)
        properties = schema.get('properties', {})
        compositions = [key for key in ('allOf', 'anyOf', 'oneOf') if key in schema]
        if properties:
            for name, child in properties.items():
                yield from fields(child, (path + '.' if path else '') + name, name in schema.get('required', []), depth + 1)
        if kind == 'array' and 'items' in schema:
            yield path or '$', kind, required, {k: v for k, v in schema.items() if k in constraints}
            yield from fields(schema['items'], (path or '$') + '[]', required, depth + 1)
        elif not properties and not compositions:
            yield path or '$', kind, required, {k: v for k, v in schema.items() if k in constraints}
        for key in compositions:
            for i, child in enumerate(schema[key]):
                yield from fields(child, path + (f'[{key}:{i}]' if key != 'allOf' else ''), required, depth + 1)
    def append(path, method, direction, status, schema, prefix='', required=False):
        for name, kind, needed, limits in fields(schema, prefix, required):
            rows.append([path, method.upper(), direction, status, name, kind, needed,
                         json.dumps(limits, ensure_ascii=False, sort_keys=True), 'TBD', 'TBD'])
            if len(rows) > 20000:
                raise ValueError('Field map vượt 20000 dòng')
    for rootname in ('paths', 'webhooks'):
        for path, raw in document.get(rootname, {}).items():
            if path.startswith('x-'):
                continue
            item = resolve(document, raw)
            for method in sorted(METHODS & item.keys()):
                operation = item[method]
                params = {}
                for p in item.get('parameters', []) + operation.get('parameters', []):
                    p = resolve(document, p)
                    params[(p.get('in'), p.get('name'))] = p
                for (location, name), p in params.items():
                    if 'schema' in p:
                        append(path, method, 'request:' + str(location), '', p['schema'], name, p.get('required', False))
                if 'requestBody' in operation:
                    request = resolve(document, operation['requestBody'])
                    for media, content in request.get('content', {}).items():
                        if 'schema' in content:
                            append(path, method, 'request:' + media, '', content['schema'], required=request.get('required', False))
                for status, raw_response in operation['responses'].items():
                    if status.startswith('x-'):
                        continue
                    response = resolve(document, raw_response)
                    for media, content in response.get('content', {}).items():
                        if 'schema' in content:
                            append(path, method, 'response:' + media, status, content['schema'])
    return {'title': 'Field Mapping', 'sheets': [{'name': 'Field Mapping', 'headers': headers, 'rows': rows}],
            'status': 'ok', 'warnings': validation['warnings']}

# SPDX-License-Identifier: MIT
"""Tách packaging/runtime nghiêm ngặt và áp dụng fail-closed cho tool."""
import copy
import json
from pathlib import Path

PACK_KEYS = {'name', 'version', 'license', 'provenance', 'category', 'capability',
             'default_enabled', 'requires_write_guard', 'dependencies', 'skills', 'doctor_checks'}
ADAPTER_KEYS = {'runtime', 'supports_hooks', 'read_only_tools', 'write_tools', 'mcp_servers', 'hooks', 'rule_snippets'}


def validate(pack, adapter, allow_local=False):
    if not isinstance(pack, dict) or not isinstance(adapter, dict):
        raise ValueError('Pack và adapter phải là object')
    if set(pack) != PACK_KEYS:
        raise ValueError('pack.json chỉ chứa packaging/policy keys; thiếu hoặc thừa: ' + str(sorted(set(pack) ^ PACK_KEYS)))
    if set(adapter) != ADAPTER_KEYS:
        raise ValueError('Adapter thiếu hoặc thừa runtime keys')
    for key in ['name', 'version', 'license', 'provenance', 'category', 'capability']:
        if not isinstance(pack[key], str) or not pack[key]:
            raise ValueError('Metadata chuỗi không hợp lệ: ' + key)
    if allow_local:
        if not pack['license'].strip() or pack['provenance'] not in {'original', 'local', 'internal', 'third-party'}:
            raise ValueError('License/provenance của local pack không hợp lệ')
    elif pack['license'] != 'MIT' or pack['provenance'] != 'original':
        raise ValueError('Pack chưa được cấp phép MIT/original')
    for key in ['default_enabled', 'requires_write_guard']:
        if type(pack[key]) is not bool:
            raise ValueError('Policy phải là bool: ' + key)
    for key in ['dependencies', 'skills', 'doctor_checks']:
        if not isinstance(pack[key], list) or any(not isinstance(v, str) for v in pack[key]):
            raise ValueError('Metadata phải là list[str]: ' + key)
    if not isinstance(adapter['runtime'], str) or not adapter['runtime'] or type(adapter['supports_hooks']) is not bool:
        raise ValueError('Runtime/supports_hooks không hợp lệ')
    for key in ['read_only_tools', 'write_tools', 'rule_snippets']:
        if not isinstance(adapter[key], list) or any(not isinstance(v, str) for v in adapter[key]):
            raise ValueError('Runtime phải là list[str]: ' + key)
    if not isinstance(adapter['mcp_servers'], dict) or not isinstance(adapter['hooks'], dict):
        raise ValueError('mcp_servers/hooks phải là object')
    result = copy.deepcopy(adapter)
    downgraded = pack['requires_write_guard'] and not adapter['supports_hooks']
    warnings = []
    if downgraded:
        result['write_tools'] = []
        # Binding chưa xác minh có thể cho ghi; loại bỏ khi thiếu guard.
        result['mcp_servers'] = {}
        result['hooks'] = {}
        result['rule_snippets'] = []
        warnings.append('CẢNH BÁO: runtime không có hooks; pack được hạ xuống chỉ đọc, đã loại write_tools và binding chưa xác minh.')
    return {'pack': copy.deepcopy(pack), 'adapter': result,
            'downgraded_to_readonly': downgraded, 'warnings': warnings}


def load_pack(directory, runtime='claude-code', allow_local=False):
    directory = Path(directory)
    if not isinstance(runtime, str) or Path(runtime).name != runtime or runtime in {'', '.', '..'} or '\\' in runtime:
        raise ValueError('Runtime không hợp lệ')
    pack = json.loads((directory / 'pack.json').read_text(encoding='utf-8'))
    adapter = json.loads((directory / 'adapters' / (runtime + '.json')).read_text(encoding='utf-8'))
    result = validate(pack, adapter, allow_local=allow_local)
    if adapter['runtime'] != runtime or pack['name'] != directory.name:
        raise ValueError('Tên pack/runtime không khớp đường dẫn')
    return result

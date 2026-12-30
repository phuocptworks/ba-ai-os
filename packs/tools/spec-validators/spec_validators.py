# SPDX-License-Identifier: MIT
"""CLI validator và prototype offline không cần package ngoài."""
import sys
sys.dont_write_bytecode = True
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'):
        _stream.reconfigure(encoding='utf-8')

import argparse
import json
import os
import tempfile
from pathlib import Path

from openapi_tools import load_openapi, validate_openapi, extract_field_map
from mermaid_tools import validate_mermaid, diagram_html
from diagram_checker import check_diagram
from trace_checker import check_trace
from wireframe import build_wireframe


def atomic_output(path, content, force=False):
    path = Path(path)
    if path.is_symlink() or path.exists() and not force:
        raise ValueError('Output tồn tại hoặc là symlink; cần --force cho file thực')
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.spec-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if not force and path.exists():
            raise ValueError('Output vừa xuất hiện; từ chối ghi đè')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main(argv=None):
    parser = argparse.ArgumentParser(description='OpenAPI JSON, Mermaid lint và wireframe offline')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('validate-openapi', 'extract-field-map', 'validate-mermaid'):
        cmd = commands.add_parser(name)
        cmd.add_argument('file', type=Path)
        if name == 'extract-field-map':
            cmd.add_argument('--output', type=Path)
    for name in ('diagram-html', 'build-wireframe'):
        cmd = commands.add_parser(name)
        cmd.add_argument('--input', type=Path, required=True)
        cmd.add_argument('--output', type=Path, required=True)
        cmd.add_argument('--force', action='store_true')
    check_cmd = commands.add_parser('check-diagram')
    check_cmd.add_argument('--input', type=Path, required=True)
    check_cmd.add_argument('--requirements', type=Path, required=True)
    check_cmd.add_argument('--source', type=Path)
    trace_cmd = commands.add_parser('check-trace')
    trace_cmd.add_argument('--index', type=Path, required=True)
    trace_cmd.add_argument('--trace', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command in {'validate-openapi', 'extract-field-map'}:
            document, unsupported = load_openapi(args.file)
            result = unsupported or (validate_openapi(document) if args.command == 'validate-openapi' else extract_field_map(document))
            if args.command == 'extract-field-map' and args.output and result['status'] == 'ok':
                atomic_output(args.output, json.dumps(result, ensure_ascii=False, indent=2) + '\n')
                result = {'status': 'ok', 'output': str(args.output), 'rows': len(result['sheets'][0]['rows']), 'warnings': result['warnings']}
        elif args.command == 'validate-mermaid':
            result = validate_mermaid(args.file)
        elif args.command == 'diagram-html':
            content, validation = diagram_html(args.input)
            atomic_output(args.output, content, args.force)
            result = {'status': 'ok', 'output': str(args.output), 'lint_status': validation['status'], 'bytes': len(content.encode('utf-8'))}
        elif args.command == 'check-diagram':
            result = check_diagram(args.input, args.requirements, args.source)
        elif args.command == 'check-trace':
            result = check_trace(args.index, args.trace)
        else:
            content = build_wireframe(json.loads(args.input.read_text(encoding='utf-8')))
            atomic_output(args.output, content, args.force)
            result = {'status': 'ok', 'output': str(args.output), 'bytes': len(content.encode('utf-8'))}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(result['status'] in {'findings', 'invalid', 'error'})
    except Exception as exc:
        print(json.dumps({'status': 'error', 'message': str(exc)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

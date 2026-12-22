# SPDX-License-Identifier: MIT
"""CLI Office stdlib, receipt JSON UTF-8 và ghi file nguyên tử."""
import sys
sys.dont_write_bytecode = True
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'):
        _stream.reconfigure(encoding='utf-8')

import argparse
import csv
import io
import json
import tempfile
from pathlib import Path

from ooxml_common import atomic_output
from ooxml_security import csv_safe_cell
from reader import read_office, read_xlsx_table
from docx_writer import write_docx, parse_markdown
from xlsx_writer import write_xlsx, build_audit_workbook_spec
from pptx_writer import write_pptx
from verifier import verify_office, _content_text
from to_markdown import convert, add_arguments, MissingConverter


def main(argv=None):
    parser = argparse.ArgumentParser(description='Office OOXML đọc, ghi, kiểm tra bằng Python stdlib')
    commands = parser.add_subparsers(dest='command', required=True)
    add_arguments(commands.add_parser('to-md'))
    read = commands.add_parser('read')
    read.add_argument('file', type=Path)
    read.add_argument('--format', choices=['json', 'markdown'], default='json')
    table = commands.add_parser('read-table')
    table.add_argument('file', type=Path)
    table.add_argument('--sheet')
    table.add_argument('--to-csv', type=Path, required=True)
    table.add_argument('--force', action='store_true')
    for name in ('write-docx', 'write-xlsx', 'write-pptx', 'audit-to-xlsx'):
        cmd = commands.add_parser(name)
        if name == 'write-docx':
            source = cmd.add_mutually_exclusive_group(required=True)
            source.add_argument('--input', type=Path)
            source.add_argument('--from-markdown', type=Path)
            cmd.add_argument('--title')
        else:
            cmd.add_argument('--input', type=Path, required=True)
        cmd.add_argument('--output', type=Path, required=True)
        cmd.add_argument('--force', action='store_true')
        if name == 'audit-to-xlsx':
            cmd.add_argument('--fields-only', action='store_true',
                             help='Chỉ báo các trường được yêu cầu, bỏ phần lâu chưa cập nhật')
    verify = commands.add_parser('verify')
    verify.add_argument('file', type=Path)
    verify.add_argument('--spec-lock-source', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'to-md':
            result = convert(args.file, args.out_dir, args.max_rows, args.stdlib_only, args.force)
        elif args.command == 'read':
            result = read_office(args.file)
            if args.format == 'markdown':
                result = {'status': 'ok', 'markdown': _content_text(result), 'warnings': result['warnings']}
        elif args.command == 'verify':
            result = verify_office(args.file, args.spec_lock_source)
        elif args.command == 'read-table':
            headers, rows, meta = read_xlsx_table(args.file, args.sheet)
            stream = io.StringIO(newline='')
            writer = csv.writer(stream)
            writer.writerow([csv_safe_cell(v) for v in headers])
            writer.writerows([[csv_safe_cell(v) for v in row] for row in rows])
            atomic_output(args.to_csv, stream.getvalue().encode('utf-8-sig'), args.force)
            result = {'status': 'ok', 'output': str(args.to_csv), 'rows': len(rows), 'meta': meta}
        else:
            if args.command == 'write-docx' and args.from_markdown:
                spec = parse_markdown(args.from_markdown.read_text(encoding='utf-8'))
            else:
                spec = json.loads(args.input.read_text(encoding='utf-8'))
            if args.command == 'write-docx' and args.title:
                spec['title'] = args.title
            if args.command == 'audit-to-xlsx':
                spec = build_audit_workbook_spec(spec, args.fields_only)
            kind = 'xlsx' if args.command == 'audit-to-xlsx' else args.command.removeprefix('write-')
            if args.output.suffix.lower() != '.' + kind:
                raise ValueError('Phần mở rộng output không khớp định dạng')
            data = {'docx': write_docx, 'xlsx': write_xlsx, 'pptx': write_pptx}[kind](spec)
            with tempfile.TemporaryDirectory(prefix='office-verify-') as tmp:
                path = Path(tmp) / ('output.' + kind)
                path.write_bytes(data)
                verification = verify_office(path)
                if not verification['ok']:
                    raise ValueError('Readback thất bại: ' + '; '.join(verification['errors']))
            atomic_output(args.output, data, args.force)
            result = {'status': 'ok', 'output': str(args.output), 'bytes': len(data),
                      'metrics': verification['metrics'], 'warnings': verification['warnings']}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(result.get('status') in {'fail', 'error'})
    except Exception as exc:
        print(json.dumps({'status': 'missing_converter' if isinstance(exc, MissingConverter) else 'error', 'message': str(exc)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

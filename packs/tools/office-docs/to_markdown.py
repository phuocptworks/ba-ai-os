# SPDX-License-Identifier: MIT
"""Chuyển tài liệu sang Markdown có cache nội dung, không cần dependency bắt buộc."""
import sys
sys.dont_write_bytecode = True
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

import argparse
import csv
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser

from ooxml_common import atomic_output
from reader import read_office

NATIVE = {'.docx', '.xlsx', '.pptx', '.html', '.htm', '.csv', '.tsv', '.json'}
EXTENDED = {'.pdf', '.doc', '.xls', '.xlsb', '.ppt', '.epub', '.rtf', '.odt', '.msg'}
INSTALL = 'pip install --user "markitdown[pdf,docx,xlsx,pptx]"'
UPSTREAM = 'https://github.com/microsoft/markitdown'
MAX_COLUMNS = 64


class MissingConverter(ValueError):
    pass


def markitdown_command():
    cli = shutil.which('markitdown')
    if cli:
        return [cli]
    try:
        if importlib.util.find_spec('markitdown') is not None:
            return [sys.executable, '-m', 'markitdown']
    except (ValueError, ImportError):
        pass
    return None


def run_converter(command):
    # Converter tùy chọn có thể tạo file phụ; giữ mọi output phụ trong thư mục tạm.
    with tempfile.TemporaryDirectory(prefix='ba-converter-') as directory:
        return subprocess.run(command, cwd=directory,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'),
                              capture_output=True, encoding='utf-8', errors='replace', timeout=60)


def cell(value):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    return str('' if value is None else value).replace('\\', '\\\\').replace('|', '\\|').replace('\r', '').replace('\n', '<br>')


def table(rows, max_rows, total=None):
    """Hàng đầu là header; giới hạn cả chiều rộng lẫn số hàng preview."""
    rows = list(rows)
    if not rows:
        return '_Bảng rỗng._\n'
    width = min(MAX_COLUMNS, max(map(len, rows)))
    if not width:
        return '_Bảng rỗng._\n'
    def line(row):
        return '| ' + ' | '.join(cell(row[i]) if i < len(row) else '' for i in range(width)) + ' |'
    lines = [line(rows[0]), '| ' + ' | '.join(['---'] * width) + ' |']
    lines.extend(line(row) for row in rows[1:max_rows + 1])
    count = len(rows) - 1 if total is None else total
    lines.append(f'\nHiển thị {min(max_rows, len(rows) - 1)}/{count} hàng dữ liệu. Dùng tracker.py cho audit đầy đủ.')
    if any(len(row) > width for row in rows):
        lines.append(f'Preview giới hạn {MAX_COLUMNS} cột.')
    return '\n'.join(lines) + '\n'


class CompactHTML(HTMLParser):
    """Giữ cấu trúc văn bản, bỏ script/style và không tải liên kết."""
    def __init__(self, max_rows):
        super().__init__(convert_charrefs=True)
        self.parts, self.hidden, self.links = [], [], []
        self.rows, self.row, self.value = None, None, None
        self.max_rows = max_rows

    def emit(self, value):
        if self.value is not None:
            self.value.append(value)
        elif self.rows is None:
            self.parts.append(value)

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style'}:
            self.hidden.append(tag)
        if self.hidden:
            return
        attrs = dict(attrs)
        if tag == 'table' and self.rows is None:
            self.rows = []
        elif tag == 'tr' and self.rows is not None:
            self.row = []
        elif tag in {'td', 'th'} and self.row is not None:
            self.value = []
        elif re.fullmatch('h[1-6]', tag):
            self.emit('\n\n' + '#' * int(tag[1]) + ' ')
        elif tag in {'p', 'div', 'ul', 'ol', 'blockquote'}:
            self.emit('\n\n')
        elif tag == 'li':
            self.emit('\n- ')
        elif tag == 'br':
            self.emit('\n')
        elif tag == 'a':
            href = attrs.get('href', '')
            safe = not re.match(r'(?i)\s*(?:javascript|data|vbscript):', href)
            self.links.append(href if safe else '')
            if safe and href:
                self.emit('[')

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag in {'td', 'th'} and self.value is not None:
            self.row.append(''.join(self.value).strip())
            self.value = None
        elif tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag == 'table' and self.rows is not None:
            self.parts.append('\n\n' + table(self.rows, self.max_rows) + '\n')
            self.rows = None
        elif tag == 'a' and self.links:
            href = self.links.pop()
            if href:
                self.emit('](' + href.replace(' ', '%20').replace('(', '%28').replace(')', '%29') + ')')
        elif tag in {'p', 'div', 'li'} or re.fullmatch('h[1-6]', tag):
            self.emit('\n\n')

    def handle_data(self, data):
        if not self.hidden:
            self.emit(re.sub(r'\s+', ' ', data))

    def markdown(self):
        return re.sub(r'\n[ \t]*\n(?:[ \t]*\n)+', '\n\n', ''.join(self.parts)).strip()


def native_markdown(source, max_rows):
    ext = source.suffix.lower()
    warnings = []
    parts = ['# ' + source.name, '']
    if ext in {'.docx', '.xlsx', '.pptx'}:
        result = read_office(source)
        warnings.extend(result['warnings'])
        if ext == '.docx':
            for item in result['content']:
                if item['type'] == 'table':
                    parts.append(table(item['rows'], max_rows))
                else:
                    parts.append(('#' * item['heading_level'] + ' ' if item['heading_level'] else '') + item['text'])
        elif ext == '.pptx':
            for index, slide in enumerate(result['slides'], 1):
                parts.extend([f'## Slide {index}: {slide["title"]}', slide['body']])
                parts.extend(table(rows, max_rows) for rows in slide['tables'])
                if slide['notes']:
                    parts.extend(['### Notes', *slide['notes']])
        else:
            for sheet in result['sheets']:
                parts.append('## ' + sheet['name'])
                cells = sheet['cells']
                height = max((c['row'] for c in cells), default=0)
                width = min(MAX_COLUMNS, max((c['column'] for c in cells), default=0))
                rows = [[''] * width for _ in range(min(height, max_rows + 1))]
                for c in cells:
                    if c['row'] <= len(rows) and c['column'] <= width:
                        rows[c['row'] - 1][c['column'] - 1] = ('=' + c['formula']) if c['has_formula'] else c['value']
                parts.append(table(rows, max_rows, max(0, height - 1)))
                if any(c['column'] > width for c in cells):
                    warnings.append(f'Sheet {sheet["name"]}: preview giới hạn {MAX_COLUMNS} cột.')
    elif ext in {'.html', '.htm'}:
        parser = CompactHTML(max_rows)
        parser.feed(source.read_text(encoding='utf-8-sig'))
        parser.close()
        parts.append(parser.markdown())
    elif ext in {'.csv', '.tsv'}:
        with source.open(encoding='utf-8-sig', newline='') as stream:
            reader = csv.reader(stream, delimiter='\t' if ext == '.tsv' else ',')
            preview, count = [], 0
            for count, row in enumerate(reader, 1):
                if count <= max_rows + 1:
                    preview.append(row)
        parts.append(table(preview, max_rows, max(0, count - 1)))
    else:
        data = json.loads(source.read_text(encoding='utf-8-sig'))
        records = data if isinstance(data, list) else data.get('items') if isinstance(data, dict) and isinstance(data.get('items'), list) else [data]
        if records and all(isinstance(r, dict) for r in records):
            headers = list(dict.fromkeys(k for r in records for k in r))
            parts.append(table([headers] + [[r.get(k) for k in headers] for r in records[:max_rows]], max_rows, len(records)))
        else:
            parts.append(table([['Value']] + [[r] for r in records[:max_rows]], max_rows, len(records)))
    return '\n\n'.join(parts).strip() + '\n', warnings


def convert(source, out_dir=None, max_rows=200, stdlib_only=False, force=False):
    source = Path(source).resolve(strict=True)
    if not source.is_file() or source.suffix.lower() not in NATIVE | EXTENDED:
        raise ValueError('Định dạng không hỗ trợ hoặc nguồn không phải file')
    if type(max_rows) is not int or not 1 <= max_rows <= 10000:
        raise ValueError('max_rows phải trong 1..10000')
    digest = hashlib.sha256()
    with source.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    sha = digest.hexdigest()
    cache = Path(out_dir) if out_dir is not None else Path.cwd() / '.ba-os/converted'
    cache.mkdir(parents=True, exist_ok=True)
    cache = cache.resolve(strict=True)
    stem = re.sub(r'[^\w.-]+', '-', source.stem).strip('.-')[:100] or 'document'
    output = cache / f'{stem}-{sha[:8]}.md'
    if output.is_symlink() or output.resolve().parent != cache:
        raise ValueError('Cache output phải nằm trong cache_dir, không qua symlink')
    options = f'<!-- ba-ai-os:preview_rows={max_rows} stdlib_only={int(stdlib_only)} format={source.suffix.lower()} -->'
    warnings = []
    def receipt(converter, cached):
        return {'status': 'ok', 'converter': converter, 'cached': cached, 'source': str(source),
                'output': str(output), 'source_bytes': source.stat().st_size,
                'output_bytes': output.stat().st_size, 'warnings': warnings}
    if output.is_file() and not force:
        try:
            with output.open(encoding='utf-8') as stream:
                header, config = stream.readline().strip(), stream.readline().strip()
                cached_warnings = stream.readline().strip()
            match = re.fullmatch(r'<!-- ba-ai-os:source_sha256=' + sha + r' converter=(markitdown|stdlib) -->', header)
            prefix = '<!-- ba-ai-os:warnings='
            if match and config == options and cached_warnings.startswith(prefix) and cached_warnings.endswith(' -->'):
                saved = json.loads(cached_warnings[len(prefix):-4])
                if isinstance(saved, list) and all(isinstance(w, str) for w in saved):
                    warnings.extend(saved)
                    return receipt(match[1], True)
        except (UnicodeError, ValueError):
            pass  # Metadata cache hỏng được tái tạo từ nguồn.
    converter, markdown = 'stdlib', None
    command = None if stdlib_only else markitdown_command()
    if command:
        try:
            result = run_converter([*command, str(source)])
            if result.returncode == 0 and result.stdout.strip():
                converter, markdown = 'markitdown', result.stdout
            else:
                warnings.append('MarkItDown không trả nội dung; thử fallback.')
        except (OSError, subprocess.TimeoutExpired):
            warnings.append('MarkItDown không chạy được hoặc quá 60 giây; thử fallback.')
    if markdown is None:
        if source.suffix.lower() in NATIVE:
            markdown, native_warnings = native_markdown(source, max_rows)
            warnings.extend(native_warnings)
        elif source.suffix.lower() == '.pdf' and not stdlib_only and shutil.which('pdftotext'):
            try:
                result = run_converter([shutil.which('pdftotext'), str(source), '-'])
                if result.returncode == 0 and result.stdout.strip():
                    markdown = result.stdout
                    warnings.append('Dùng pdftotext fallback; không OCR hoặc giữ layout PDF.')
            except (OSError, subprocess.TimeoutExpired):
                pass
        if markdown is None:
            raise MissingConverter(f'Cần converter cho {source.suffix}; cài tùy chọn: {INSTALL}\n{UPSTREAM} (MIT). PDF scan cần OCR riêng.')
    header = f'<!-- ba-ai-os:source_sha256={sha} converter={converter} -->'
    warning_meta = '<!-- ba-ai-os:warnings=' + json.dumps(warnings, ensure_ascii=False).replace('--', '\\u002d\\u002d') + ' -->'
    content = header + '\n' + options + '\n' + warning_meta + '\n\n' + markdown.strip() + '\n'
    atomic_output(output, content.encode('utf-8'), force=True)
    return receipt(converter, False)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Chuyển tài liệu sang Markdown có SHA-256 cache')
    add_arguments(parser)
    args = parser.parse_args(argv)
    try:
        result = convert(args.file, args.out_dir, args.max_rows, args.stdlib_only, args.force)
        code = 0
    except Exception as exc:
        result = {'status': 'missing_converter' if isinstance(exc, MissingConverter) else 'error', 'message': str(exc)}
        code = 1
    print(json.dumps(result, ensure_ascii=False))
    return code


def add_arguments(parser):
    parser.add_argument('file', type=Path)
    parser.add_argument('--out-dir', type=Path)
    parser.add_argument('--max-rows', type=int, default=200)
    parser.add_argument('--stdlib-only', action='store_true')
    parser.add_argument('--force', action='store_true')


if __name__ == '__main__':
    raise SystemExit(main())

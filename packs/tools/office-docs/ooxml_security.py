# SPDX-License-Identifier: MIT
"""Biên bảo mật chung cho ZIP, XML và công thức OOXML."""
import re
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath
from xml.parsers import expat
from xml.etree import ElementTree as ET

MAX_ZIP_ENTRIES = 2000
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_XML_DEPTH = 64
MAX_SHEET_CELLS = 200_000
ZIP_FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def detect_cfb_or_invalid_zip(path):
    with Path(path).open('rb') as stream:
        magic = stream.read(8)
    if magic == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        raise ValueError('Encrypted/legacy Office CFB file is unsupported')
    if not zipfile.is_zipfile(path):
        raise ValueError('File không phải ZIP hợp lệ')


def open_safe_zip(path):
    detect_cfb_or_invalid_zip(path)
    archive = zipfile.ZipFile(path)
    try:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError('ZIP vượt giới hạn số entry')
        names = set()
        for info in infos:
            name = info.filename
            parts = name.rstrip('/').split('/')
            if (info.orig_filename != name or not name or name.startswith('/') or '\\' in name or
                    any(p in {'', '.', '..'} or ':' in p or any(ord(c) < 32 for c in p) for p in parts) or
                    PurePosixPath(name).is_absolute() or
                    ((info.external_attr >> 16) & 0o170000) == 0o120000):
                raise ValueError('ZIP chứa đường dẫn hoặc symlink không an toàn')
            normalized = unicodedata.normalize('NFC', name.rstrip('/')).casefold()
            if normalized in names:
                raise ValueError('ZIP chứa tên entry trùng hoặc collision chữ hoa/thường')
            names.add(normalized)
        total = 0
        for info in infos:
            actual = 0
            with archive.open(info) as stream:
                while chunk := stream.read(64 * 1024):
                    actual += len(chunk)
                    total += len(chunk)
                    if total > MAX_UNCOMPRESSED_BYTES:
                        raise ValueError('ZIP vượt giới hạn giải nén')
                    if actual > 1024 * 1024 and actual / max(info.compress_size, 1) > 100:
                        raise ValueError('ZIP compression ratio vượt giới hạn')
        return archive
    except Exception:
        archive.close()
        raise


def parse_safe_xml(raw_bytes):
    parser = expat.ParserCreate()
    def blocked(*args):
        raise ValueError('DTD/ENTITY bị chặn vì bảo mật')
    parser.StartDoctypeDeclHandler = blocked
    parser.EntityDeclHandler = blocked
    parser.UnparsedEntityDeclHandler = blocked
    parser.NotationDeclHandler = blocked
    depth = 0
    def start(*args):
        nonlocal depth
        depth += 1
        if depth > MAX_XML_DEPTH:
            raise ValueError('XML vượt giới hạn độ sâu')
    def end(*args):
        nonlocal depth
        depth -= 1
    parser.StartElementHandler, parser.EndElementHandler = start, end
    # Expat không hỗ trợ UTF-32 trực tiếp; giải mã BOM trước bước kiểm tra DTD.
    checked = raw_bytes
    if raw_bytes.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')):
        checked = raw_bytes.decode('utf-32')
    elif raw_bytes.startswith((b'\x00\x00\x00<', b'<\x00\x00\x00')):
        checked = raw_bytes.decode('utf-32-be' if raw_bytes[0] == 0 else 'utf-32-le')
    try:
        parser.Parse(checked, True)
        return ET.fromstring(checked)
    except (expat.ExpatError, ET.ParseError, UnicodeError) as exc:
        raise ValueError('XML không hợp lệ: ' + str(exc)) from exc


def clean_xml_text(text):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]', '',
                  unicodedata.normalize('NFC', str(text)))


def validate_safe_formula(formula_expr):
    if not isinstance(formula_expr, str) or len(formula_expr) > 8192:
        raise ValueError('Công thức phải là chuỗi tối đa 8192 ký tự')
    expression = formula_expr.strip().removeprefix('=').strip()
    # Tokenizer kết hợp recursive descent; tên lạ, DDE và dấu chấm phẩy đều fail closed.
    token = re.compile(r'\s*("[^"\r\n]*"|(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?|'
                       r"(?:'[\w .-]+'!|[A-Za-z_][A-Za-z0-9_]*!)?\$?[A-Za-z]{1,3}\$?[1-9][0-9]*|"
                       r'[A-Za-z_][A-Za-z0-9_]*|<>|<=|>=|[+*/^(),:\-<>=])', re.UNICODE)
    tokens, position = [], 0
    while position < len(expression):
        match = token.match(expression, position)
        if not match:
            raise ValueError('Công thức chứa token bị chặn')
        tokens.append(match[1])
        position = match.end()
    allowed = {'SUM', 'COUNTIF', 'COUNTA', 'COUNT', 'AVERAGE', 'MIN', 'MAX', 'IF', 'ROUND'}
    cell = re.compile(r"(?:(?:'[\w .-]+'|[A-Za-z_][A-Za-z0-9_]*)!)?\$?([A-Za-z]{1,3})\$?([1-9][0-9]*)$")
    index = 0
    def atom(depth):
        nonlocal index
        if depth > MAX_XML_DEPTH or index >= len(tokens):
            raise ValueError('Công thức quá sâu hoặc thiếu toán hạng')
        value = tokens[index]
        index += 1
        if value in {'+', '-'}:
            atom(depth + 1)
        elif value == '(':
            expr(depth + 1)
            consume(')')
        elif value.upper() in allowed:
            consume('(')
            expr(depth + 1)
            while index < len(tokens) and tokens[index] == ',':
                index += 1
                expr(depth + 1)
            consume(')')
        elif match := cell.fullmatch(value):
            column = 0
            for char in match[1].upper():
                column = column * 26 + ord(char) - 64
            if column > 16384 or int(match[2]) > 1048576:
                raise ValueError('Tham chiếu ngoài giới hạn Excel')
            if index < len(tokens) and tokens[index] == ':':
                index += 1
                if index >= len(tokens) or not cell.fullmatch(tokens[index]):
                    raise ValueError('Range không hợp lệ')
                endpoint = cell.fullmatch(tokens[index])
                column = 0
                for char in endpoint[1].upper():
                    column = column * 26 + ord(char) - 64
                if column > 16384 or int(endpoint[2]) > 1048576:
                    raise ValueError('Tham chiếu ngoài giới hạn Excel')
                index += 1
        elif not (value.startswith('"') or re.fullmatch(r'(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?', value)):
            raise ValueError('Hàm hoặc tên công thức bị chặn: ' + value)
    def consume(value):
        nonlocal index
        if index >= len(tokens) or tokens[index] != value:
            raise ValueError('Cú pháp công thức không hợp lệ')
        index += 1
    def expr(depth):
        nonlocal index
        atom(depth)
        while index < len(tokens) and tokens[index] in {'+', '-', '*', '/', '^', '=', '<', '>', '<=', '>=', '<>'}:
            index += 1
            atom(depth + 1)
    expr(0)
    if index != len(tokens):
        raise ValueError('Công thức còn token chưa xác minh')
    return expression


def check_external_relationships(rels_root):
    return [r.get('Target', '') for r in rels_root if r.get('TargetMode') == 'External']


def csv_safe_cell(text):
    text = str(text)
    return "'" + text if text.startswith(('=', '+', '-', '@', '\t', '\r')) else text

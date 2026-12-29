# SPDX-License-Identifier: MIT
"""Trích nguồn Mermaid từ HTML và DOCX mà không thực thi hoặc tải nội dung ngoài."""
from __future__ import annotations

import re
import unicodedata
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from xml.parsers import expat

from mermaid_parser import (
    RawDiagram, extract_fenced_lines, read_text_checked, _FENCE_OPEN_RE,
    _FC_HEADER_RE, _ST_HEADER_RE, _SEQ_HEADER_RE, _strip_inline_comment,
    _FC_NODE_ID_RE, _FC_SHAPES, _find_closing_delim, _parse_fc_arrow,
    preprocess_lines, source_statement_hint, source_free_text, _statement_parts,
    _SEQ_NOTE_START_RE, _ST_NOTE_END_RE, _opens_state_note,
)
from mermaid_tools import CSP, HEADERS

MAX_DOCX_BYTES = 50 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000
MAX_DOCUMENT_XML_BYTES = 8 * 1024 * 1024
MAX_XML_DEPTH = 64
_W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
_WS = 'http://purl.oclc.org/ooxml/wordprocessingml/main}'
_MC = 'http://schemas.openxmlformats.org/markup-compatibility/2006}'
_AUTOCORRECT = re.compile('[\u2018\u2019\u201c\u201d\u2013\u2014\u2190-\u21ff]')
_WORD_SYMBOL = re.compile(r'⟦w:sym [^⟧]*⟧')
_RESUME_EDGE = re.compile(r'(?:--|==|-\.+-|[–—])>|---|===|~~~')
_RESUME_MESSAGE = re.compile(r'(?:-->>|->>|-->|->|--x|-x|--\)|-\))[^:]*:')
_LABEL_TEXT = re.compile(r'"[^"]*"|“[^”]*”|\[[^\]]*\]|\([^)]*\)|\{[^}]*\}|\|[^|]*\|')


def _header(text):
    first = _strip_inline_comment(text).partition(';')[0].strip()
    return any(pattern.fullmatch(first) for pattern in (_FC_HEADER_RE, _ST_HEADER_RE, _SEQ_HEADER_RE))


def _renumber(diagrams):
    for index, diagram in enumerate(diagrams, 1):
        diagram.index = index
    return diagrams


class _HTMLSources(HTMLParser):
    """Một vùng thu thập tại mỗi thời điểm; stack đóng theo chỉ mục, không quét ngược."""
    _VOID = frozenset('area base br col embed hr img input link meta param source track wbr'.split())
    _IGNORE = frozenset({'script', 'style', 'template', 'svg'})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.tags = {}
        self.ignored = 0
        self.capture = None
        self.diagrams = []
        self.preview_title = False
        self.preview_heading = False
        self.preview_csp = False
        self.preview_candidates = set()
        self.heading_parts = []

    def handle_decl(self, decl):
        if decl.strip().lower() != 'doctype html':
            raise ValueError('DTD/ENTITY trong HTML bị chặn; chỉ cho phép <!doctype html>')

    def unknown_decl(self, data):
        raise ValueError('Khai báo HTML không được hỗ trợ')

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get('class') or '').split())
        marked = bool(classes & {'mermaid', 'language-mermaid', 'lang-mermaid'})
        if not self.ignored and tag == 'meta':
            if ((attrs.get('http-equiv') or '').casefold() == 'content-security-policy' and
                    attrs.get('content') == CSP):
                self.preview_csp = True
        if tag in {'title', 'h1'} and not self.ignored:
            self.heading_parts = []
        if tag == 'svg' and self.capture is not None:
            self.capture['rendered'] = True
        if not self.ignored and tag not in self._IGNORE:
            if self.capture is None and (marked or tag == 'pre'):
                self.capture = {'depth': len(self.stack), 'line': self.getpos()[0],
                                'parts': [], 'marked': marked,
                                'source': tag == 'pre' and 'source' in classes,
                                'rendered': False}
            elif marked and self.capture is not None:
                self.capture['marked'] = True
            if tag == 'br' and self.capture is not None:
                self.capture['parts'].append((self.getpos()[0], '<br>'))
        if tag not in self._VOID:
            self.tags.setdefault(tag, []).append(len(self.stack))
            self.stack.append(tag)
            if tag in self._IGNORE:
                self.ignored += 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self._VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.ignored and self.stack and self.stack[-1] in {'title', 'h1'}:
            self.heading_parts.append(data)
        if self.capture is not None and not self.ignored:
            self.capture['parts'].append((self.getpos()[0], data))

    def _finish(self):
        capture, self.capture = self.capture, None
        if capture['rendered']:
            return
        # Ghép run HTML trước khi chia dòng để không cắt ID hoặc mũi tên.
        lines, pieces, position = [], [], capture['line']
        for lineno, text in capture['parts']:
            parts = text.split('\n')
            for offset, part in enumerate(parts):
                if not pieces:
                    position = lineno + offset
                pieces.append(part)
                if offset < len(parts) - 1:
                    lines.append((position, ''.join(pieces)))
                    pieces = []
        if pieces and pieces != ['']:
            lines.append((position, ''.join(pieces)))
        if capture['marked']:
            self.diagrams.append(RawDiagram(0, capture['line'], lines))
        elif capture['source']:
            first = next((text.strip() for _, text in lines if text.strip()), '')
            if _header(first) or HEADERS.match(first):
                self.diagrams.append(RawDiagram(0, capture['line'], lines))
            else:
                diagram = RawDiagram(0, capture['line'], lines)
                self.diagrams.append(diagram)
                self.preview_candidates.add(id(diagram))
        else:
            self.diagrams.extend(extract_fenced_lines(lines))

    def handle_endtag(self, tag):
        if tag in {'title', 'h1'} and not self.ignored:
            if ''.join(self.heading_parts).strip() == 'Offline Diagram Preview':
                if tag == 'title':
                    self.preview_title = True
                else:
                    self.preview_heading = True
        indices = self.tags.get(tag)
        if not indices:
            return
        target = indices[-1]
        while len(self.stack) > target:
            popped = self.stack.pop()
            self.tags[popped].pop()
            if popped in self._IGNORE:
                self.ignored -= 1
        if self.capture is not None and self.capture['depth'] >= target:
            self._finish()

    def finish(self):
        self.close()
        if self.capture is not None:
            self._finish()
        preview = self.preview_title and self.preview_heading and self.preview_csp
        diagrams = []
        for diagram in self.diagrams:
            if id(diagram) in self.preview_candidates and not preview:
                diagrams.extend(extract_fenced_lines(diagram.lines))
            else:
                diagrams.append(diagram)
        return _renumber(diagrams)


def _docx_paragraphs(path):
    # Không giải nén ảnh/relationship; chỉ đọc entry XML đã kiểm tra trong bộ nhớ.
    with path.open('rb') as stream:
        stream.seek(0, 2)
        if stream.tell() > MAX_DOCX_BYTES:
            raise ValueError('DOCX vượt giới hạn 50 MiB')
        stream.seek(0)
        if stream.read(8) == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
            raise ValueError('Office .doc cũ hoặc tệp mã hóa không được hỗ trợ')
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ValueError('DOCX vượt giới hạn 2000 ZIP entry')
            names = set()
            for info in infos:
                name = info.filename
                parts = name.rstrip('/').split('/')
                normalized = unicodedata.normalize('NFC', name.rstrip('/')).casefold()
                if (info.orig_filename != name or not name or name.startswith('/') or '\\' in name or
                        any(p in {'', '.', '..'} or ':' in p or any(ord(c) < 32 for c in p) for p in parts) or
                        ((info.external_attr >> 16) & 0o170000) == 0o120000 or normalized in names):
                    raise ValueError('DOCX chứa đường dẫn, symlink hoặc tên ZIP trùng không an toàn')
                if info.flag_bits & 1:
                    raise ValueError('DOCX mã hóa không được hỗ trợ')
                names.add(normalized)
            if 'word/document.xml' not in archive.namelist():
                raise ValueError('DOCX thiếu word/document.xml')
            parser = expat.ParserCreate(namespace_separator='}')
            stack, paragraphs, buffers = [], [], []
            paragraph = 0

            def blocked(*args):
                raise ValueError('DTD/ENTITY trong DOCX bị chặn vì bảo mật')

            def start(name, attrs):
                nonlocal paragraph
                if len(stack) >= MAX_XML_DEPTH:
                    raise ValueError('XML vượt giới hạn độ sâu 64')
                skip = bool(stack and stack[-1][1])
                if name in {_W + 'del', _WS + 'del', _W + 'moveFrom', _WS + 'moveFrom'}:
                    skip = True
                if name in {_MC + 'Choice', _MC + 'Fallback'} and stack and stack[-1][0] == _MC + 'AlternateContent':
                    skip = skip or stack[-1][2]
                    stack[-1][2] = True
                stack.append([name, skip, False])
                if skip:
                    return
                if name in {_W + 'p', _WS + 'p'}:
                    paragraph += 1
                    buffers.append((paragraph, []))
                elif buffers:
                    if name in {_W + 'sym', _WS + 'sym'}:
                        namespace = _W if name.startswith(_W) else _WS
                        font = attrs.get(namespace + 'font', 'chưa rõ')
                        char = attrs.get(namespace + 'char', 'chưa rõ')
                        buffers[-1][1].append(f'⟦w:sym font={font!r} char={char!r}⟧')
                    value = { _W + 'br': '\n', _W + 'cr': '\n', _W + 'tab': '\t',
                              _W + 'noBreakHyphen': '\u2011', _WS + 'br': '\n',
                              _WS + 'cr': '\n', _WS + 'tab': '\t', _WS + 'noBreakHyphen': '\u2011'}.get(name)
                    if value is not None:
                        buffers[-1][1].append(value)

            def data(value):
                if buffers and stack and not stack[-1][1] and stack[-1][0] in {_W + 't', _WS + 't'}:
                    buffers[-1][1].append(value)

            def end(name):
                if not stack[-1][1] and name in {_W + 'p', _WS + 'p'}:
                    number, pieces = buffers.pop()
                    paragraphs.append((number, ''.join(pieces)))
                stack.pop()

            parser.StartDoctypeDeclHandler = blocked
            parser.EntityDeclHandler = blocked
            parser.UnparsedEntityDeclHandler = blocked
            parser.NotationDeclHandler = blocked
            parser.ExternalEntityRefHandler = blocked
            parser.StartElementHandler, parser.EndElementHandler = start, end
            parser.CharacterDataHandler = data
            total = 0
            with archive.open('word/document.xml') as xml:
                while chunk := xml.read(64 * 1024):
                    total += len(chunk)
                    if total > MAX_DOCUMENT_XML_BYTES:
                        raise ValueError('document.xml vượt giới hạn giải nén 8 MiB')
                    parser.Parse(chunk, False)
                parser.Parse(b'', True)
            return paragraphs


def _restore_word_typography(diagram):
    """Chỉ phục hồi delimiter ở biên nhãn và mũi tên có đúng một cách đọc."""
    offsets, offset = [], 0
    for number, line in diagram.lines:
        offsets.append((offset, number))
        offset += len(line) + 1
    text = '\n'.join(line for _, line in diagram.lines)
    edits = []
    paragraph_index = 0

    def paragraph_at(pos):
        nonlocal paragraph_index
        while paragraph_index + 1 < len(offsets) and offsets[paragraph_index + 1][0] <= pos:
            paragraph_index += 1
        return offsets[paragraph_index][1]

    def fail(pos, cause):
        if diagram.error_line is None:
            diagram.error_line = paragraph_at(pos)
            diagram.error_reason = f'Đoạn {diagram.error_line}: {cause}'

    for symbol in _WORD_SYMBOL.finditer(text):
        fail(symbol.start(), f'ký hiệu Word {symbol[0]}; không thể xác định cú pháp Mermaid từ font symbol')
    if diagram.error_line is not None:
        return
    if not _AUTOCORRECT.search(text):
        return

    def restore(start, end, replacement):
        original = text[start:end]
        edits.append((start, end, replacement))
        diagram.restorations.append({'paragraph': paragraph_at(start),
                                     'original': original, 'replacement': replacement})

    def label(start, end):
        # Dấu câu bên trong nhãn là văn bản; chỉ cặp bao trọn nhãn mới là delimiter.
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        raw = text[start:end]
        if raw.startswith('"'):
            return
        if raw.startswith('“') and raw.endswith('”') and raw.count('“') == raw.count('”') == 1:
            restore(start, end, '"' + raw[1:-1] + '"')
        elif raw.startswith(('“', '”')) or raw.endswith(('“', '”')):
            # Nhiều cặp rời nhau là nội dung thường; cặp thiếu, đảo hoặc lồng là mơ hồ.
            balance = 0
            for char in raw:
                if char == '“':
                    balance += 1
                    if balance != 1:
                        break
                elif char == '”':
                    balance -= 1
                    if balance != 0:
                        break
            else:
                if balance == 0:
                    return
            pos = next(i for i in range(start, end) if text[i] in '“”')
            fail(pos, f'Word autocorrect {text[pos]!r} (U+{ord(text[pos]):04X}): delimiter quote mơ hồ hoặc không thành cặp')

    cleaned, _, _ = preprocess_lines(diagram.lines)
    first = cleaned[0][1].strip() if cleaned else ''
    flowchart = bool(_FC_HEADER_RE.fullmatch(_strip_inline_comment(first).partition(';')[0].strip()))
    sequence = first.startswith('sequenceDiagram')
    kind = 'flowchart' if flowchart else 'sequenceDiagram' if sequence else 'stateDiagram'
    # Lấy biên văn bản tự do từ parser trước khi quét delimiter và mũi tên.
    # Không thử parse lại mọi tiền tố: tổng số ký tự được duyệt vẫn tuyến tính.
    free_regions = {}
    offset = 0
    in_note = in_description = False
    opens_note = _SEQ_NOTE_START_RE.fullmatch if sequence else _opens_state_note
    for _, line in diagram.lines:
        stripped = line.strip()
        if in_note:
            free_regions[offset] = (offset + len(line), False)
            in_note = not bool(_ST_NOTE_END_RE.fullmatch(stripped))
        elif in_description:
            close = line.find('}')
            end = len(line) if close < 0 else close
            free_regions[offset] = (offset + end, False)
            in_description = close < 0
        elif re.match(r'accDescr\s*\{', stripped):
            start = line.index('{') + 1
            close = line.find('}', start)
            end = len(line) if close < 0 else close
            free_regions[offset + start] = (offset + end, False)
            in_description = close < 0
        else:
            if not flowchart and opens_note(stripped):
                in_note = True
            part_offset = offset
            for part in _statement_parts(line, split=True):
                leading = len(part) - len(part.lstrip())
                if region := source_free_text(kind, _strip_inline_comment(part).strip()):
                    start, end, delimiter = region
                    free_regions[part_offset + leading + start] = (part_offset + leading + end, delimiter)
                part_offset += len(part) + 1
        offset += len(line) + 1
    pos = 0
    while pos < len(text) and diagram.error_line is None:
        if pos in free_regions:
            end, delimiter = free_regions[pos]
            if delimiter:
                label(pos, end)
            if end > pos:
                pos = end
                continue
        char = text[pos]
        if text.startswith('%%', pos):
            end = text.find('\n', pos)
            pos = len(text) if end < 0 else end + 1
            continue
        if char == '"':
            found = _find_closing_delim(text, pos, (';', '\n'))
            # Nhãn quote đã được xử lý cùng node/edge; giữ nguyên các chuỗi còn lại.
            pos = found[0] if found else len(text)
            if pos < len(text):
                pos += 1
            continue
        if char == '“':
            line_start = text.rfind('\n', 0, pos) + 1
            declaration = re.fullmatch(r'\s*(subgraph|state)\s+', text[line_start:pos])
            close = text.find('”', pos + 1)
            if declaration and close >= 0 and not any(c in text[pos + 1:close] for c in '“"'):
                line_end = text.find('\n', close + 1)
                tail = _strip_inline_comment(text[close + 1:line_end if line_end >= 0 else len(text)])
                if ((declaration[1] == 'subgraph' and not tail.strip()) or
                        (declaration[1] == 'state' and re.fullmatch(r'\s+as\s+[\w-]+\s*(?:\{)?\s*', tail))):
                    restore(pos, close + 1, '"' + text[pos + 1:close] + '"')
                    pos = close + 1
                    continue
        if flowchart and char == '|':
            found = _find_closing_delim(text, pos + 1, ('|',))
            if found:
                label(pos + 1, found[0])
                pos = found[0] + 1
                continue
        if flowchart and (match := _FC_NODE_ID_RE.match(text, pos)):
            pos = match.end()
            for opener, closers, _ in _FC_SHAPES:
                if not text.startswith(opener, pos):
                    continue
                start = pos + len(opener)
                abort_ch = ']' if opener in ('[/', '[\\') else None
                found = _find_closing_delim(text, start, closers, abort_on_single=abort_ch)
                # Curly delimiter có thể che ngoặc thuộc nội dung nhãn.
                if text.startswith('“', start):
                    close_quote = text.find('”', start + 1)
                    if close_quote >= 0:
                        closer = next((c for c in closers if text.startswith(c, close_quote + 1)), None)
                        if closer:
                            found = (close_quote + 1, closer)
                if found:
                    end, closer = found
                    label(start, end)
                    pos = end + len(closer)
                elif abort_ch is not None:
                    # Giống parser: nhãn chữ nhật có thể bắt đầu bằng / hoặc \\.
                    continue
                else:
                    # Nguồn đã hỏng; không tìm lại cùng hậu tố cho từng opener còn lại.
                    match = _AUTOCORRECT.search(text, start)
                    if match:
                        fail(match.start(), f'Word autocorrect {match[0]!r} (U+{ord(match[0]):04X}): delimiter nhãn không xác định')
                    pos = len(text)
                break
            continue
        if flowchart and char in '-=<ox':
            try:
                arrow = _parse_fc_arrow(text, pos, True)
            except ValueError:
                arrow = None
            if arrow is not None:
                end = arrow[-1]
                if arrow[2] is not None:
                    # Parser đã xác định một nhãn hợp lệ; tìm biên raw trước giải mã entity.
                    segment = text[pos:end]
                    pipe = segment.find('|')
                    if pipe >= 0:
                        label(pos + pipe + 1, end - 1)
                    else:
                        opening = re.match(r'(?:[<ox])?(?:--|\-\.|==)', segment)
                        closing = re.search(r'(?:--+[>ox]?|\.-+[>ox]?|==+[>ox]?)\s*$', segment)
                        if opening and closing:
                            label(pos + opening.end(), pos + closing.start())
                pos = end
                continue
            if text.startswith(('--', '-.', '=='), pos):
                line_end = text.find('\n', pos)
                match = _AUTOCORRECT.search(text, pos, len(text) if line_end < 0 else line_end)
                if match:
                    fail(match.start(), f'Word autocorrect {match[0]!r} (U+{ord(match[0]):04X}): cú pháp cạnh không xác định')
                break
        if not flowchart and char == ':':
            # Message/note của sequence và mô tả state là văn bản tự do đến hết dòng.
            end = text.find('\n', pos)
            pos = len(text) if end < 0 else end + 1
            continue
        if char in '–—' and not sequence and text.startswith(char + '>', pos):
            previous = text[pos - 1] if pos else ''
            following = text[pos + 2:pos + 3]
            if previous not in '-–—' and following != '>':
                restore(pos, pos + 2, '-->')
                pos += 2
                continue
        if _AUTOCORRECT.fullmatch(char):
            fail(pos, f'Word autocorrect {char!r} (U+{ord(char):04X}): cú pháp mơ hồ; cần xác nhận và sửa nguồn Mermaid')
        pos += 1

    # Áp dụng một lượt để không đổi vị trí đoạn và không quét lại chuỗi sau mỗi sửa.
    pieces, previous = [], 0
    for start, end, replacement in edits:
        pieces.extend((text[previous:start], replacement))
        previous = end
    pieces.append(text[previous:])
    restored = ''.join(pieces).split('\n')
    diagram.lines = [(number, line) for (number, _), line in zip(diagram.lines, restored)]


def _known_ids(kind, lines):
    """ID đã xuất hiện trong nguồn, bỏ chữ nằm trong nhãn và mô tả."""
    known = set()
    for _, text in lines[1:]:
        text = _LABEL_TEXT.sub(' ', text)
        if kind not in {'graph', 'flowchart'}:
            text = text.partition(':')[0]
        known.update(_FC_NODE_ID_RE.findall(text))
    return known


def _resumes_source(kind, stmt, known):
    """Dòng sau chỗ kết thúc có phải phần sơ đồ bị cắt không.

    Phần còn lại của tài liệu Word thường có ô bảng một từ, `hàm(x)` và
    `Menu → Báo cáo`. Các dạng đó chỉ được tính khi nhắc lại ID của sơ đồ.
    """
    if not source_statement_hint(kind, stmt):
        return False
    node = _FC_NODE_ID_RE.match(stmt)
    repeated = bool(node and node[0] in known)
    flowchart = kind in {'graph', 'flowchart'}
    if stmt.startswith('[*]') and '-->' in stmt:
        return True
    if node:
        operator = _RESUME_MESSAGE if kind == 'sequenceDiagram' else _RESUME_EDGE
        if operator.search(stmt):
            return True
        rest = stmt[node.end():]
        if flowchart and rest.startswith(('[', '{', '((', '([')):
            return True
        # Chỉ ID đứng riêng, hoặc ID mở đầu câu văn (`KH gửi…`, `KH (mới)`), không phải cú pháp.
        if repeated and re.match(r'\s*[^\w\s(]|\(', rest):
            return True
    if stmt in {'end', '}'}:
        return True
    if flowchart:
        return bool(re.match(r'(?:subgraph|classDef|linkStyle)\s', stmt))
    if kind == 'sequenceDiagram':
        return bool(re.match(r'(?:participant|actor)\s', stmt))
    return bool(re.match(r'state\s+(?:["“]|[\w-]+\s*(?:\{|<<))', stmt))


def _word_sources(paragraphs):
    diagrams, pending, fence = [], [], None
    active = None
    ended = None
    known = set()
    in_quote = escaped = in_note = in_description = False
    kind = ''

    def track(text):
        nonlocal in_quote, escaped, in_note, in_description
        stripped = text.strip()
        if in_note:
            in_note = not bool(_ST_NOTE_END_RE.fullmatch(stripped))
            return
        opens_note = _SEQ_NOTE_START_RE.fullmatch if kind == 'sequenceDiagram' else _opens_state_note
        if kind not in {'graph', 'flowchart'} and opens_note(stripped):
            in_note = True
        if stripped.startswith('accDescr') and '{' in stripped:
            in_description = '}' not in stripped
        elif in_description and '}' in stripped:
            in_description = False
        if kind in {'graph', 'flowchart'} or in_quote or re.match(r'^state\s+"', stripped):
            for char in _strip_inline_comment(text):
                if escaped:
                    escaped = False
                elif in_quote and char == '\\':
                    escaped = True
                elif char == '"':
                    in_quote = not in_quote

    def flush():
        nonlocal active, in_quote, escaped, in_note, in_description
        in_quote = escaped = in_note = in_description = False
        if active is not None:
            # Không nhận ô thuật ngữ chỉ có graph/flowchart; fence giữ nguyên.
            header = _strip_inline_comment(active.lines[0][1]).strip().rstrip(';').strip()
            if header not in {'graph', 'flowchart'} or any(
                    _strip_inline_comment(text).strip() for _, text in active.lines[1:]):
                diagrams.append(active)
            active = None

    for number, paragraph in paragraphs:
        for text in paragraph.split('\n'):
            line = (number, text)
            stripped = text.strip()
            if fence is not None:
                pending.append(line)
                if len(stripped) >= len(fence) and set(stripped) == {fence[0]}:
                    diagrams.extend(extract_fenced_lines(pending))
                    pending, fence = [], None
                continue
            opening = _FENCE_OPEN_RE.match(text)
            if opening and not (opening[1][0] == '`' and '`' in opening[2]):
                flush()
                ended = None
                fence, pending = opening[1], [line]
            elif not (in_quote or in_note or in_description) and _header(stripped):
                flush()
                ended = None
                kind = stripped.split()[0].split(';')[0]
                active = RawDiagram(0, number, [line])
                track(text.partition(';')[2])
            elif active is not None:
                if not (in_quote or in_note or in_description) and stripped and not source_statement_hint(kind, stripped):
                    ended = active
                    known = _known_ids(kind, active.lines)
                    flush()
                else:
                    active.lines.append(line)
                    track(text)
            elif ended is not None and ended.error_line is None and stripped:
                if _resumes_source(kind, stripped, known):
                    # Header trống đã bị flush() bỏ qua; nay có dòng sơ đồ theo sau nên phải báo lại.
                    if not any(diagram is ended for diagram in diagrams):
                        diagrams.append(ended)
                    ended.error_line = number
                    ended.error_reason = (f'Đoạn {number}: còn dòng giống Mermaid sau chỗ kết thúc nguồn; '
                                          'ranh giới nguồn mơ hồ, cần dùng fence để tránh mất nội dung')
    if pending:
        diagrams.extend(extract_fenced_lines(pending))
    flush()
    for diagram in diagrams:
        diagram.position_unit = 'paragraph'
        _restore_word_typography(diagram)
    return _renumber(diagrams)


def extract_document(path: Path) -> list[RawDiagram]:
    if path.suffix.lower() in {'.html', '.htm'}:
        parser = _HTMLSources()
        parser.feed(read_text_checked(path))
        return parser.finish()
    try:
        return _word_sources(_docx_paragraphs(path))
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, expat.ExpatError,
            UnicodeError, LookupError, EOFError) as exc:
        raise ValueError(f'DOCX/ZIP hoặc mã hóa XML không hợp lệ: {exc}') from exc

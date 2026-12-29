# SPDX-License-Identifier: MIT
"""Linear O(n) Mermaid parser for flowchart, stateDiagram, and sequenceDiagram."""
from __future__ import annotations

import html
import re
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

MAX_INPUT_BYTES = 1_048_576
END_KEYWORDS = frozenset({"bắt đầu", "kết thúc", "start", "end"})

_BR_RE = re.compile(r'<\s*br\s*/?\s*>', re.IGNORECASE)
_WS_RE = re.compile(r'\s+')


def norm_name(text: str) -> str:
    cleaned = _BR_RE.sub(' ', text)
    cleaned = unicodedata.normalize('NFC', cleaned)
    return _WS_RE.sub(' ', cleaned).strip().casefold()


@dataclass
class RawDiagram:
    index: int
    start_line: int
    lines: list[tuple[int, str]]
    error_line: int | None = None
    error_reason: str | None = None
    position_unit: str = 'line'
    restorations: list[dict] = field(default_factory=list)


@dataclass
class Node:
    id: str
    label: str
    first_line: int
    order: int
    is_end_shape: bool = False
    is_pseudo: bool = False
    explicit_label: bool = False
    parent: str | None = None


@dataclass
class Role:
    name: str
    first_line: int
    order: int


@dataclass
class Edge:
    srcs: tuple[str, ...]
    dsts: tuple[str, ...]
    condition: str | None
    line: int
    order: int


@dataclass
class ParsedDiagram:
    index: int
    diagram_type: str
    supported: bool
    nodes: dict[str, Node] = field(default_factory=dict)
    roles: list[Role] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    seq_steps: list[tuple[str, int, int]] = field(default_factory=list)
    star_in_parent: list[tuple[str | None, str]] = field(default_factory=list)
    subgraph_ids: frozenset[str] = field(default_factory=frozenset)
    subgraph_members: dict[str, list[str]] = field(default_factory=dict)
    error_line: int | None = None
    error_reason: str | None = None
    restorations: list[dict] = field(default_factory=list)


def _unsupported(index: int, diagram_type: str, line: int, reason: str) -> ParsedDiagram:
    return ParsedDiagram(
        index=index,
        diagram_type=diagram_type,
        supported=False,
        error_line=line,
        error_reason=reason,
    )


def read_text_checked(path: Path, label: str = 'tệp đầu vào') -> str:
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ValueError(f'Không đọc được {label}: {exc}') from exc
    if size > MAX_INPUT_BYTES:
        raise ValueError(f'{label.capitalize()} vượt quá giới hạn 1 MiB')
    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise ValueError(f'Không đọc được {label}: {exc}') from exc
    if len(raw_bytes) > MAX_INPUT_BYTES:
        raise ValueError(f'{label.capitalize()} vượt quá giới hạn 1 MiB')
    try:
        return raw_bytes.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError(f'{label.capitalize()} không đúng mã hóa UTF-8: {exc}') from exc


_FENCE_OPEN_RE = re.compile(r'^\s*(`{3,}|~{3,})(.*)$')


def extract_diagrams(path: Path) -> list[RawDiagram]:
    path = Path(path)
    if path.suffix.lower() in {'.docx', '.html', '.htm'}:
        from mermaid_sources import extract_document
        return extract_document(path)
    if path.suffix.lower() not in {'.md', '.mmd'}:
        raise ValueError('Định dạng không hỗ trợ; dùng .md, .mmd, .docx, .html hoặc .htm; .doc cũ/mã hóa không được hỗ trợ')
    text = read_text_checked(path)
    all_lines = list(enumerate(text.splitlines(), 1))
    if path.suffix.lower() == '.mmd':
        return [RawDiagram(index=1, start_line=1, lines=all_lines)]
    return extract_fenced_lines(all_lines)


def extract_fenced_lines(all_lines: list[tuple[int, str]]) -> list[RawDiagram]:
    """Dùng chung quy tắc fence và vị trí gốc cho các định dạng tài liệu."""
    diagrams: list[RawDiagram] = []
    in_fence = False
    fence_char = ''
    fence_len = 0
    is_mermaid = False
    open_line = 0
    buf: list[tuple[int, str]] = []

    for lineno, line in all_lines:
        if not in_fence:
            m = _FENCE_OPEN_RE.match(line)
            if m:
                marker, info = m.group(1), m.group(2)
                fchar = marker[0]
                if fchar == '`' and '`' in info:
                    continue
                in_fence = True
                fence_char = fchar
                fence_len = len(marker)
                info_stripped = info.strip()
                is_mermaid = bool(re.match(r'^mermaid(?:\s|$)', info_stripped, re.IGNORECASE))
                open_line = lineno
                buf = []
        else:
            stripped = line.strip()
            if (
                len(stripped) >= fence_len
                and stripped[0] == fence_char
                and all(ch == fence_char for ch in stripped)
            ):
                if is_mermaid:
                    diagrams.append(RawDiagram(index=len(diagrams) + 1, start_line=open_line, lines=buf))
                in_fence = False
                fence_char = ''
                fence_len = 0
                is_mermaid = False
                buf = []
            elif is_mermaid:
                buf.append((lineno, line))

    if in_fence and is_mermaid:
        diagrams.append(
            RawDiagram(
                index=len(diagrams) + 1,
                start_line=open_line,
                lines=buf,
                error_line=open_line,
                error_reason=f'Dòng {open_line}: khối mã Mermaid không được đóng',
            )
        )
    return diagrams


def preprocess_lines(
    lines: list[tuple[int, str]],
) -> tuple[list[tuple[int, str]], int | None, str | None]:
    """Strip optional leading YAML front matter, blank lines, %% comments, and %%{...}%% directives."""
    idx = 0
    n = len(lines)

    while idx < n and not lines[idx][1].strip():
        idx += 1

    if idx < n and lines[idx][1].strip() == '---':
        fm_line = lines[idx][0]
        idx += 1
        closed = False
        while idx < n:
            if lines[idx][1].strip() == '---':
                idx += 1
                closed = True
                break
            idx += 1
        if not closed:
            return [], fm_line, f'Dòng {fm_line}: phần front matter YAML không được đóng'

    lines = lines[:idx] + _join_quoted_lines(lines[idx:])
    n = len(lines)
    cleaned: list[tuple[int, str]] = []
    in_directive = False
    directive_line = 0

    while idx < n:
        lineno, line = lines[idx]
        idx += 1
        if in_directive:
            end_pos = line.find('}%%')
            if end_pos != -1:
                in_directive = False
                rem = line[end_pos + 3:].strip()
                if rem and not rem.startswith('%%'):
                    cleaned.append((lineno, rem))
            continue

        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith('%%{'):
            end_pos = stripped.find('}%%', 3)
            if end_pos != -1:
                rem = stripped[end_pos + 3:].strip()
                if rem and not rem.startswith('%%'):
                    cleaned.append((lineno, rem))
            else:
                in_directive = True
                directive_line = lineno
            continue
        if stripped.startswith('%%'):
            continue
        cleaned.append((lineno, line))

    if in_directive:
        return [], directive_line, f'Dòng {directive_line}: chỉ thị Mermaid %%{{...}}%% không được đóng'
    return cleaned, None, None


def _join_quoted_lines(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    result = []
    pending = []
    in_quote = escaped = False
    start_line = 0
    diagram_type = None
    in_note = False
    for lineno, line in lines:
        if diagram_type is None:
            header = re.match(r'^\s*(flowchart|graph|stateDiagram-v2|stateDiagram|sequenceDiagram)(?:\s|;|$)', line)
            if header:
                diagram_type = header.group(1)
        if not pending and diagram_type in {'stateDiagram', 'stateDiagram-v2', 'sequenceDiagram'}:
            # Mô tả, thông điệp, alias và note là văn bản đến hết dòng.
            # Trong state chỉ khai báo state "..." có chuỗi quote nhiều dòng.
            if diagram_type == 'sequenceDiagram':
                result.append((lineno, line))
                continue
            if in_note:
                in_note = not bool(_ST_NOTE_END_RE.fullmatch(line.strip()))
                result.append((lineno, line))
                continue
            if _opens_state_note(line):
                in_note = True
            if in_note or not re.match(r'^\s*state\s+"', line):
                result.append((lineno, line))
                continue
        if not pending:
            start_line = lineno
        pending.append(line)
        for pos, ch in enumerate(line):
            if not in_quote and line.startswith('%%', pos):
                break
            if escaped:
                escaped = False
            elif in_quote and ch == '\\':
                escaped = True
            elif ch == '"':
                in_quote = not in_quote
        if not in_quote:
            result.append((start_line, '\n'.join(pending)))
            pending = []
    if pending:
        result.append((start_line, '\n'.join(pending)))
    return result


def _accessibility_lines(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    result = []
    opening = None
    for lineno, line in lines:
        stmt = line.strip()
        if opening is not None:
            if '}' in stmt:
                if stmt.split('}', 1)[1].strip():
                    result.append((lineno, stmt))
                opening = None
        elif re.fullmatch(r'acc(?:Title|Descr)\s*:.*', stmt):
            continue
        elif re.match(r'accDescr\s*\{', stmt):
            tail = stmt.split('{', 1)[1]
            if '}' not in tail:
                opening = lineno
            elif tail.split('}', 1)[1].strip():
                result.append((lineno, stmt))
        else:
            result.append((lineno, line))
    if opening is not None:
        raise ValueError(opening)
    return result


def _statement_parts(text: str, split: bool = False, comments: bool = False) -> list[str]:
    """Duyệt một lần; quote, ngoặc, nhãn pipe và entity che dấu phân cách."""
    parts = []
    start = depth = 0
    in_quote = escaped = in_pipe = False
    entity_ends = {m.end() - 1 for m in re.finditer(r'#[a-zA-Z0-9]+;', text)}
    for pos, ch in enumerate(text):
        if in_quote:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                in_quote = False
            continue
        if ch == '"':
            in_quote = True
        elif depth == 0 and ch == '|':
            in_pipe = not in_pipe
        elif not in_pipe:
            if ch in '([{':
                depth += 1
            elif ch in ')]}' and depth:
                depth -= 1
            elif not depth:
                if comments and text.startswith('%%', pos):
                    return parts + [text[start:pos]]
                if split and ch == ';' and pos not in entity_ends:
                    parts.append(text[start:pos])
                    start = pos + 1
    return parts + [text[start:]]


def _strip_inline_comment(line: str) -> str:
    return _statement_parts(line, comments=True)[0]


def _statements(lines: list[tuple[int, str]]):
    for lineno, text in lines:
        offset = 0
        for part in _statement_parts(text, split=True):
            leading = part[:len(part) - len(part.lstrip())]
            if part.strip():
                yield lineno + offset + leading.count('\n'), part.strip()
            offset += part.count('\n')


def _decode_entities(text: str) -> str:
    return re.sub(r'#([a-zA-Z][a-zA-Z0-9]*|[0-9]+);',
                  lambda m: html.unescape('&' + (m.group(1) if m.group(1)[0].isalpha() else '#' + m.group(1)) + ';'), text)


def _unquote_label(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 4 and s.startswith('"`') and s.endswith('`"'):
        s = s[2:-2]
    elif len(s) >= 2 and s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
    return _decode_entities(s.replace('\\"', '"'))


# --- Flowchart / Graph parser ---

_FC_HEADER_RE = re.compile(r'^(flowchart|graph)(?:\s+(TD|TB|BT|LR|RL))?\s*;?$')
_FC_DIRECTION_RE = re.compile(r'^direction\s+(?:TD|TB|BT|LR|RL)$')
_FC_CLASSDEF_RE = re.compile(r'^classDef\s+[\w\u0300-\u036f-]+(?:\s*,\s*[\w\u0300-\u036f-]+)*\s+\S.*$')
_FC_CLASS_RE = re.compile(r'^class\s+[\w\u0300-\u036f-]+(?:\s*,\s*[\w\u0300-\u036f-]+)*\s+[\w\u0300-\u036f-]+$')
_FC_STYLE_RE = re.compile(r'^style\s+[\w\u0300-\u036f-]+\s+\S.*$')
_FC_LINKSTYLE_RE = re.compile(r'^linkStyle\s+(?:default|\d+(?:\s*,\s*\d+)*)\s+\S.*$')
_FC_CLICK_RE = re.compile(r'^click\s+[\w\u0300-\u036f-]+\s+\S.*$')

_FC_SUBGRAPH_ID_TITLE_RE = re.compile(r'^subgraph\s+([\w\u0300-\u036f-]+)\s*\[(.+)\]$')
_FC_SUBGRAPH_QUOTED_RE = re.compile(r'^subgraph\s+"((?:[^"\\]|\\.)+)"$')
_FC_SUBGRAPH_PLAIN_RE = re.compile(r'^subgraph\s+(\S.*)$')

_FC_NODE_ID_RE = re.compile(r'\w(?:[\w\u0300-\u036f]|-(?=\w))*')
_FC_CLASS_ATTACH_RE = re.compile(r'(?::::\w(?:\w|-(?=\w))*)+')

# Shape definitions: (open_delim, tuple_of_close_delims, is_end_shape)
_FC_SHAPES: tuple[tuple[str, tuple[str, ...], bool], ...] = (
    ('(((', (')))',), True),
    ('((', ('))',), True),
    ('([', ('])',), True),
    ('[[', (']]',), False),
    ('[(', (')]',), False),
    ('[/', ('/]', '\\]'), False),
    ('[\\', ('\\]', '/]'), False),
    ('{{', ('}}',), False),
    ('>', (']',), False),
    ('[', (']',), False),
    ('(', (')',), False),
    ('{', ('}',), False),
)


def _find_closing_delim(
    text: str,
    start: int,
    closers: tuple[str, ...],
    abort_on_single: str | None = None,
) -> tuple[int, str] | None:
    """Find first occurrence of any closer outside double quotes starting at start."""
    in_quote = False
    escaped = False
    n = len(text)
    i = start
    while i < n:
        ch = text[i]
        if in_quote:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                in_quote = False
            i += 1
            continue
        if ch == '"':
            in_quote = True
            i += 1
            continue
        for c in closers:
            if text.startswith(c, i):
                return i, c
        if abort_on_single is not None and ch == abort_on_single:
            return None
        i += 1
    return None


def _parse_fc_node_spec(
    stmt: str,
    pos: int,
) -> tuple[str, str | None, bool, bool, int] | None:
    """Parse one flowchart node spec at pos.

    Returns (node_id, explicit_label_or_None, is_end_shape, ended_with_bracket_or_class, new_pos).
    """
    n = len(stmt)
    while pos < n and stmt[pos] in ' \t':
        pos += 1
    m = _FC_NODE_ID_RE.match(stmt, pos)
    if not m:
        return None
    nid = unicodedata.normalize('NFC', m.group(0))
    pos = m.end()

    explicit_label: str | None = None
    is_end_shape = False
    ended_special = False

    for opener, closers, end_flag in _FC_SHAPES:
        if stmt.startswith(opener, pos):
            abort_ch = ']' if opener in ('[/', '[\\') else None
            found = _find_closing_delim(stmt, pos + len(opener), closers, abort_on_single=abort_ch)
            if found is not None:
                close_idx, closer = found
                raw_label = stmt[pos + len(opener):close_idx]
                explicit_label = _unquote_label(raw_label)
                is_end_shape = end_flag
                pos = close_idx + len(closer)
                ended_special = True
                break
            if opener not in ('[/', '[\\'):
                return None

    cm = _FC_CLASS_ATTACH_RE.match(stmt, pos)
    if cm:
        pos = cm.end()
        ended_special = True

    return nid, explicit_label, is_end_shape, ended_special, pos


def _scan_inline_closer(stmt: str, start: int, kind: str) -> tuple[int, str, str | None, int] | None:
    """Scan inline edge label until closing arrow segment outside quotes.

    Returns (label_end, body, right_head, after_pos) or None.
    """
    in_quote = False
    escaped = False
    n = len(stmt)
    i = start
    while i < n:
        ch = stmt[i]
        if ch == '\n' and not in_quote:
            return None
        if in_quote:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                in_quote = False
            i += 1
            continue
        if ch == '"':
            in_quote = True
            i += 1
            continue

        if kind == 'solid' and ch == '-' and i + 1 < n and stmt[i + 1] == '-':
            j = i
            while j < n and stmt[j] == '-':
                j += 1
            dash_len = j - i
            rhead = stmt[j] if (j < n and stmt[j] in '>ox') else None
            if rhead is not None:
                return i, stmt[i:j], rhead, j + 1
            if dash_len >= 3:
                return i, stmt[i:j], None, j
            i = j
            continue

        if kind == 'dotted' and ch == '.':
            j = i
            while j < n and stmt[j] == '.':
                j += 1
            if j < n and stmt[j] == '-':
                while j < n and stmt[j] == '-':
                    j += 1
                rhead = stmt[j] if (j < n and stmt[j] in '>ox') else None
                end_p = j + 1 if rhead is not None else j
                return i, stmt[i:j], rhead, end_p
            i = j
            continue

        if kind == 'thick' and ch == '=' and i + 1 < n and stmt[i + 1] == '=':
            j = i
            while j < n and stmt[j] == '=':
                j += 1
            eq_len = j - i
            rhead = stmt[j] if (j < n and stmt[j] in '>ox') else None
            if rhead is not None:
                return i, stmt[i:j], rhead, j + 1
            if eq_len >= 3:
                return i, stmt[i:j], None, j
            i = j
            continue

        i += 1
    return None


def _parse_fc_arrow(
    stmt: str,
    pos: int,
    allow_ox_left: bool,
) -> tuple[str | None, str | None, str | None, bool, int] | None:
    """Parse one flowchart arrow and optional label at pos.

    Returns (left_head, right_head, raw_label_or_None, is_invisible, new_pos) or None.
    Raises ValueError on malformed arrow/label syntax (e.g. both inline & pipe labels).
    """
    n = len(stmt)
    ws_start = pos
    while pos < n and stmt[pos] in ' \t':
        pos += 1
    had_space = pos > ws_start
    if pos >= n:
        return None

    # Invisible link ~~~
    if stmt.startswith('~~~', pos):
        j = pos
        while j < n and stmt[j] == '~':
            j += 1
        return None, None, None, True, j

    left_head: str | None = None
    cur = pos
    ch = stmt[cur]
    if ch == '<' and (stmt.startswith('--', cur + 1) or stmt.startswith('-.', cur + 1) or stmt.startswith('==', cur + 1)):
        left_head = '<'
        cur += 1
    elif ch in 'ox' and (had_space or allow_ox_left) and (
        stmt.startswith('--', cur + 1) or stmt.startswith('-.', cur + 1) or stmt.startswith('==', cur + 1)
    ):
        left_head = ch
        cur += 1

    right_head: str | None = None
    inline_label: str | None = None

    if stmt.startswith('--', cur):
        j = cur
        while j < n and stmt[j] == '-':
            j += 1
        dash_len = j - cur
        if dash_len == 2 and j < n and stmt[j] in '>ox':
            right_head = stmt[j]
            cur = j + 1
        elif dash_len >= 3:
            if j < n and stmt[j] in '>ox':
                right_head = stmt[j]
                cur = j + 1
            else:
                cur = j
        elif dash_len == 2:
            # Inline label: -- text -->
            found = _scan_inline_closer(stmt, j, 'solid')
            if found is None:
                if left_head is not None:
                    raise ValueError('Mũi tên nét liền không hợp lệ')
                return None
            lbl_end, _, right_head, cur = found
            raw_lbl = stmt[j:lbl_end].strip()
            if not raw_lbl:
                raise ValueError('Nhãn nội tuyến trên mũi tên không được rỗng')
            inline_label = _unquote_label(raw_lbl)
        else:
            return None
    elif stmt.startswith('-.', cur):
        j = cur + 1
        while j < n and stmt[j] == '.':
            j += 1
        if j < n and stmt[j] == '-':
            while j < n and stmt[j] == '-':
                j += 1
            if j < n and stmt[j] in '>ox':
                right_head = stmt[j]
                cur = j + 1
            else:
                cur = j
        else:
            # Inline dotted label: -. text .->
            lbl_start = j
            found = _scan_inline_closer(stmt, lbl_start, 'dotted')
            if found is None:
                raise ValueError('Mũi tên nét đứt không hợp lệ')
            lbl_end, _, right_head, cur = found
            raw_lbl = stmt[lbl_start:lbl_end].strip()
            if not raw_lbl:
                raise ValueError('Nhãn nội tuyến trên mũi tên nét đứt không được rỗng')
            inline_label = _unquote_label(raw_lbl)
    elif stmt.startswith('==', cur):
        j = cur
        while j < n and stmt[j] == '=':
            j += 1
        eq_len = j - cur
        if eq_len == 2 and j < n and stmt[j] in '>ox':
            right_head = stmt[j]
            cur = j + 1
        elif eq_len >= 3:
            if j < n and stmt[j] in '>ox':
                right_head = stmt[j]
                cur = j + 1
            else:
                cur = j
        elif eq_len == 2:
            found = _scan_inline_closer(stmt, j, 'thick')
            if found is None:
                if left_head is not None:
                    raise ValueError('Mũi tên nét đậm không hợp lệ')
                return None
            lbl_end, _, right_head, cur = found
            raw_lbl = stmt[j:lbl_end].strip()
            if not raw_lbl:
                raise ValueError('Nhãn nội tuyến trên mũi tên nét đậm không được rỗng')
            inline_label = _unquote_label(raw_lbl)
        else:
            return None
    else:
        return None

    # Check optional pipe label |text|
    p = cur
    while p < n and stmt[p] in ' \t':
        p += 1
    pipe_label: str | None = None
    if p < n and stmt[p] == '|':
        if inline_label is not None:
            raise ValueError('Mũi tên không thể đồng thời có nhãn nội tuyến và nhãn |...|')
        found_pipe = _find_closing_delim(stmt, p + 1, ('|',))
        if found_pipe is None:
            raise ValueError('Nhãn mũi tên |...| không được đóng')
        pipe_end, _ = found_pipe
        pipe_label = _unquote_label(stmt[p + 1:pipe_end])
        cur = pipe_end + 1

    final_label = inline_label if inline_label is not None else pipe_label
    return left_head, right_head, final_label, False, cur


def _parse_flowchart(index: int, lines: list[tuple[int, str]]) -> ParsedDiagram:
    nodes: dict[str, Node] = {}
    roles: list[Role] = []
    edges: list[Edge] = []
    subgraph_ids_set: set[str] = set()
    subgraph_members: dict[str, list[str]] = {}
    memberships: set[tuple[str, str]] = set()
    claimed_members: set[str] = set()
    sg_stack: list[tuple[str, int]] = []

    order_counter = 0

    def next_order() -> int:
        nonlocal order_counter
        order_counter += 1
        return order_counter

    def register_node(nid: str, explicit_label: str | None, is_end_shape: bool, lineno: int) -> None:
        if nid in subgraph_ids_set:
            if explicit_label is not None:
                raise ValueError(f'Dòng {lineno}: không thể khai báo lại subgraph "{nid}" thành node')
            return
        if nid not in nodes:
            label = explicit_label if explicit_label is not None else nid
            nodes[nid] = Node(
                id=nid,
                label=label if label else nid,
                first_line=lineno,
                order=next_order(),
                is_end_shape=is_end_shape if explicit_label is not None else False,
                is_pseudo=False,
                explicit_label=explicit_label is not None,
            )
        elif explicit_label is not None:
            nodes[nid].label = explicit_label if explicit_label else nid
            nodes[nid].is_end_shape = is_end_shape
            nodes[nid].explicit_label = True

        if sg_stack:
            cur_sg = sg_stack[-1][0]
            members = subgraph_members.setdefault(cur_sg, [])
            if (cur_sg, nid) not in memberships:
                memberships.add((cur_sg, nid))
                members.append(nid)

    for lineno, raw_line in lines:
        no_comment = _strip_inline_comment(raw_line).strip()
        if not no_comment:
            continue

        for lineno, stmt in _statements([(lineno, no_comment)]):
            line_breaks = [i for i, ch in enumerate(stmt) if ch == '\n']
            if (
                _FC_DIRECTION_RE.fullmatch(stmt)
                or _FC_CLASSDEF_RE.fullmatch(stmt)
                or _FC_CLASS_RE.fullmatch(stmt)
                or _FC_STYLE_RE.fullmatch(stmt)
                or _FC_LINKSTYLE_RE.fullmatch(stmt)
                or _FC_CLICK_RE.fullmatch(stmt)
            ):
                continue

            if stmt == 'end':
                if not sg_stack:
                    return _unsupported(index, 'flowchart', lineno, f'Dòng {lineno}: thừa từ khóa "end" ngoài subgraph')
                sg_id, _ = sg_stack.pop()
                # Mermaid chốt thành viên khi đóng nhóm; nhóm con đóng trước.
                members = [nid for nid in subgraph_members[sg_id] if nid not in claimed_members]
                subgraph_members[sg_id] = members
                claimed_members.update(members)
                continue

            if stmt == 'subgraph' or stmt.startswith('subgraph '):
                m_id = _FC_SUBGRAPH_ID_TITLE_RE.fullmatch(stmt)
                m_q = _FC_SUBGRAPH_QUOTED_RE.fullmatch(stmt)
                m_p = _FC_SUBGRAPH_PLAIN_RE.fullmatch(stmt)
                if m_id:
                    sg_id = unicodedata.normalize('NFC', m_id.group(1))
                    sg_title = _unquote_label(m_id.group(2))
                elif m_q:
                    sg_title = _unquote_label('"' + m_q.group(1) + '"')
                    sg_id = sg_title
                elif m_p:
                    sg_title = m_p.group(1).strip()
                    if re.search(r'#[a-zA-Z0-9]+;', sg_title):
                        return _unsupported(index, 'flowchart', lineno, f'Dòng {lineno}: entity trong tiêu đề subgraph cần được bọc quote')
                    sg_id = sg_title
                else:
                    return _unsupported(index, 'flowchart', lineno, f'Dòng {lineno}: cú pháp subgraph không hợp lệ')
                if not sg_title and not m_id:
                    return _unsupported(index, 'flowchart', lineno, f'Dòng {lineno}: tiêu đề subgraph rỗng')
                if sg_id in nodes and not nodes[sg_id].explicit_label:
                    del nodes[sg_id]
                subgraph_ids_set.add(sg_id)
                subgraph_members.setdefault(sg_id, [])
                if sg_stack:
                    parent_sg = sg_stack[-1][0]
                    if (parent_sg, sg_id) not in memberships:
                        memberships.add((parent_sg, sg_id))
                        subgraph_members[parent_sg].append(sg_id)
                sg_stack.append((sg_id, lineno))
                if sg_title:
                    roles.append(Role(name=sg_title, first_line=lineno, order=next_order()))
                continue

            # Parse node/chain statement: group_1 (arrow_k group_{k+1})*
            try:
                pos = 0
                n = len(stmt)

                def parse_group(start_pos: int) -> tuple[tuple[str, ...], bool, int]:
                    ids: list[str] = []
                    cur_p = start_pos
                    last_special = False
                    while True:
                        cur_start = cur_p
                        parsed = _parse_fc_node_spec(stmt, cur_p)
                        if parsed is None:
                            raise ValueError(f'Dòng {lineno}: cú pháp node không hợp lệ')
                        nid, exp_lbl, end_flag, ended_sp, cur_p = parsed
                        node_line = lineno + bisect_right(line_breaks, cur_start)
                        register_node(nid, exp_lbl, end_flag, node_line)
                        ids.append(nid)
                        last_special = ended_sp
                        tmp = cur_p
                        while tmp < n and stmt[tmp] in ' \t':
                            tmp += 1
                        if tmp < n and stmt[tmp] == '&':
                            cur_p = tmp + 1
                            continue
                        return tuple(ids), last_special, cur_p

                prev_group, prev_special, pos = parse_group(pos)
                while True:
                    ws_start = pos
                    while pos < n and stmt[pos] in ' \t':
                        pos += 1
                    if pos >= n:
                        break
                    had_space = pos > ws_start
                    arrow = _parse_fc_arrow(stmt, pos, prev_special or had_space)
                    if arrow is None:
                        return _unsupported(
                            index,
                            'flowchart',
                            lineno,
                            f'Dòng {lineno}: cú pháp không được hỗ trợ gần "{stmt[pos:pos + 30]}"',
                        )
                    lhead, rhead, raw_lbl, is_invis, pos = arrow
                    next_group, next_special, pos = parse_group(pos)
                    if not is_invis:
                        cond = raw_lbl if (raw_lbl is not None and norm_name(raw_lbl)) else None
                        if lhead is not None and rhead is not None:
                            edges.append(Edge(srcs=prev_group, dsts=next_group, condition=cond, line=lineno, order=next_order()))
                            edges.append(Edge(srcs=next_group, dsts=prev_group, condition=cond, line=lineno, order=next_order()))
                        elif lhead is not None and rhead is None:
                            edges.append(Edge(srcs=next_group, dsts=prev_group, condition=cond, line=lineno, order=next_order()))
                        else:
                            edges.append(Edge(srcs=prev_group, dsts=next_group, condition=cond, line=lineno, order=next_order()))
                    prev_group = next_group
                    prev_special = next_special
            except ValueError as exc:
                msg = str(exc)
                if not msg.startswith('Dòng '):
                    msg = f'Dòng {lineno}: {msg}'
                return _unsupported(index, 'flowchart', lineno, msg)

    if sg_stack:
        open_ln = sg_stack[-1][1]
        return _unsupported(index, 'flowchart', open_ln, f'Dòng {open_ln}: subgraph chưa được đóng bằng "end"')

    # Ensure subgraph IDs referenced before declaration are not left as step nodes
    for sg_id in subgraph_ids_set:
        if sg_id in nodes and not nodes[sg_id].explicit_label:
            del nodes[sg_id]

    return ParsedDiagram(
        index=index,
        diagram_type='flowchart',
        supported=True,
        nodes=nodes,
        roles=roles,
        edges=edges,
        subgraph_ids=frozenset(subgraph_ids_set),
        subgraph_members=subgraph_members,
    )


# --- StateDiagram parser ---

_ST_HEADER_RE = re.compile(r'^(stateDiagram-v2|stateDiagram)\s*;?$')
_ST_NOTE_SINGLE_RE = re.compile(r'^note\s+(?:left|right)\s+of\s+[\w\u0300-\u036f-]+\s*:\s*.*$', re.IGNORECASE)
_ST_NOTE_START_RE = re.compile(r'^note\s+(?:left|right)\s+of\s+[\w\u0300-\u036f-]+$', re.IGNORECASE)
_ST_NOTE_END_RE = re.compile(r'^end\s+note$', re.IGNORECASE)


def _opens_state_note(line: str) -> bool:
    """Dòng mở note nhiều dòng; bỏ comment và một dấu ; cuối như parser state."""
    stmt = _strip_inline_comment(line).strip().removesuffix(';').strip()
    return bool(_ST_NOTE_START_RE.fullmatch(stmt))


_ST_PSEUDO_RE = re.compile(
    r'^state\s+([\w\u0300-\u036f-]+)\s+(?:<<(choice|fork|join)>>|\[\[(choice|fork|join)\]\])(?::::[\w\u0300-\u036f-]+)*$'
)
_ST_QUOTED_AS_RE = re.compile(
    r'^state\s+"((?:[^"\\]|\\.)*)"\s+as\s+([\w\u0300-\u036f-]+)(?::::[\w\u0300-\u036f-]+)*\s*(\{)?$'
)
_ST_SIMPLE_STATE_RE = re.compile(r'^state\s+([\w\u0300-\u036f-]+)(?::::[\w\u0300-\u036f-]+)*\s*(\{)?$')
_ST_TRANSITION_RE = re.compile(
    r'^(\[\*\]|[\w\u0300-\u036f-]+)(?::::[\w\u0300-\u036f-]+)*\s*-->\s*(\[\*\]|[\w\u0300-\u036f-]+)(?::::[\w\u0300-\u036f-]+)*(?:\s*:\s*(.*))?$'
)
_ST_DESC_RE = re.compile(r'^([\w\u0300-\u036f-]+)(?::::[\w\u0300-\u036f-]+)*\s*:\s*(.+)$')


def _compute_lca(scopes: list[str | None], scope_parent: dict[str, str | None]) -> str | None:
    if not scopes:
        return None
    paths: list[list[str | None]] = []
    for s in scopes:
        path: list[str | None] = []
        cur = s
        seen: set[str] = set()
        while cur is not None and cur not in seen:
            path.append(cur)
            seen.add(cur)
            cur = scope_parent.get(cur)
        path.append(None)
        path.reverse()
        paths.append(path)

    lca: str | None = None
    min_len = min(len(p) for p in paths)
    for i in range(min_len):
        val = paths[0][i]
        if all(p[i] == val for p in paths):
            lca = val
        else:
            break
    return lca


def _parse_state(index: int, lines: list[tuple[int, str]]) -> ParsedDiagram:
    nodes: dict[str, Node] = {}
    edges: list[Edge] = []
    star_in_parent: list[tuple[str | None, str]] = []
    composite_stack: list[tuple[str, int]] = []
    scope_parent: dict[str, str | None] = {}
    explicit_parent: dict[str, str | None] = {}
    ref_scopes: dict[str, list[str | None]] = {}

    order_counter = 0

    def next_order() -> int:
        nonlocal order_counter
        order_counter += 1
        return order_counter

    def ensure_node(nid: str, lineno: int, label: str | None = None, is_pseudo: bool = False) -> Node:
        if nid not in nodes:
            nodes[nid] = Node(
                id=nid,
                label=label if label is not None else nid,
                first_line=lineno,
                order=next_order(),
                is_end_shape=False,
                is_pseudo=is_pseudo,
                explicit_label=label is not None,
            )
        else:
            if is_pseudo:
                nodes[nid].is_pseudo = True
            if label is not None and not nodes[nid].explicit_label:
                nodes[nid].label = label
                nodes[nid].explicit_label = True
        return nodes[nid]

    in_note = False
    note_open_line = 0

    for lineno, raw_line in lines:
        if in_note:
            if _ST_NOTE_END_RE.fullmatch(raw_line.strip()):
                in_note = False
            continue

        stmt = _strip_inline_comment(raw_line).strip()
        semicolons = [m.start() for m in re.finditer(r'#[a-zA-Z0-9]+;|;', stmt) if m.group() == ';']
        if semicolons and semicolons != [len(stmt) - 1]:
            return _unsupported(index, 'stateDiagram', lineno, f'Dòng {lineno}: dấu ";" chỉ được dùng một lần ở cuối câu lệnh')
        if semicolons:
            stmt = stmt[:-1].strip()
        if not stmt:
            continue

        cur_parent = composite_stack[-1][0] if composite_stack else None

        if _ST_NOTE_SINGLE_RE.fullmatch(stmt):
            continue
        if _ST_NOTE_START_RE.fullmatch(stmt):
            in_note = True
            note_open_line = lineno
            continue
        if (
            _FC_DIRECTION_RE.fullmatch(stmt)
            or _FC_CLASSDEF_RE.fullmatch(stmt)
            or _FC_CLASS_RE.fullmatch(stmt)
            or _FC_STYLE_RE.fullmatch(stmt)
        ):
            continue
        if stmt == '--':
            if not composite_stack:
                return _unsupported(index, 'stateDiagram', lineno, f'Dòng {lineno}: dấu phân tách "--" chỉ hợp lệ bên trong composite state')
            continue
        if stmt == '}':
            if not composite_stack:
                return _unsupported(index, 'stateDiagram', lineno, f'Dòng {lineno}: thừa dấu "}}" không khớp với composite state')
            composite_stack.pop()
            continue

        m = _ST_PSEUDO_RE.fullmatch(stmt)
        if m:
            nid = unicodedata.normalize('NFC', m.group(1))
            ensure_node(nid, lineno, is_pseudo=True)
            explicit_parent.setdefault(nid, cur_parent)
            continue

        m = _ST_QUOTED_AS_RE.fullmatch(stmt)
        if m:
            desc = _decode_entities(m.group(1).replace('\\"', '"').strip())
            nid = unicodedata.normalize('NFC', m.group(2))
            opens = m.group(3) is not None
            ensure_node(nid, lineno, label=desc if desc else nid)
            explicit_parent.setdefault(nid, cur_parent)
            if opens:
                scope_parent.setdefault(nid, cur_parent)
                composite_stack.append((nid, lineno))
            continue

        m = _ST_SIMPLE_STATE_RE.fullmatch(stmt)
        if m:
            nid = unicodedata.normalize('NFC', m.group(1))
            opens = m.group(2) is not None
            ensure_node(nid, lineno)
            explicit_parent.setdefault(nid, cur_parent)
            if opens:
                scope_parent.setdefault(nid, cur_parent)
                composite_stack.append((nid, lineno))
            continue

        m = _ST_TRANSITION_RE.fullmatch(stmt)
        if m:
            src, dst = (unicodedata.normalize('NFC', m.group(i)) for i in (1, 2))
            raw_cond = m.group(3)
            cond = _decode_entities(raw_cond.strip()) if (raw_cond is not None and norm_name(raw_cond)) else None
            if src == '[*]':
                star_in_parent.append((cur_parent, dst))
                if dst != '[*]':
                    ensure_node(dst, lineno)
                    if cur_parent is not None:
                        explicit_parent.setdefault(dst, cur_parent)
                    else:
                        ref_scopes.setdefault(dst, []).append(cur_parent)
            elif dst == '[*]':
                ensure_node(src, lineno)
                if cur_parent is not None:
                    explicit_parent.setdefault(src, cur_parent)
                else:
                    ref_scopes.setdefault(src, []).append(cur_parent)
            else:
                ensure_node(src, lineno)
                ensure_node(dst, lineno)
                ref_scopes.setdefault(src, []).append(cur_parent)
                ref_scopes.setdefault(dst, []).append(cur_parent)

            edges.append(Edge(srcs=(src,), dsts=(dst,), condition=cond, line=lineno, order=next_order()))
            continue

        m = _ST_DESC_RE.fullmatch(stmt)
        if m:
            nid = unicodedata.normalize('NFC', m.group(1))
            desc = _decode_entities(m.group(2).strip())
            ensure_node(nid, lineno, label=desc if desc else nid)
            explicit_parent.setdefault(nid, cur_parent)
            continue

        return _unsupported(index, 'stateDiagram', lineno, f'Dòng {lineno}: cú pháp stateDiagram không được hỗ trợ')

    if in_note:
        return _unsupported(index, 'stateDiagram', note_open_line, f'Dòng {note_open_line}: khối note không được đóng bằng "end note"')
    if composite_stack:
        open_ln = composite_stack[-1][1]
        return _unsupported(index, 'stateDiagram', open_ln, f'Dòng {open_ln}: composite state chưa được đóng bằng "}}"')

    # Post-parse containment resolution
    for nid, node in nodes.items():
        if nid in explicit_parent:
            parent = explicit_parent[nid]
        else:
            parent = _compute_lca(ref_scopes.get(nid, []), scope_parent)
        node.parent = None if parent == nid else parent

    return ParsedDiagram(
        index=index,
        diagram_type='stateDiagram',
        supported=True,
        nodes=nodes,
        roles=[],
        edges=edges,
        star_in_parent=star_in_parent,
    )


# --- SequenceDiagram parser ---

_SEQ_HEADER_RE = re.compile(r'^sequenceDiagram\s*;?$')
_SEQ_NOTE_SINGLE_RE = re.compile(r'^note\s++(?:left\s++of|right\s++of|over)\s++[^:]+:\s*.*$', re.IGNORECASE)
_SEQ_NOTE_START_RE = re.compile(r'^note\s++(?:left\s++of|right\s++of|over)\s++[^:]+$', re.IGNORECASE)
_SEQ_NOTE_END_RE = re.compile(r'^end\s+note$', re.IGNORECASE)
_SEQ_PARTICIPANT_RE = re.compile(r'^(?:create\s++)?(?:participant|actor)\s++([^;]+)$')
_SEQ_ACTIVATE_RE = re.compile(r'^(?:activate|deactivate|destroy)\s+([^:;]+)$')
_SEQ_RECT_RE = re.compile(r'^rect\s+\S.*$')
_SEQ_BOX_RE = re.compile(r'^box(?:\s+\S.*)?$')
_SEQ_BRANCH_OPEN_RE = re.compile(r'^(alt|opt|break)(?:\s+(.*))?$')
_SEQ_ELSE_RE = re.compile(r'^else(?:\s+(.*))?$')
_SEQ_LOOP_PAR_CRIT_RE = re.compile(r'^(loop|par|critical)(?:\s+(.*))?$')
_SEQ_AND_RE = re.compile(r'^and(?:\s+(.*))?$')
_SEQ_OPTION_RE = re.compile(r'^option(?:\s+(.*))?$')
_SEQ_ARROW_RE = re.compile(r'<<-->>|<<->>|-->>|->>|--x|-x|--\)|-\)|-->|->')
_SEQ_METADATA_RE = re.compile(r'^(?:title\s++\S.*|link\s++[^:]+:\s*\S.*|links\s++[^:]+:\s*\{.*\})$')


def source_statement_hint(kind: str, stmt: str) -> bool:
    """Nhận diện dòng cần giữ để parser kiểm tra, kể cả cú pháp Mermaid hỏng."""
    if stmt.startswith('%%') or '⟦w:sym ' in stmt or re.search(r'--|->|==|~~~|-[.x)]|[–—][>]|[←-⇿]', stmt):
        return True
    node = _FC_NODE_ID_RE.match(stmt)
    if node and re.fullmatch(r'\s*[–—]\s*\w[\w-]*', stmt[node.end():]):
        return True
    if node and any(stmt.startswith(opener, node.end()) for opener, _, _ in _FC_SHAPES):
        return True
    common = {'accTitle', 'accDescr'}
    if kind in {'graph', 'flowchart'}:
        keywords = common | {'subgraph', 'end', 'direction', 'classDef', 'class', 'style', 'linkStyle', 'click'}
        # ID đơn, gắn class và nhóm node cũng là câu lệnh flowchart hợp lệ.
        parsed = _parse_fc_node_spec(stmt, 0)
        if parsed and (parsed[-1] == len(stmt) or stmt[parsed[-1]:].lstrip().startswith(('&', ';'))):
            return True
    elif kind == 'sequenceDiagram':
        keywords = common | {'participant', 'actor', 'create', 'destroy', 'activate', 'deactivate',
                             'autonumber', 'title', 'link', 'links', 'rect', 'box', 'alt', 'else',
                             'opt', 'break', 'loop', 'par', 'and', 'critical', 'option', 'end', 'note'}
    else:
        keywords = common | {'state', 'direction', 'classDef', 'class', 'style', 'end', 'note'}
        if stmt == '}' or _ST_DESC_RE.fullmatch(stmt):
            return True
    keyword = re.match(r'([A-Za-z]+)(?=\s|:|\{|$)', stmt)
    return bool(keyword and (keyword[1] in keywords or
                            (keyword[1].lower() == 'note' and 'note' in keywords)))


def source_free_text(kind: str, stmt: str) -> tuple[int, int, bool] | None:
    """Biên văn bản tự do từ cùng các mẫu mà parser dùng; bool chỉ vị trí delimiter."""
    if re.match(r'acc(?:Title|Descr)\s*:', stmt):
        return stmt.index(':') + 1, len(stmt), False
    if kind in {'graph', 'flowchart'}:
        for pattern, group in ((_FC_SUBGRAPH_ID_TITLE_RE, 2),
                               (_FC_SUBGRAPH_PLAIN_RE, 1)):
            if match := pattern.fullmatch(stmt):
                # Quote chuẩn do bộ quét delimiter xử lý, kể cả nhãn nhiều dòng.
                if match[group].lstrip().startswith('"'):
                    return None
                return *match.span(group), True
        patterns = (_FC_CLASSDEF_RE, _FC_STYLE_RE, _FC_LINKSTYLE_RE, _FC_CLICK_RE)
    elif kind == 'sequenceDiagram':
        patterns = (_SEQ_PARTICIPANT_RE, _SEQ_RECT_RE, _SEQ_BOX_RE, _SEQ_BRANCH_OPEN_RE,
                    _SEQ_ELSE_RE, _SEQ_LOOP_PAR_CRIT_RE, _SEQ_AND_RE, _SEQ_OPTION_RE,
                    _SEQ_METADATA_RE)
        if _SEQ_NOTE_SINGLE_RE.fullmatch(stmt):
            return stmt.index(':') + 1, len(stmt), False
        if _sequence_message(stmt):
            return stmt.index(':') + 1, len(stmt), False
    else:
        if match := _ST_QUOTED_AS_RE.fullmatch(stmt):
            return *match.span(1), False
        if match := _ST_DESC_RE.fullmatch(stmt):
            return *match.span(2), False
        if match := _ST_TRANSITION_RE.fullmatch(stmt):
            if match[3] is not None:
                return *match.span(3), False
        if _ST_NOTE_SINGLE_RE.fullmatch(stmt):
            return stmt.index(':') + 1, len(stmt), False
        patterns = (_FC_CLASSDEF_RE, _FC_STYLE_RE)
    if any(pattern.fullmatch(stmt) for pattern in patterns):
        # Các lệnh này được parser xử lý trước khi đọc node hay message.
        return 0, len(stmt), False
    return None


def _sequence_message(stmt: str) -> tuple[str, str, str] | None:
    endpoints, separator, text = stmt.partition(':')
    arrow = _SEQ_ARROW_RE.search(endpoints) if separator else None
    if arrow is None:
        return None
    source = endpoints[:arrow.start()].strip()
    target = endpoints[arrow.end():].lstrip()
    if target.startswith(('+', '-')):
        target = target[1:].lstrip()
    target = target.rstrip()
    if (not source or not target or any(ch in ':<>;' for ch in source + target)
            or _SEQ_ARROW_RE.search(target)):
        return None
    return source, target, text



def _parse_sequence(index: int, lines: list[tuple[int, str]]) -> ParsedDiagram:
    roles_by_id: dict[str, Role] = {}
    edges: list[Edge] = []
    seq_steps: list[tuple[str, int, int]] = []
    block_stack: list[tuple[str, int]] = []

    order_counter = 0

    def next_order() -> int:
        nonlocal order_counter
        order_counter += 1
        return order_counter

    def upsert_role(rid: str, display: str, lineno: int, explicit: bool) -> None:
        if rid not in roles_by_id:
            roles_by_id[rid] = Role(name=display, first_line=lineno, order=next_order())
        elif explicit:
            roles_by_id[rid].name = display

    in_note = False
    note_open_line = 0

    for lineno, raw_line in _statements(lines):
        if in_note:
            if _SEQ_NOTE_END_RE.fullmatch(raw_line.strip()):
                in_note = False
            continue

        stmt = raw_line.strip()
        if not stmt:
            continue

        # Check keywords before messages
        if _SEQ_NOTE_SINGLE_RE.fullmatch(stmt):
            continue
        if _SEQ_NOTE_START_RE.fullmatch(stmt):
            in_note = True
            note_open_line = lineno
            continue

        if re.fullmatch(r'autonumber(?:\s+(?:off|[0-9]+(?:\s+[0-9]+)?))?', stmt) or _SEQ_METADATA_RE.fullmatch(stmt):
            continue
        if _SEQ_ACTIVATE_RE.fullmatch(stmt):
            continue

        m = _SEQ_PARTICIPANT_RE.fullmatch(stmt)
        if m:
            body = m.group(1).strip()
            alias = re.search(r'(?<=\s)as(?=\s)', body)
            rid = unicodedata.normalize('NFC', body[:alias.start()].strip() if alias else body)
            if not rid or any(ch in ':<>;' for ch in rid):
                return _unsupported(index, 'sequenceDiagram', lineno, f'Dòng {lineno}: ID participant không hợp lệ')
            display = _decode_entities(body[alias.end():].strip()) if alias else rid
            upsert_role(rid, display, lineno, explicit=True)
            continue

        if _SEQ_RECT_RE.fullmatch(stmt):
            block_stack.append(('rect', lineno))
            continue
        if _SEQ_BOX_RE.fullmatch(stmt):
            block_stack.append(('box', lineno))
            continue

        m = _SEQ_BRANCH_OPEN_RE.fullmatch(stmt)
        if m:
            kw, lbl = m.group(1), m.group(2)
            block_stack.append((kw, lineno))
            if lbl is not None and norm_name(lbl):
                edges.append(Edge(srcs=(), dsts=(), condition=_decode_entities(lbl.strip()), line=lineno, order=next_order()))
            continue

        m = _SEQ_ELSE_RE.fullmatch(stmt)
        if m:
            if not block_stack or block_stack[-1][0] != 'alt':
                return _unsupported(index, 'sequenceDiagram', lineno, f'Dòng {lineno}: "else" chỉ hợp lệ bên trong khối "alt"')
            lbl = m.group(1)
            if lbl is not None and norm_name(lbl):
                edges.append(Edge(srcs=(), dsts=(), condition=_decode_entities(lbl.strip()), line=lineno, order=next_order()))
            continue

        m = _SEQ_LOOP_PAR_CRIT_RE.fullmatch(stmt)
        if m:
            block_stack.append((m.group(1), lineno))
            continue

        m = _SEQ_AND_RE.fullmatch(stmt)
        if m:
            if not block_stack or block_stack[-1][0] != 'par':
                return _unsupported(index, 'sequenceDiagram', lineno, f'Dòng {lineno}: "and" chỉ hợp lệ bên trong khối "par"')
            continue

        m = _SEQ_OPTION_RE.fullmatch(stmt)
        if m:
            if not block_stack or block_stack[-1][0] != 'critical':
                return _unsupported(index, 'sequenceDiagram', lineno, f'Dòng {lineno}: "option" chỉ hợp lệ bên trong khối "critical"')
            continue

        if re.fullmatch(r'end(?:\s+%%[^\n]*)?', stmt):
            if not block_stack:
                return _unsupported(index, 'sequenceDiagram', lineno, f'Dòng {lineno}: thừa từ khóa "end" không khớp với khối mở')
            block_stack.pop()
            continue

        # Messages
        message = _sequence_message(stmt)
        if message:
            src, dst, text = message
            src, dst = (unicodedata.normalize('NFC', x.strip()) for x in (src, dst))
            upsert_role(src, src, lineno, explicit=False)
            upsert_role(dst, dst, lineno, explicit=False)
            trimmed = _decode_entities(text.strip())
            if trimmed and norm_name(trimmed):
                seq_steps.append((trimmed, lineno, next_order()))
            continue

        return _unsupported(index, 'sequenceDiagram', lineno, f'Dòng {lineno}: cú pháp sequenceDiagram không được hỗ trợ')

    if in_note:
        return _unsupported(index, 'sequenceDiagram', note_open_line, f'Dòng {note_open_line}: khối Note không được đóng bằng "end note"')
    if block_stack:
        kw, open_ln = block_stack[-1]
        return _unsupported(index, 'sequenceDiagram', open_ln, f'Dòng {open_ln}: khối "{kw}" chưa được đóng bằng "end"')

    return ParsedDiagram(
        index=index,
        diagram_type='sequenceDiagram',
        supported=True,
        roles=list(roles_by_id.values()),
        edges=edges,
        seq_steps=seq_steps,
    )


def parse_diagram(raw: RawDiagram) -> ParsedDiagram:
    if raw.position_unit == 'paragraph' and raw.error_line is None:
        # Parser tính offset theo dòng logic; đổi lại số đoạn sau khi phân tích.
        positions = {index: number for index, (number, _) in enumerate(raw.lines, 1)}
        logical = RawDiagram(raw.index, 1, [(index, text) for index, (_, text) in enumerate(raw.lines, 1)])
        parsed = parse_diagram(logical)
        parsed.restorations = raw.restorations
        for node in parsed.nodes.values():
            node.first_line = positions.get(node.first_line, raw.start_line)
        for role in parsed.roles:
            role.first_line = positions.get(role.first_line, raw.start_line)
        for edge in parsed.edges:
            edge.line = positions.get(edge.line, raw.start_line)
        parsed.seq_steps = [(text, positions.get(line, raw.start_line), order)
                            for text, line, order in parsed.seq_steps]
        if parsed.error_line is not None:
            parsed.error_line = positions.get(parsed.error_line, raw.start_line)
        if parsed.error_reason:
            parsed.error_reason = re.sub(r'Dòng (\d+)',
                                         lambda m: f'Đoạn {positions.get(int(m[1]), raw.start_line)}',
                                         parsed.error_reason)
        return parsed
    if raw.error_line is not None:
        parsed = _unsupported(
            raw.index,
            'unknown',
            raw.error_line,
            raw.error_reason or f'Dòng {raw.error_line}: lỗi khối Mermaid',
        )
        parsed.restorations = raw.restorations
        return parsed

    cleaned, err_line, err_reason = preprocess_lines(raw.lines)
    if err_line is not None:
        return _unsupported(raw.index, 'unknown', err_line, err_reason or f'Dòng {err_line}: lỗi tiền xử lý Mermaid')
    if not cleaned:
        return _unsupported(raw.index, 'unknown', raw.start_line, f'Dòng {raw.start_line}: sơ đồ Mermaid rỗng')

    hdr_line, hdr_raw = cleaned[0]
    hdr_text = _strip_inline_comment(hdr_raw).strip()
    header, separator, tail = hdr_text.partition(';')
    hdr_text = header.strip()
    rest = ([(hdr_line, tail)] if separator and tail.strip() else []) + cleaned[1:]
    try:
        rest = _accessibility_lines(rest)
    except ValueError as exc:
        line = int(str(exc))
        kind = 'flowchart' if _FC_HEADER_RE.fullmatch(hdr_text) else hdr_text
        return _unsupported(raw.index, kind, line, f'Dòng {line}: khối accDescr không được đóng')

    if _FC_HEADER_RE.fullmatch(hdr_text):
        return _parse_flowchart(raw.index, rest)
    if _ST_HEADER_RE.fullmatch(hdr_text):
        if separator and tail.strip():
            return _unsupported(raw.index, 'stateDiagram', hdr_line, f'Dòng {hdr_line}: dấu ";" chỉ được dùng ở cuối câu lệnh')
        return _parse_state(raw.index, rest)
    if _SEQ_HEADER_RE.fullmatch(hdr_text):
        return _parse_sequence(raw.index, rest)

    first_token = hdr_text.split()[0] if hdr_text.split() else 'unknown'
    return _unsupported(
        raw.index,
        first_token,
        hdr_line,
        f'Dòng {hdr_line}: loại sơ đồ hoặc tiêu đề "{hdr_text}" không được hỗ trợ',
    )

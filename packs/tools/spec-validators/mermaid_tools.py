# SPDX-License-Identifier: MIT
"""Lint Mermaid và SVG offline chỉ cho flowchart DAG đơn giản."""
import html
import json
import re
from collections import deque
from pathlib import Path

CSP = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';"
HEADERS = re.compile(r'^(?:(?:flowchart|graph)\s+(?:TD|TB|BT|LR|RL)|sequenceDiagram|erDiagram|stateDiagram-v2|stateDiagram)(?:\s|;|$)')


def diagram_sources(path):
    path = Path(path)
    source = path.read_text(encoding='utf-8')
    if len(source.encode('utf-8')) > 1024 * 1024:
        raise ValueError('Mermaid tối đa 1 MiB')
    if path.suffix.lower() == '.md':
        return re.findall(r'^\s*```mermaid[^\n]*\n(.*?)^\s*```\s*$', source, re.M | re.S | re.I)
    return [source]


def lint_diagram(source):
    errors = []
    lines = [line.strip() for line in source.splitlines() if line.strip() and not line.strip().startswith('%%')]
    if not lines:
        return ['Diagram rỗng']
    if not HEADERS.match(lines[0]):
        errors.append('Diagram header không hỗ trợ')
    stack, quote, escaped = [], None, False
    pairs = {']': '[', ')': '(', '}': '{'}
    for line in lines:
        for index, char in enumerate(line):
            if escaped:
                escaped = False
                continue
            if char == '\\':
                escaped = True
                continue
            if quote:
                if char == quote:
                    quote = None
                continue
            if char == "'" and index > 0 and index + 1 < len(line) and line[index - 1].isalnum() and line[index + 1].isalnum():
                continue
            if lines[0].startswith('erDiagram') and char in '{}' and ((index > 0 and line[index - 1] in '|o') or (index + 1 < len(line) and line[index + 1] in '|o')):
                continue
            if char in {'"', "'"}:
                quote = char
            elif char in '[({':
                stack.append(char)
            elif char in '])}':
                if not stack or stack.pop() != pairs[char]:
                    errors.append('Bracket/parenthesis không cân bằng')
        # Nhãn đặc biệt cần được quote; các delimiter shape ngoài không phải text.
        for match in re.finditer(r'\[([^\]\n]*)\]|\{([^}\n]*)\}|\(([^)\n]*)\)', line):
            label = next(g for g in match.groups() if g is not None).strip()
            if label and not (label.startswith('"') and label.endswith('"')) and re.search(r'[(){}<>"&;]', label):
                errors.append('Node label chứa ký tự đặc biệt chưa được quote')
    if quote:
        errors.append('Quote không cân bằng')
    if stack:
        errors.append('Bracket/parenthesis không cân bằng')
    return list(dict.fromkeys(errors))


def validate_mermaid(path):
    sources = diagram_sources(path)
    diagrams = [{'index': i, 'errors': lint_diagram(s), 'source': s} for i, s in enumerate(sources, 1)]
    errors = [] if diagrams else ['Không có mermaid fenced block']
    return {'status': 'invalid' if errors or any(d['errors'] for d in diagrams) else 'valid', 'errors': errors, 'diagrams': diagrams}


def simple_dag(source):
    lines = [line.strip() for line in source.splitlines() if line.strip() and not line.strip().startswith('%%')]
    if not lines or not re.fullmatch(r'(flowchart|graph)\s+(TD|LR)\s*;?', lines[0]):
        return None
    direction = lines[0].strip(';').split()[1]
    node_expr = r'([A-Za-z_][A-Za-z0-9_-]*)(?:\[("[^"\n]*"|[^\[\]\n]*)\])?'
    node_re = re.compile(node_expr)
    nodes, edges = {}, []
    for line in lines[1:]:
        # Chỉ grammar nhỏ được render; mọi cú pháp khác hiển thị source.
        line = line.rstrip(';').strip()
        edge = re.fullmatch(node_expr + r'\s*-->\s*' + node_expr, line)
        if edge:
            aid, alabel, bid, blabel = edge.groups()
            for identifier, label in ((aid, alabel), (bid, blabel)):
                if label is not None:
                    nodes[identifier] = label.strip('"')
                else:
                    nodes.setdefault(identifier, identifier)
            if (aid, bid) not in edges:
                edges.append((aid, bid))
        else:
            match = node_re.fullmatch(line)
            if not match:
                return None
            identifier, label = match.groups()
            nodes[identifier] = label.strip('"') if label is not None else identifier
        if len(nodes) > 30 or len(edges) > 100:
            return None
    if not nodes:
        return None
    indegrees, outgoing = dict.fromkeys(nodes, 0), {n: [] for n in nodes}
    for a, b in edges:
        indegrees[b] += 1
        outgoing[a].append(b)
    queue = deque(n for n in nodes if indegrees[n] == 0)
    ranks, visited = dict.fromkeys(nodes, 0), []
    while queue:
        a = queue.popleft()
        visited.append(a)
        for b in outgoing[a]:
            ranks[b] = max(ranks[b], ranks[a] + 1)
            indegrees[b] -= 1
            if indegrees[b] == 0:
                queue.append(b)
    if len(visited) != len(nodes):
        return None
    return direction, nodes, edges, ranks


def render_svg(source):
    dag = simple_dag(source)
    if dag is None:
        return None
    direction, nodes, edges, ranks = dag
    levels = {}
    for node, rank in ranks.items():
        levels.setdefault(rank, []).append(node)
    coords = {}
    for rank, group in levels.items():
        for i, node in enumerate(group):
            coords[node] = (40 + (rank * 270 if direction == 'LR' else i * 270),
                            40 + (i * 100 if direction == 'LR' else rank * 100))
    width = max(x for x, y in coords.values()) + 260
    height = max(y for x, y in coords.values()) + 100
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Offline flowchart" viewBox="0 0 {width} {height}">',
           '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#64748B"/></marker></defs>']
    for a, b in edges:
        ax, ay = coords[a]
        bx, by = coords[b]
        if direction == 'LR':
            ax, ay, bx, by = ax + 220, ay + 30, bx, by + 30
        else:
            ax, ay, bx, by = ax + 110, ay + 60, bx + 110, by
        out.append(f'<line x1="{ax}" y1="{ay}" x2="{bx}" y2="{by}" stroke="#64748B" marker-end="url(#arrow)"/>')
    for node, (x, y) in coords.items():
        label = html.escape(nodes[node], quote=True)
        out.append(f'<g><rect x="{x}" y="{y}" width="220" height="60" rx="8" fill="#EFF6FF" stroke="#1D4ED8"/>'
                   f'<text x="{x + 110}" y="{y + 35}" text-anchor="middle" font-size="14" textLength="200" lengthAdjust="spacingAndGlyphs">{label}</text></g>')
    out.append('</svg>')
    return ''.join(out)


def diagram_html(path):
    validation = validate_mermaid(path)
    sections = []
    for item in validation['diagrams']:
        source, errors = item['source'], item['errors']
        svg = None if errors else render_svg(source)
        status = 'Hợp lệ theo lint giới hạn' if not errors else '; '.join(errors)
        sections.append('<section><h2>Diagram ' + str(item['index']) + '</h2><p>' + html.escape(status, quote=True) + '</p>' +
                        (svg or '<p>Hiển thị source; loại diagram này không có SVG preview offline.</p>') +
                        '<pre class="source">' + html.escape(source, quote=True) + '</pre><button class="copy">Copy</button>' +
                        ('<button class="download">Download SVG</button>' if svg else '') + '</section>')
    if validation['errors']:
        sections.append('<p>' + html.escape('; '.join(validation['errors']), quote=True) + '</p>')
    script = """document.querySelectorAll('.copy').forEach(button=>button.addEventListener('click',()=>{const text=button.parentNode.querySelector('.source').textContent;if(navigator.clipboard){navigator.clipboard.writeText(text).then(()=>{button.textContent='Copied';}).catch(()=>{button.textContent='Hãy chọn và sao chép source';});}}));
 document.querySelectorAll('.download').forEach(button=>button.addEventListener('click',()=>{const svg=button.parentNode.querySelector('svg');const blob=new Blob([new XMLSerializer().serializeToString(svg)],{type:'image/svg+xml'});const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download='diagram.svg';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}));"""
    content = '<!doctype html><html lang="vi"><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="' + html.escape(CSP, quote=True) + '"><title>Offline Diagram Preview</title><style>body{font:16px system-ui;background:#F8FAFC;color:#0F172A;max-width:1200px;margin:32px auto}section{background:white;padding:24px;margin:16px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}svg{width:100%;max-height:900px}button{margin:8px;padding:8px}</style><h1>Offline Diagram Preview</h1><p>Không có CDN; lint giới hạn không thay thế Mermaid renderer.</p>' + ''.join(sections) + '<script>' + script + '</script></html>'
    return content, validation

# SPDX-License-Identifier: MIT
"""So sánh sơ đồ Mermaid với danh sách yêu cầu đã duyệt và phát hiện dead_end."""
from __future__ import annotations

import json
import re
import unicodedata
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from mermaid_parser import (
    END_KEYWORDS,
    read_text_checked,
    ParsedDiagram,
    extract_diagrams,
    norm_name,
    parse_diagram,
    preprocess_lines,
)

_WS_RE = re.compile(r'\s+')
_VALID_KINDS = ('step', 'role', 'branch')
_VALID_KINDS_SET = frozenset(_VALID_KINDS)
_VALID_STATUSES = frozenset({'approved', 'open'})
_ROOT_KEYS = frozenset({'scope', 'requirements'})
_ALL_REQ_KEYS = frozenset(
    {'id', 'kind', 'quote', 'name', 'condition', 'aliases', 'terminal', 'status', 'diagram', 'from', 'to'}
)
_CODE_RANK = {
    'extra_step': 0,
    'extra_role': 1,
    'extra_branch': 2,
    'dead_end': 3,
}


class InvalidInputError(ValueError):
    """Lỗi dữ liệu đầu vào không hợp lệ (status: invalid)."""


def norm_quote(text: str) -> str:
    cleaned = unicodedata.normalize('NFC', text)
    return _WS_RE.sub(' ', cleaned).strip()


@dataclass
class Requirement:
    index: int
    id: str
    kind: str
    quote: str
    display: str
    norms: frozenset[str]
    terminal: bool
    status: str
    diagram: int | None
    from_name: str | None
    to_name: str | None


def validate_requirements(data: object, num_diagrams: int) -> tuple[list[str], list[Requirement]]:
    if not isinstance(data, dict):
        raise InvalidInputError('Tệp yêu cầu phải là đối tượng JSON')

    unknown_root = set(data.keys()) - _ROOT_KEYS
    if unknown_root:
        raise InvalidInputError(f'Khóa không hợp lệ ở cấp gốc: {", ".join(sorted(unknown_root))}')

    if 'scope' in data:
        raw_scope = data['scope']
        if not isinstance(raw_scope, list) or not raw_scope:
            raise InvalidInputError('Trường "scope" phải là danh sách không rỗng')
        scope: list[str] = []
        seen_scope: set[str] = set()
        for item in raw_scope:
            if not isinstance(item, str) or item not in _VALID_KINDS_SET:
                raise InvalidInputError(f'Giá trị không hợp lệ trong "scope": {item!r}')
            if item in seen_scope:
                raise InvalidInputError(f'Giá trị trùng lặp trong "scope": "{item}"')
            seen_scope.add(item)
            scope.append(item)
    else:
        scope = list(_VALID_KINDS)
        seen_scope = set(_VALID_KINDS)

    if 'requirements' not in data:
        raise InvalidInputError('Thiếu trường bắt buộc "requirements"')
    raw_reqs = data['requirements']
    if not isinstance(raw_reqs, list) or not raw_reqs:
        raise InvalidInputError('Trường "requirements" phải là danh sách không rỗng')

    reqs: list[Requirement] = []
    seen_ids: set[str] = set()

    for idx, item in enumerate(raw_reqs):
        if not isinstance(item, dict):
            raise InvalidInputError(f'Yêu cầu tại vị trí {idx} phải là đối tượng JSON')

        unknown_keys = set(item.keys()) - _ALL_REQ_KEYS
        if unknown_keys:
            raise InvalidInputError(
                f'Yêu cầu tại vị trí {idx} chứa khóa không hợp lệ: {", ".join(sorted(unknown_keys))}'
            )

        for k, v in item.items():
            if v is None:
                raise InvalidInputError(f'Yêu cầu tại vị trí {idx} không được gán null cho khóa "{k}"')

        raw_id = item.get('id')
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise InvalidInputError(f'Yêu cầu tại vị trí {idx} thiếu hoặc có "id" không hợp lệ')
        req_id = raw_id.strip()
        if req_id in seen_ids:
            raise InvalidInputError(f'Trùng mã yêu cầu "id": "{req_id}"')
        seen_ids.add(req_id)

        kind = item.get('kind')
        if not isinstance(kind, str) or kind not in _VALID_KINDS_SET:
            raise InvalidInputError(f'Yêu cầu "{req_id}" có "kind" không hợp lệ: {kind!r}')
        if kind not in seen_scope:
            raise InvalidInputError(f'Yêu cầu "{req_id}" có loại "{kind}" nằm ngoài "scope"')

        quote = item.get('quote')
        if not isinstance(quote, str) or not norm_quote(quote):
            raise InvalidInputError(f'Yêu cầu "{req_id}" thiếu hoặc có "quote" rỗng')

        if kind in {'step', 'role'}:
            if 'condition' in item:
                raise InvalidInputError(f'Yêu cầu "{req_id}" loại "{kind}" không được dùng khóa "condition"')
            if 'from' in item or 'to' in item:
                raise InvalidInputError(f'Yêu cầu "{req_id}" loại "{kind}" không được dùng khóa "from"/"to"')
            name = item.get('name')
            if not isinstance(name, str) or not norm_name(name):
                raise InvalidInputError(f'Yêu cầu "{req_id}" thiếu hoặc có "name" rỗng')
            display = name
            from_name = None
            to_name = None
        else:
            if 'name' in item:
                raise InvalidInputError(f'Yêu cầu "{req_id}" loại "branch" không được dùng khóa "name"')
            condition = item.get('condition')
            if not isinstance(condition, str) or not norm_name(condition):
                raise InvalidInputError(f'Yêu cầu "{req_id}" thiếu hoặc có "condition" rỗng')
            display = condition
            from_name = None
            to_name = None
            if 'from' in item:
                fn = item['from']
                if not isinstance(fn, str) or not norm_name(fn):
                    raise InvalidInputError(f'Yêu cầu "{req_id}" có "from" không hợp lệ')
                from_name = fn
            if 'to' in item:
                tn = item['to']
                if not isinstance(tn, str) or not norm_name(tn):
                    raise InvalidInputError(f'Yêu cầu "{req_id}" có "to" không hợp lệ')
                to_name = tn

        if 'terminal' in item:
            if kind != 'step':
                raise InvalidInputError(f'Yêu cầu "{req_id}" chỉ cho phép "terminal" với loại "step"')
            term_val = item['terminal']
            if not isinstance(term_val, bool):
                raise InvalidInputError(f'Yêu cầu "{req_id}" có "terminal" không phải kiểu boolean')
            terminal = term_val
        else:
            terminal = False

        if 'status' in item:
            st_val = item['status']
            if not isinstance(st_val, str) or st_val not in _VALID_STATUSES:
                raise InvalidInputError(f'Yêu cầu "{req_id}" có "status" không hợp lệ: {st_val!r}')
            status = st_val
        else:
            status = 'unknown'

        if 'diagram' in item:
            diag_val = item['diagram']
            if isinstance(diag_val, bool) or not isinstance(diag_val, int):
                raise InvalidInputError(f'Yêu cầu "{req_id}" có "diagram" không phải số nguyên')
            if diag_val < 1 or diag_val > num_diagrams:
                raise InvalidInputError(
                    f'Yêu cầu "{req_id}" trỏ tới sơ đồ số {diag_val} không tồn tại (có {num_diagrams} sơ đồ)'
                )
            diagram_idx: int | None = diag_val
        else:
            diagram_idx = None

        norm_set = {norm_name(display)}
        if 'aliases' in item:
            raw_aliases = item['aliases']
            if not isinstance(raw_aliases, list):
                raise InvalidInputError(f'Yêu cầu "{req_id}" có "aliases" không phải danh sách')
            for a_idx, alias in enumerate(raw_aliases):
                if not isinstance(alias, str) or not norm_name(alias):
                    raise InvalidInputError(f'Yêu cầu "{req_id}" có alias tại vị trí {a_idx} không hợp lệ')
                norm_set.add(norm_name(alias))

        reqs.append(
            Requirement(
                index=idx,
                id=req_id,
                kind=kind,
                quote=quote,
                display=display,
                norms=frozenset(norm_set),
                terminal=terminal,
                status=status,
                diagram=diagram_idx,
                from_name=from_name,
                to_name=to_name,
            )
        )

    return scope, reqs


def _is_step_node(label: str, is_end_shape: bool, is_pseudo: bool) -> bool:
    if is_pseudo:
        return False
    if is_end_shape and norm_name(label) in END_KEYWORDS:
        return False
    return True


@dataclass
class _Graph:
    """Đồ thị gọn: chỉ hop nhiều đầu mút và biên nhóm cần đỉnh nối."""
    adj: list[list[int]]
    exits: set[int]
    star_entries: set[int]

    def connector(self) -> int:
        self.adj.append([])
        return len(self.adj) - 1

    def hop(self, sources: list[int], targets: list[int]) -> None:
        if not sources or not targets:
            return
        if len(sources) == len(targets) == 1:
            if sources[0] != targets[0]:
                self.adj[sources[0]].append(targets[0])
        else:
            connector = self.connector()
            for source in sources:
                self.adj[source].append(connector)
            self.adj[connector].extend(targets)


def _group_boundaries(diagram: ParsedDiagram, ids: dict[str, int], graph: _Graph):
    """Nối các điểm vào/ra riêng biệt, giữ nguyên chiều đi qua subgraph."""
    members = diagram.subgraph_members
    nonempty: set[str] = set()
    parents: dict[str, set[str]] = {}
    for group, children in members.items():
        for child in children:
            parents.setdefault(child, set()).add(group)
    queue = deque(ids)
    while queue:
        for parent in parents.get(queue.popleft(), ()):
            if parent not in nonempty:
                nonempty.add(parent)
                queue.append(parent)
    children = {g: [c for c in members[g] if c in ids or c in nonempty] for g in nonempty}
    boundaries = []
    for incoming in (True, False):
        active = {n for edge in diagram.edges for n in (edge.dsts if incoming else edge.srcs)
                  if n in nonempty}
        queue = deque(active)
        while queue:
            for child in children[queue.popleft()]:
                if child in nonempty and child not in active:
                    active.add(child)
                    queue.append(child)
        connectors = {g: graph.connector() for g in sorted(active)}
        internal = {g: set() for g in active}
        for edge in diagram.edges:
            sources: dict[str, list[str]] = {}
            targets: dict[str, list[str]] = {}
            for endpoints, buckets in ((edge.srcs, sources), (edge.dsts, targets)):
                for node in endpoints:
                    for parent in parents.get(node, ()):
                        if parent in active:
                            buckets.setdefault(parent, []).append(node)
            for parent in sources.keys() & targets.keys():
                ss, ts = sources[parent], targets[parent]
                opposite = ss if incoming else ts
                selected = ts if incoming else ss
                internal[parent].update(n for n in selected if len(opposite) > 1 or opposite[0] != n)
        for group, connector in connectors.items():
            selected = [n for n in children[group] if n not in internal[group]] or children[group]
            for child in selected:
                vertex = ids[child] if child in ids else connectors[child]
                source, target = (connector, vertex) if incoming else (vertex, connector)
                graph.adj[source].append(target)
        boundaries.append(connectors)
    return boundaries


def _flow_graph(diagram: ParsedDiagram, ids: dict[str, int], graph: _Graph) -> None:
    entrances, exits = _group_boundaries(diagram, ids, graph)
    for edge in diagram.edges:
        sources = [ids[n] if n in ids else exits[n] for n in edge.srcs if n in ids or n in exits]
        targets = [ids[n] if n in ids else entrances[n] for n in edge.dsts if n in ids or n in entrances]
        graph.hop(sources, targets)


def _state_graph(diagram: ParsedDiagram, ids: dict[str, int], graph: _Graph) -> set[int]:
    explicit_out: dict[str, list[int]] = {}
    for edge in diagram.edges:
        source, target = edge.srcs[0], edge.dsts[0]
        if source == '[*]':
            if target in ids:
                graph.star_entries.add(ids[target])
        elif target == '[*]':
            graph.exits.add(ids[source])
        elif source != target:
            graph.adj[ids[source]].append(ids[target])
            explicit_out.setdefault(source, []).append(ids[target])
    entered = _entered_nodes(graph, len(ids))
    children: dict[str, list[str]] = {}
    for node in diagram.nodes.values():
        if node.parent in ids:
            children.setdefault(node.parent, []).append(node.id)
    starts: dict[str, list[str]] = {}
    for parent, target in diagram.star_in_parent:
        if parent is not None and target in ids:
            starts.setdefault(parent, []).append(target)
    implicit_entries: dict[int, list[int]] = {}
    for parent, direct in children.items():
        child_ids = {ids[n] for n in direct}
        internal_in = {v for n in direct for v in explicit_out.get(n, ()) if v in child_ids}
        entries = starts.get(parent) or [n for n in direct if ids[n] not in internal_in] or direct
        implicit_entries[ids[parent]] = [ids[n] for n in entries if n != parent]
        graph.adj[ids[parent]].extend(implicit_entries[ids[parent]])
    # Chỉ composite đã có đường vào mới truyền trạng thái này xuống con.
    queue = deque(entered)
    while queue:
        for child in implicit_entries.get(queue.popleft(), ()):
            if child not in entered:
                entered.add(child)
                queue.append(child)
    # Thừa kế cạnh thoát của composite. Một đích dùng cạnh trực tiếp;
    # nhiều đích chia sẻ một connector để không nhân số cạnh theo độ sâu.
    queue = deque(p for p in children if diagram.nodes[p].parent not in children)
    visited = set()
    escape_targets = {}
    while queue:
        parent = queue.popleft()
        if parent in visited:
            continue
        visited.add(parent)
        ancestor = diagram.nodes[parent].parent
        targets = list(explicit_out.get(parent, ()))
        if ancestor in escape_targets:
            targets.append(escape_targets[ancestor])
        if ids[parent] in graph.exits:
            graph.exits.update(ids[child] for child in children[parent])
        elif targets:
            if len(targets) == 1:
                escape = targets[0]
            else:
                escape = graph.connector()
                graph.adj[escape].extend(targets)
            escape_targets[parent] = escape
            for child in children[parent]:
                if ids[child] != escape:
                    graph.adj[ids[child]].append(escape)
        queue.extend(child for child in children[parent] if child in children)
    return entered


def _entered_nodes(graph: _Graph, num_real: int) -> set[int]:
    """Truyền nguồn qua đỉnh nối; hai nguồn khác nhau gom thành -2."""
    entered = set(graph.star_entries)
    markers: dict[int, int] = {}
    queue = deque()

    def mark(vertex, source):
        previous = markers.get(vertex)
        merged = source if previous is None or previous == source else -2
        if previous != merged:
            markers[vertex] = merged
            queue.append(vertex)

    for source in range(num_real):
        for target in graph.adj[source]:
            if target >= num_real:
                mark(target, source)
            elif target != source:
                entered.add(target)
    while queue:
        source = queue.popleft()
        marker = markers[source]
        for target in graph.adj[source]:
            if target >= num_real:
                mark(target, marker)
            elif marker != target:
                entered.add(target)
    return entered


def _closed_groups(graph: _Graph, safe: set[int]) -> list[list[int]]:
    """Loại đỉnh tới được lối ra, rồi tìm SCC đáy bằng hai lượt DFS lặp."""
    reverse = [[] for _ in graph.adj]
    for source, targets in enumerate(graph.adj):
        for target in targets:
            reverse[target].append(source)
    queue = deque(safe)
    while queue:
        for source in reverse[queue.popleft()]:
            if source not in safe:
                safe.add(source)
                queue.append(source)
    visited = set(safe)
    finished = []
    for root in range(len(graph.adj)):
        if root in visited:
            continue
        visited.add(root)
        stack = [(root, iter(graph.adj[root]))]
        while stack:
            vertex, targets = stack[-1]
            target = next(targets, None)
            if target is None:
                finished.append(vertex)
                stack.pop()
            elif target not in visited:
                visited.add(target)
                stack.append((target, iter(graph.adj[target])))
    assigned = set(safe)
    groups = []
    for root in reversed(finished):
        if root in assigned:
            continue
        group = set()
        pending = [root]
        assigned.add(root)
        while pending:
            vertex = pending.pop()
            group.add(vertex)
            for source in reverse[vertex]:
                if source not in assigned:
                    assigned.add(source)
                    pending.append(source)
        if all(target in group for vertex in group for target in graph.adj[vertex]):
            groups.append(list(group))
    return groups


def _finding(code, diagram, line, text, message, requirement=None, elements=None):
    return {
        'code': code,
        'diagram': diagram,
        'line': line,
        'text': text,
        'elements': elements or [],
        'requirement_id': requirement.id if requirement else None,
        'quote': requirement.quote if requirement else None,
        'message': message,
    }



def _ordered(diagram, line, order, finding):
    return (diagram, line, _CODE_RANK[finding['code']], order, finding)


def _find_dead_ends(diagram: ParsedDiagram, steps: list[Requirement]) -> list[tuple]:
    if diagram.diagram_type == 'sequenceDiagram' or not diagram.nodes:
        return []
    nodes = list(diagram.nodes.values())
    ids = {node.id: i for i, node in enumerate(nodes)}
    graph = _Graph([[] for _ in nodes], set(), set())
    if diagram.diagram_type == 'flowchart':
        _flow_graph(diagram, ids, graph)
        entered = _entered_nodes(graph, len(nodes))
    else:
        entered = _state_graph(diagram, ids, graph)
    terminals = {name for req in steps if req.terminal for name in req.norms}
    safe = graph.exits | {i for i, node in enumerate(nodes) if node.is_end_shape or
                         (not node.is_pseudo and norm_name(node.label) in terminals)}
    first_requirements = {}
    for req in steps:
        if req.status == 'approved':
            for name in req.norms:
                first_requirements.setdefault(name, req)
    results = []
    for group in _closed_groups(graph, safe):
        real = sorted((nodes[i] for i in group if i < len(nodes)), key=lambda n: (n.first_line, n.order))
        if not real or not any(ids[n.id] in entered for n in real):
            continue
        requirement = next((first_requirements[norm_name(n.label)] for n in real
                            if not n.is_pseudo and norm_name(n.label) in first_requirements), None)
        elements = [node.label for node in real]
        subject = f'Nút "{elements[0]}"' if len(real) == 1 else f'Nhóm nút kín ({", ".join(elements)})'
        finding = _finding('dead_end', diagram.index, real[0].first_line, elements[0],
                           subject + ' có thể đi vào nhưng không có lối ra', requirement, elements)
        results.append(_ordered(diagram.index, real[0].first_line, real[0].order, finding))
    return results


def _branch_description(condition: str, src: str | None = None, dst: str | None = None) -> str:
    text = f'"{condition}"'
    if src is not None:
        text += f' từ "{src}"'
    if dst is not None:
        text += f' đến "{dst}"'
    return text


def _extra(diagram, kind, text, line, order, src=None, dst=None):
    title = {'step': 'Bước', 'role': 'Vai trò', 'branch': 'Nhánh'}[kind]
    description = _branch_description(text, src, dst) if kind == 'branch' else f'"{text}"'
    finding = _finding(f'extra_{kind}', diagram.index, line, text,
                       f'{title} {description} không khớp với yêu cầu nào')
    return _ordered(diagram.index, line, order, finding)


def _match_names(diagram, kind, requirements, matched):
    by_name = {}
    for req in requirements:
        for name in req.norms:
            by_name.setdefault(name, []).append(req)
    if kind == 'role':
        elements = [(r.name, r.first_line, r.order) for r in diagram.roles]
    elif diagram.diagram_type == 'sequenceDiagram':
        elements = diagram.seq_steps
    else:
        elements = [(n.label, n.first_line, n.order) for n in diagram.nodes.values()
                    if _is_step_node(n.label, n.is_end_shape, n.is_pseudo)]
    seen = set()
    findings = []
    for text, line, order in sorted(elements, key=lambda e: (e[1], e[2])):
        name = norm_name(text)
        if name in by_name:
            matched.update(r.id for r in by_name[name])
        elif name and name not in seen:
            findings.append(_extra(diagram, kind, text, line, order))
        seen.add(name)
    return findings


def _branch_index(requirements, sequence):
    buckets = ({}, {}, {}, {})
    pairs = {}
    for req in requirements:
        source = norm_name(req.from_name) if req.from_name and not sequence else None
        target = norm_name(req.to_name) if req.to_name and not sequence else None
        rank = int(source is not None) + 2 * int(target is not None)
        for condition in req.norms:
            key = tuple(x for x in (condition, source, target) if x is not None)
            buckets[rank].setdefault(key, []).append(req)
            if rank == 3:
                pairs.setdefault(condition, set()).add((source, target))
    return buckets, pairs


def _match_branches(diagram, requirements, steps, matched):
    sequence = diagram.diagram_type == 'sequenceDiagram'
    (conditions, sources, targets, both), pairs = _branch_index(requirements, sequence)
    aliases = {}
    for req in steps:
        for name in req.norms:
            aliases.setdefault(name, set()).add(norm_name(req.display))
    labels = {norm_name(n.label): n.label for n in diagram.nodes.values()}
    cache = {}

    def canonical(name):
        if name not in cache:
            cache[name] = {name} | aliases.get(name, set()) if name is not None else set()
        return cache[name]

    def endpoints(ids):
        return list(dict.fromkeys(norm_name(diagram.nodes[n].label) or None
                                  if n in diagram.nodes else None for n in ids))

    def record(reqs):
        matched.update(req.id for req in reqs)
        return bool(reqs)

    seen = set()
    findings = []
    for edge in sorted(diagram.edges, key=lambda e: (e.line, e.order)):
        condition = norm_name(edge.condition) if edge.condition is not None else ''
        if not condition:
            continue
        unrestricted = record(conditions.get((condition,), ()))
        ss = [None] if sequence else endpoints(edge.srcs)
        ts = [None] if sequence else endpoints(edge.dsts)
        source_keys = set().union(*(canonical(s) for s in ss))
        target_keys = set().union(*(canonical(t) for t in ts))
        covered_sources = {s for s in source_keys if record(sources.get((condition, s), ()))}
        covered_targets = {t for t in target_keys if record(targets.get((condition, t), ()))}
        candidates = pairs.get(condition, ())
        if len(source_keys) * len(target_keys) <= len(candidates):
            candidates = ((s, t) for s in source_keys for t in target_keys)
        for source, target in candidates:
            if source in source_keys and target in target_keys:
                record(both.get((condition, source, target), ()))
        if unrestricted:
            continue
        remaining_sources = [s for s in ss if not canonical(s) & covered_sources]
        remaining_targets = [t for t in ts if not canonical(t) & covered_targets]
        for source in remaining_sources:
            for target in remaining_targets:
                key = (source, condition, target)
                covered = any((condition, s, t) in both for s in canonical(source) for t in canonical(target))
                if not covered and key not in seen:
                    seen.add(key)
                    findings.append(_extra(diagram, 'branch', edge.condition, edge.line, edge.order,
                                           labels.get(source), labels.get(target)))
    return findings


def _compare_diagrams(diagrams, requirements, scope):
    matched = set()
    findings = []
    for diagram in diagrams:
        if not diagram.supported:
            continue
        applicable = {kind: [] for kind in _VALID_KINDS}
        for req in requirements:
            if req.diagram is None or req.diagram == diagram.index:
                applicable[req.kind].append(req)
        for kind in ('step', 'role'):
            if kind in scope:
                findings.extend(_match_names(diagram, kind, applicable[kind], matched))
        if 'branch' in scope:
            findings.extend(_match_branches(diagram, applicable['branch'], applicable['step'], matched))
        findings.extend(_find_dead_ends(diagram, applicable['step']))
    return matched, [item[4] for item in sorted(findings, key=lambda item: item[:4])]


def _check_quotes(requirements, source_text):
    if source_text is None:
        return [], [{'what': 'quotes', 'ref': None,
                     'reason': 'Không cung cấp tệp nguồn (--source) nên chưa kiểm tra trích dẫn'}]
    source = norm_quote(source_text)
    findings = [_finding('quote_not_found', None, None, req.quote,
                         f'Không tìm thấy trích dẫn của yêu cầu {req.id} trong tệp nguồn', req)
                for req in requirements if req.status == 'approved' and norm_quote(req.quote) not in source]
    return findings, []


def _unmatched_requirements(requirements, matched, unsupported):
    questions, missing, not_checked = [], [], []
    titles = {'step': 'bước', 'role': 'vai trò', 'branch': 'nhánh'}
    for req in requirements:
        found = req.id in matched
        if req.status != 'approved':
            question = {'requirement_id': req.id, 'text': req.display, 'quote': req.quote, 'found': found}
            if req.status == 'unknown':
                question['status'] = 'unknown'
                not_checked.append({'what': 'requirement', 'ref': req.id,
                                    'reason': 'Thiếu status: chưa xác nhận yêu cầu đã được duyệt'})
            questions.append(question)
        elif not found:
            target_unsupported = bool(unsupported) if req.diagram is None else req.diagram in unsupported
            if target_unsupported:
                not_checked.append({'what': 'requirement', 'ref': req.id,
                                    'reason': f'Chưa thể kết luận thiếu yêu cầu {req.id} vì có sơ đồ mục tiêu không được hỗ trợ'})
            else:
                text = (_branch_description(req.display, req.from_name, req.to_name)
                        if req.kind == 'branch' else f'"{req.display}"')
                missing.append(_finding(f'missing_{req.kind}', req.diagram, None, req.display,
                                        f'Thiếu {titles[req.kind]} {text} theo yêu cầu {req.id}', req))
    return questions, missing, not_checked


def _load_inputs(input_path, requirements_path, source_path):
    raw = extract_diagrams(input_path)
    req_text = read_text_checked(requirements_path, 'tệp yêu cầu')
    source = read_text_checked(source_path, 'tệp nguồn') if source_path is not None else None
    suffix = Path(input_path).suffix.lower()
    if suffix in {'.docx', '.html', '.htm'} and not raw:
        raise InvalidInputError('Không tìm thấy nguồn Mermaid trong tệp; ảnh sơ đồ phải được đối chiếu bằng cách đọc')
    if suffix == '.md':
        if not raw:
            raise InvalidInputError('Tệp Markdown không có khối sơ đồ Mermaid nào')
    elif suffix == '.mmd':
        cleaned, error_line, _ = preprocess_lines(raw[0].lines)
        if error_line is None and not cleaned:
            raise InvalidInputError('Tệp đầu vào không có sơ đồ Mermaid nào')
    try:
        data = json.loads(req_text)
    except json.JSONDecodeError as exc:
        raise InvalidInputError(f'Tệp yêu cầu không phải JSON hợp lệ: {exc}') from exc
    scope, requirements = validate_requirements(data, len(raw))
    diagrams = [parse_diagram(item) for item in raw]
    if suffix == '.docx':
        for diagram in diagrams:
            if diagram.error_reason:
                diagram.error_reason = re.sub(r'Dòng (\d+)', r'Đoạn \1', diagram.error_reason)
    return diagrams, scope, requirements, source


def check_diagram(input_path: Path, requirements_path: Path, source_path: Path | None = None) -> dict:
    try:
        diagrams, scope, requirements, source = _load_inputs(input_path, requirements_path, source_path)
    except InvalidInputError as exc:
        return {'status': 'invalid', 'message': str(exc)}
    except (OSError, ValueError) as exc:
        return {'status': 'error', 'message': str(exc)}
    unsupported = {d.index for d in diagrams if not d.supported}
    quote_findings, not_checked = _check_quotes(requirements, source)
    not_checked.extend({'what': 'scope', 'ref': kind,
                        'reason': f'Loại "{kind}" nằm ngoài phạm vi kiểm tra (scope)'}
                       for kind in _VALID_KINDS if kind not in scope)
    not_checked.extend({'what': 'diagram', 'ref': d.index,
                        'reason': d.error_reason or f'Sơ đồ số {d.index} không được hỗ trợ'}
                       for d in diagrams if not d.supported)
    matched, extras = _compare_diagrams(diagrams, requirements, scope)
    questions, missing, unchecked = _unmatched_requirements(requirements, matched, unsupported)
    findings = quote_findings + missing + extras
    result = {
        'status': 'findings' if findings else 'unsupported' if unsupported else 'ok',
        'findings': findings,
        'questions': questions,
        'not_checked': not_checked + unchecked,
        'diagrams': [{'index': d.index, 'type': d.diagram_type, 'supported': d.supported} for d in diagrams],
    }

    suffix = Path(input_path).suffix.lower()
    restorations = [dict(item, diagram=d.index) for d in diagrams for item in d.restorations]
    if restorations:
        result['restorations'] = restorations
    if suffix in {'.docx', '.html', '.htm'}:
        result['position_unit'] = 'paragraph' if suffix == '.docx' else 'line'
        result['position_note'] = ('Các vị trí line là số đoạn DOCX (kể cả trong bảng)'
                                   if suffix == '.docx' else 'Các vị trí line là số dòng nguồn HTML')
    return result

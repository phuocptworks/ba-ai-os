# SPDX-License-Identifier: MIT
"""Unit and CLI tests for mermaid_parser and diagram_checker."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
from pathlib import Path

from tests.helpers import ROOT

PACK = ROOT / 'packs/tools/spec-validators'
if str(PACK) not in sys.path:
    sys.path.insert(0, str(PACK))

from diagram_checker import (
    InvalidInputError,
    check_diagram,
    norm_quote,
    validate_requirements,
)
from mermaid_parser import (
    END_KEYWORDS,
    MAX_INPUT_BYTES,
    Edge,
    Node,
    ParsedDiagram,
    RawDiagram,
    Role,
    extract_diagrams,
    norm_name,
    parse_diagram,
)


class MermaidParserTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, name: str, content: str | bytes) -> Path:
        path = self.root / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding='utf-8')
        return path

    def parse_str(self, content: str, ext: str = '.mmd') -> ParsedDiagram:
        path = self.write(f'sample{ext}', content)
        raws = extract_diagrams(path)
        self.assertEqual(len(raws), 1)
        return parse_diagram(raws[0])

    # --- File extraction, size limits, Markdown fences ---

    def test_extract_size_limit_and_encoding(self):
        oversize = self.write('big.mmd', b'a' * (MAX_INPUT_BYTES + 1))
        with self.assertRaises(ValueError):
            extract_diagrams(oversize)

        bad_utf8 = self.write('bad.mmd', b'\xff\xfe\xfd')
        with self.assertRaises(ValueError):
            extract_diagrams(bad_utf8)

        with self.assertRaises(ValueError):
            extract_diagrams(self.root / 'missing.mmd')

        bom_file = self.write('bom.mmd', '\ufeffflowchart TD\nA --> B\n'.encode('utf-8'))
        raws = extract_diagrams(bom_file)
        parsed = parse_diagram(raws[0])
        self.assertTrue(parsed.supported)
        self.assertEqual(set(parsed.nodes), {'A', 'B'})

    def test_extract_markdown_fences_and_line_offsets(self):
        md = (
            '# Doc\n'
            '\n'
            '````markdown\n'
            '```mermaid\n'
            'flowchart TD\n'
            'FAKE --> IGNORED\n'
            '```\n'
            '````\n'
            '\n'
            '```mermaid\n'
            'flowchart LR\n'
            'A[Bước 1] --> B[Bước 2]\n'
            '```\n'
            '\n'
            '~~~mermaid\n'
            'sequenceDiagram\n'
            'A->>B: Xin chào\n'
            '~~~\n'
        )
        raws = extract_diagrams(self.write('doc.md', md))
        self.assertEqual(len(raws), 2)
        self.assertEqual(raws[0].index, 1)
        self.assertEqual(raws[0].start_line, 10)
        p1 = parse_diagram(raws[0])
        self.assertTrue(p1.supported)
        self.assertEqual(p1.diagram_type, 'flowchart')
        self.assertEqual(p1.nodes['A'].first_line, 12)
        self.assertEqual(p1.edges[0].line, 12)

        p2 = parse_diagram(raws[1])
        self.assertTrue(p2.supported)
        self.assertEqual(p2.diagram_type, 'sequenceDiagram')
        self.assertEqual(p2.seq_steps[0][1], 17)

    def test_extract_markdown_unclosed_empty_and_zero_fences(self):
        empty_md = self.write('none.md', '# No diagrams here\n```python\nprint(1)\n```\n')
        self.assertEqual(extract_diagrams(empty_md), [])

        empty_fence = self.write('empty_fence.md', 'Line 1\n```mermaid\n%% comment\n```\n')
        raws = extract_diagrams(empty_fence)
        self.assertEqual(len(raws), 1)
        parsed = parse_diagram(raws[0])
        self.assertFalse(parsed.supported)
        self.assertEqual(parsed.diagram_type, 'unknown')
        self.assertEqual(parsed.error_line, 2)

        unclosed = self.write('unclosed.md', 'Intro\n```mermaid\nflowchart TD\nA --> B\n')
        raws = extract_diagrams(unclosed)
        self.assertEqual(len(raws), 1)
        self.assertEqual(raws[0].error_line, 2)
        parsed = parse_diagram(raws[0])
        self.assertFalse(parsed.supported)
        self.assertEqual(parsed.error_line, 2)

    # --- Shared preprocessing: front matter, comments, directives ---

    def test_front_matter_comments_and_directives(self):
        src = (
            '---\n'
            'title: Quy trình duyệt\n'
            '---\n'
            '%%{init: {"theme": "default"}}%%\n'
            '%%{\n'
            '  "flowchart": {"curve": "linear"}\n'
            '}%%\n'
            '%% full line comment\n'
            'flowchart TD\n'
            'A[Gửi] --> B[Duyệt] %% inline comment\n'
        )
        p = self.parse_str(src)
        self.assertTrue(p.supported)
        self.assertEqual(p.nodes['A'].first_line, 10)
        self.assertEqual(p.nodes['B'].label, 'Duyệt')

        unclosed_fm = self.parse_str('---\ntitle: X\nflowchart TD\nA --> B\n')
        self.assertFalse(unclosed_fm.supported)
        self.assertEqual(unclosed_fm.error_line, 1)

        unclosed_dir = self.parse_str('%%{\ninit: 1\nflowchart TD\n')
        self.assertFalse(unclosed_dir.supported)
        self.assertEqual(unclosed_dir.error_line, 1)

    def test_unsupported_diagram_type(self):
        p = self.parse_str('pie title Pets\n"Dogs" : 50\n')
        self.assertFalse(p.supported)
        self.assertEqual(p.diagram_type, 'pie')
        self.assertEqual(p.error_line, 1)

    # --- Flowchart: 14 shapes, quoting, Unicode, last-explicit, chains, arrows ---

    def test_flowchart_all_14_shapes_and_end_shapes(self):
        src = (
            'flowchart TD\n'
            's1(((Kết thúc))) --> s2((Start))\n'
            's2 --> s3([Hoàn tất])\n'
            's3 --> s4[[Subroutine]]\n'
            's4 --> s5[(Database)]\n'
            's5 --> s6[/Parallelogram/]\n'
            's6 --> s7[\\ParallelogramAlt\\]\n'
            's7 --> s8[/Trapezoid\\]\n'
            's8 --> s9[\\TrapezoidAlt/]\n'
            's9 --> s10{{Hexagon}}\n'
            's10 --> s11>Flag]\n'
            's11 --> s12["Quoted \\"Label\\""]\n'
            's12 --> s13("`Markdown<br/>Label`")\n'
            's13 --> s14{Decision}\n'
        )
        p = self.parse_str(src)
        self.assertTrue(p.supported, p.error_reason)
        self.assertEqual(len(p.nodes), 14)
        for end_id in ('s1', 's2', 's3'):
            self.assertTrue(p.nodes[end_id].is_end_shape, end_id)
        for non_end in ('s4', 's5', 's6', 's7', 's8', 's9', 's10', 's11', 's12', 's13', 's14'):
            self.assertFalse(p.nodes[non_end].is_end_shape, non_end)
        self.assertEqual(p.nodes['s12'].label, 'Quoted "Label"')
        self.assertEqual(p.nodes['s13'].label, 'Markdown<br/>Label')
        self.assertEqual(norm_name(p.nodes['s13'].label), 'markdown label')
        self.assertIn(norm_name(p.nodes['s1'].label), END_KEYWORDS)
        self.assertNotIn(norm_name(p.nodes['s3'].label), END_KEYWORDS)

    def test_flowchart_path_inside_rect_not_confused_with_parallelogram(self):
        src = 'flowchart LR\nA[/api/orders] --> B[/other/]\n'
        p = self.parse_str(src)
        self.assertTrue(p.supported, p.error_reason)
        self.assertEqual(p.nodes['A'].label, '/api/orders')
        self.assertEqual(p.nodes['B'].label, 'other')

    def test_flowchart_hyphen_unicode_ids_and_last_explicit(self):
        src = (
            'graph LR;\n'
            'step-1-->bước_2([End]):::cls1:::cls2;\n'
            'bước_2[Duyệt phiếu]\n'
            'bước_2 --> step-3\n'
        )
        p = self.parse_str(src)
        self.assertTrue(p.supported, p.error_reason)
        self.assertEqual(p.diagram_type, 'flowchart')
        self.assertEqual(p.nodes['step-1'].label, 'step-1')
        self.assertEqual(p.nodes['bước_2'].label, 'Duyệt phiếu')
        self.assertFalse(p.nodes['bước_2'].is_end_shape)
        self.assertEqual(p.nodes['bước_2'].first_line, 2)

    def test_flowchart_arrows_labels_chains_and_compact_ampersand(self):
        src = (
            'flowchart TD\n'
            'A & B -->|Nhánh 1| C & D\n'
            'C -- Từ chối --> E -. Quá hạn .-> F == Ưu tiên ==> G\n'
            'G <-->|Đổi| H\n'
            'H o--o I x--x J\n'
            'J --- K -.- L === M\n'
            'M ~~~ N\n'
        )
        p = self.parse_str(src)
        self.assertTrue(p.supported, p.error_reason)
        # Compact & hop: 1 Edge with srcs=('A','B'), dsts=('C','D')
        self.assertEqual(p.edges[0].srcs, ('A', 'B'))
        self.assertEqual(p.edges[0].dsts, ('C', 'D'))
        self.assertEqual(p.edges[0].condition, 'Nhánh 1')

        # Inline labels
        conds = [(e.srcs, e.dsts, e.condition) for e in p.edges]
        self.assertIn((('C',), ('E',), 'Từ chối'), conds)
        self.assertIn((('E',), ('F',), 'Quá hạn'), conds)
        self.assertIn((('F',), ('G',), 'Ưu tiên'), conds)

        # Two-way labeled arrow emits 2 directed edges
        self.assertIn((('G',), ('H',), 'Đổi'), conds)
        self.assertIn((('H',), ('G',), 'Đổi'), conds)
        # o--o and x--x emit 2 directed edges each
        self.assertIn((('H',), ('I',), None), conds)
        self.assertIn((('I',), ('H',), None), conds)
        self.assertIn((('I',), ('J',), None), conds)
        self.assertIn((('J',), ('I',), None), conds)
        # Headless links
        self.assertIn((('J',), ('K',), None), conds)
        self.assertIn((('K',), ('L',), None), conds)
        self.assertIn((('L',), ('M',), None), conds)
        # Invisible ~~~ emits NO edge
        self.assertNotIn((('M',), ('N',), None), conds)

    def test_flowchart_rejects_both_inline_and_pipe_label(self):
        p = self.parse_str('flowchart TD\nA -- inline -->|pipe| B\n')
        self.assertFalse(p.supported)
        self.assertEqual(p.error_line, 2)

    def test_flowchart_subgraphs_nested_and_edge_endpoint(self):
        src = (
            'flowchart TD\n'
            'subgraph P["Phòng ban"]\n'
            '  direction LR\n'
            '  subgraph G[Nhóm duyệt]\n'
            '    A[Tạo] --> B[Duyệt]\n'
            '  end\n'
            'end\n'
            'G --> Z([End])\n'
        )
        p = self.parse_str(src)
        self.assertTrue(p.supported, p.error_reason)
        self.assertEqual([r.name for r in p.roles], ['Phòng ban', 'Nhóm duyệt'])
        self.assertEqual(p.subgraph_ids, frozenset({'P', 'G'}))
        self.assertNotIn('G', p.nodes)
        self.assertNotIn('P', p.nodes)
        self.assertEqual(p.subgraph_members['P'], ['G'])
        self.assertEqual(p.subgraph_members['G'], ['A', 'B'])
        self.assertEqual(p.edges[-1].srcs, ('G',))
        self.assertEqual(p.edges[-1].dsts, ('Z',))

    def test_flowchart_ignored_statements_and_malformed_rejection(self):
        valid_src = (
            'flowchart TD\n'
            'accTitle: Quy trình\n'
            'accDescr {\n'
            '  Mô tả nhiều dòng\n'
            '}\n'
            'classDef hi fill:#f9f\n'
            'A[Bước 1] --> B[Bước 2]\n'
            'class A,B hi\n'
            'style A stroke:#333\n'
            'linkStyle 0 stroke:#f00\n'
            'click A "https://example.com"\n'
        )
        self.assertTrue(self.parse_str(valid_src).supported)

        bad_dir = self.parse_str('flowchart TD\ndirection XYZ\nA --> B\n')
        self.assertFalse(bad_dir.supported)
        self.assertEqual(bad_dir.error_line, 2)

        trailing = self.parse_str('flowchart TD\nA[Bước] unexpected\n')
        self.assertFalse(trailing.supported)
        self.assertEqual(trailing.error_line, 2)

        unclosed_sg = self.parse_str('flowchart TD\nsubgraph G[Nhóm]\nA --> B\n')
        self.assertFalse(unclosed_sg.supported)
        self.assertEqual(unclosed_sg.error_line, 2)

        extra_end = self.parse_str('flowchart TD\nA --> B\nend\n')
        self.assertFalse(extra_end.supported)
        self.assertEqual(extra_end.error_line, 3)

    # --- StateDiagram: pseudo, composite containment, notes, errors ---

    def test_state_diagram_containment_and_features(self):
        src = (
            'stateDiagram-v2\n'
            'direction LR\n'
            'state "Chờ duyệt" as Pending\n'
            'Pending : Mô tả thứ hai bị bỏ qua\n'
            'state Decision <<choice>>\n'
            'state ForkNode [[fork]]\n'
            'state P {\n'
            '  [*] --> A\n'
            '  A --> B : Tiếp\n'
            '  --\n'
            '  C --> D\n'
            '  B --> [*]\n'
            '}\n'
            'X --> A\n'
            'X --> C\n'
            'P --> [*]\n'
            'note right of Pending : Ghi chú 1 dòng\n'
            'note left of P\n'
            '  Ghi chú nhiều dòng\n'
            'end note\n'
        )
        p = self.parse_str(src)
        self.assertTrue(p.supported, p.error_reason)
        self.assertEqual(p.diagram_type, 'stateDiagram')
        self.assertEqual(p.roles, [])
        self.assertEqual(p.nodes['Pending'].label, 'Chờ duyệt')
        self.assertTrue(p.nodes['Decision'].is_pseudo)
        self.assertTrue(p.nodes['ForkNode'].is_pseudo)
        # A and B had local [*] inside P -> stay in P despite X --> A at top-level
        self.assertEqual(p.nodes['A'].parent, 'P')
        self.assertEqual(p.nodes['B'].parent, 'P')
        # C was undeclared and referenced in P and None -> LCA is None
        self.assertIsNone(p.nodes['C'].parent)
        # D was only referenced inside P -> LCA is P
        self.assertEqual(p.nodes['D'].parent, 'P')
        self.assertIn(('P', 'A'), p.star_in_parent)

    def test_state_diagram_malformed_lines(self):
        bad_div = self.parse_str('stateDiagram-v2\n--\nA --> B\n')
        self.assertFalse(bad_div.supported)
        self.assertEqual(bad_div.error_line, 2)

        unclosed = self.parse_str('stateDiagram-v2\nstate P {\nA --> B\n')
        self.assertFalse(unclosed.supported)
        self.assertEqual(unclosed.error_line, 2)

        bad_dir = self.parse_str('stateDiagram\ndirection BAD\n')
        self.assertFalse(bad_dir.supported)
        self.assertEqual(bad_dir.error_line, 2)

    # --- SequenceDiagram: participants, arrows, blocks, notes ---

    def test_sequence_diagram_full(self):
        src = (
            'sequenceDiagram\n'
            'autonumber\n'
            'box Purple Hệ thống\n'
            '  participant U as Người dùng\n'
            '  create actor M as Quản lý\n'
            'end\n'
            'U->>+S: Gửi phiếu\n'
            'S<<->>M: Đồng bộ\n'
            'S-)U: Thông báo\n'
            'alt Hợp lệ\n'
            '  M-->>-U: Duyệt phiếu\n'
            'else\n'
            '  M--xU: Từ chối\n'
            'end\n'
            'opt Bổ sung\n'
            '  U->S: Cập nhật\n'
            'end\n'
            'break Quá hạn\n'
            '  S-xU: Hủy phiếu\n'
            'end\n'
            'loop Mỗi ngày\n'
            '  par Nhánh A\n'
            '    S->>M: Nhắc việc\n'
            '  and Nhánh B\n'
            '    S->>U: Nhắc hạn\n'
            '  end\n'
            'end\n'
            'Note over U,Ghost: Không tạo role Ghost\n'
        )
        p = self.parse_str(src)
        self.assertTrue(p.supported, p.error_reason)
        self.assertEqual(p.diagram_type, 'sequenceDiagram')
        self.assertEqual([r.name for r in p.roles], ['Người dùng', 'Quản lý', 'S'])
        # Bidirectional <<->> emits 1 step
        step_texts = [s[0] for s in p.seq_steps]
        self.assertEqual(step_texts.count('Đồng bộ'), 1)
        self.assertIn('Gửi phiếu', step_texts)
        self.assertIn('Thông báo', step_texts)
        # Branches: alt Hợp lệ, opt Bổ sung, break Quá hạn (bare else emits no branch)
        branch_conds = [e.condition for e in p.edges]
        self.assertEqual(branch_conds, ['Hợp lệ', 'Bổ sung', 'Quá hạn'])
        for e in p.edges:
            self.assertEqual(e.srcs, ())
            self.assertEqual(e.dsts, ())

    def test_sequence_diagram_malformed_blocks_and_autonumber(self):
        bad_else = self.parse_str('sequenceDiagram\nopt X\nelse Y\nend\n')
        self.assertFalse(bad_else.supported)
        self.assertEqual(bad_else.error_line, 3)

        bad_and = self.parse_str('sequenceDiagram\nand X\n')
        self.assertFalse(bad_and.supported)
        self.assertEqual(bad_and.error_line, 2)

        bad_auto = self.parse_str('sequenceDiagram\nautonumber off 5\n')
        self.assertFalse(bad_auto.supported)
        self.assertEqual(bad_auto.error_line, 2)

        unclosed = self.parse_str('sequenceDiagram\nalt OK\nA->>B: Hi\n')
        self.assertFalse(unclosed.supported)
        self.assertEqual(unclosed.error_line, 2)

    # --- Performance: linear O(n) on ~900 KiB input ---

    def test_large_input_linear_performance(self):
        lines = ['flowchart TD']
        for i in range(14000):
            lines.append(f'n{i}[Bước {i}] -->|Điều kiện {i}| n{i + 1}[Bước {i + 1}]')
        payload = '\n'.join(lines) + '\n'
        self.assertGreater(len(payload.encode('utf-8')), 800_000)
        self.assertLessEqual(len(payload.encode('utf-8')), MAX_INPUT_BYTES)

        path = self.write('large.mmd', payload)
        t0 = time.monotonic()
        raws = extract_diagrams(path)
        parsed = parse_diagram(raws[0])
        elapsed = time.monotonic() - t0

        self.assertTrue(parsed.supported, parsed.error_reason)
        self.assertEqual(len(parsed.edges), 14000)
        self.assertLess(elapsed, 3.0)


class DiagramCheckerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, name: str, content: str | bytes) -> Path:
        path = self.root / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding='utf-8')
        return path

    def write_json(self, name: str, obj: object) -> Path:
        return self.write(name, json.dumps(obj, ensure_ascii=False))

    def cli(self, *args):
        proc = subprocess.run(
            [sys.executable, str(PACK / 'spec_validators.py'), *map(str, args)],
            capture_output=True,
            env=dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1'),
        )
        return proc, json.loads(proc.stdout.decode('utf-8'))

    # --- Schema validation & input error handling ---

    def test_missing_status_is_unknown_not_approved(self):
        requirement = {'id': 'BR-UNKNOWN', 'kind': 'step', 'name': 'Chưa duyệt', 'quote': 'Chưa duyệt'}
        _, parsed = validate_requirements({'requirements': [requirement]}, num_diagrams=1)
        self.assertEqual(parsed[0].status, 'unknown')
        diagram = self.write('unknown.mmd', 'flowchart TD\nA([Bắt đầu]) --> E([Kết thúc])\n')
        source = self.write('source.md', 'Nguồn chưa duyệt')
        requirements = self.write_json('unknown.json', {'requirements': [requirement]})
        result = check_diagram(diagram, requirements, source)
        self.assertFalse(any(f['code'] in {'missing_step', 'quote_not_found'} for f in result['findings']))
        self.assertEqual(result['questions'][0]['status'], 'unknown')
        self.assertTrue(any(item['ref'] == 'BR-UNKNOWN' and 'status' in item['reason']
                            for item in result['not_checked']))
        requirement['status'] = 'approved'
        requirements = self.write_json('approved.json', {'requirements': [requirement]})
        result = check_diagram(diagram, requirements, source)
        self.assertEqual({f['code'] for f in result['findings']}, {'missing_step', 'quote_not_found'})

    def test_validate_requirements_invalid_cases(self):
        valid_step = {'status': 'approved', 'id': 'BR-01', 'kind': 'step', 'name': 'Duyệt', 'quote': 'Quản lý duyệt'}
        valid_branch = {'status': 'approved', 'id': 'BR-02', 'kind': 'branch', 'condition': 'OK', 'quote': 'Đồng ý'}

        bad_payloads = [
            [],
            {'requirements': [valid_step], 'extra_root': 1},
            {'requirements': []},
            {'scope': [], 'requirements': [valid_step]},
            {'scope': None, 'requirements': [valid_step]},
            {'scope': ['step', 'step'], 'requirements': [valid_step]},
            {'scope': ['step', 'unknown'], 'requirements': [valid_step]},
            {'scope': ['role'], 'requirements': [valid_step]},
            {'requirements': ['not-a-dict']},
            {'requirements': [{**valid_step, 'unknown': 1}]},
            {'requirements': [{**valid_step, 'diagram': None}]},
            {'requirements': [{**valid_step, 'diagram': True}]},
            {'requirements': [{**valid_step, 'diagram': 0}]},
            {'requirements': [{**valid_step, 'diagram': 2}]},
            {'requirements': [{**valid_step, 'aliases': None}]},
            {'requirements': [{**valid_step, 'aliases': ['  ']}]},
            {'requirements': [{**valid_step, 'terminal': 'yes'}]},
            {'requirements': [{**valid_step, 'status': 'draft'}]},
            {'requirements': [{**valid_step, 'quote': '   '}]},
            {'requirements': [{**valid_step, 'name': '<br/>'}]},
            {'requirements': [{**valid_step, 'condition': 'X'}]},
            {'requirements': [{**valid_step, 'from': 'A'}]},
            {'requirements': [{**valid_branch, 'name': 'X'}]},
            {'requirements': [{**valid_branch, 'terminal': True}]},
            {'requirements': [{**valid_branch, 'from': '   '}]},
            {'requirements': [{**valid_branch, 'to': ''}]},
            {'requirements': [valid_step, {**valid_step, 'id': ' BR-01 '}]},
            {'requirements': [{'status': 'approved', 'id': 'R1', 'kind': 'role', 'name': 'BA', 'quote': 'q', 'terminal': False}]},
        ]
        for idx, payload in enumerate(bad_payloads):
            with self.subTest(case=idx):
                with self.assertRaises(InvalidInputError):
                    validate_requirements(payload, num_diagrams=1)

    def test_input_errors_and_empty_diagrams(self):
        req_path = self.write_json('req.json', {
            'requirements': [{'status': 'approved', 'id': 'BR-1', 'kind': 'step', 'name': 'A', 'quote': 'q'}],
        })
        # Missing input -> error
        res = check_diagram(self.root / 'missing.mmd', req_path)
        self.assertEqual(res['status'], 'error')

        # Oversize requirements -> error
        big_req = self.write('big.json', b' ' * (MAX_INPUT_BYTES + 1))
        mmd = self.write('ok.mmd', 'flowchart TD\nA --> B([End])\n')
        self.assertEqual(check_diagram(mmd, big_req)['status'], 'error')

        # Malformed JSON -> invalid
        bad_json = self.write('bad.json', '{not json')
        self.assertEqual(check_diagram(mmd, bad_json)['status'], 'invalid')

        # Empty .md (0 mermaid fences) -> invalid
        no_fence = self.write('empty.md', '# Hello\n```python\nx=1\n```\n')
        self.assertEqual(check_diagram(no_fence, req_path)['status'], 'invalid')

        # Empty / comments-only .mmd after front matter -> invalid
        empty_mmd = self.write('empty.mmd', '---\ntitle: X\n---\n%% only comment\n')
        self.assertEqual(check_diagram(empty_mmd, req_path)['status'], 'invalid')

        # Empty mermaid fence in .md -> unsupported at fence line
        empty_fence_md = self.write('ef.md', 'Intro\n```mermaid\n%% comment\n```\n')
        res_ef = check_diagram(empty_fence_md, req_path)
        self.assertEqual(res_ef['status'], 'unsupported')
        self.assertEqual(res_ef['diagrams'][0], {'index': 1, 'type': 'unknown', 'supported': False})
        self.assertTrue(any(nc['what'] == 'diagram' and nc['ref'] == 1 and '2' in nc['reason'] for nc in res_ef['not_checked']))

    # --- Matching, normalization, aliases, quotes, open, scope, unsupported ---

    def test_normalization_aliases_quotes_and_ok_status(self):
        nfd_label = unicodedata.normalize('NFD', 'Duyệt<br/>phiếu')
        mmd = self.write('flow.mmd', f'flowchart TD\nsubgraph Q["Quản  lý"]\nS([Bắt đầu]) --> A["{nfd_label}"]\nA -->|Từ chối| B[Trả phiếu]\nB --> E([Kết thúc])\nend\n')
        src = self.write('approved.md', 'Quy trình:\nQuản lý   duyệt\nphiếu; nếu từ chối thì Trả phiếu.\n')
        req = self.write_json('req.json', {
            'requirements': [
                {'status': 'approved', 'id': 'BR-1', 'kind': 'step', 'name': 'Duyệt phiếu', 'aliases': ['Duyệt'], 'quote': 'Quản lý duyệt phiếu'},
                {'status': 'approved', 'id': 'BR-2', 'kind': 'step', 'name': 'Trả phiếu', 'quote': 'Trả phiếu'},
                {'status': 'approved', 'id': 'BR-3', 'kind': 'role', 'name': 'quản lý', 'quote': 'Quản lý'},
                {'status': 'approved', 'id': 'BR-4', 'kind': 'branch', 'from': 'Duyệt phiếu', 'condition': 'Từ chối', 'to': 'Trả phiếu', 'quote': 'từ chối'},
            ],
        })
        res = check_diagram(mmd, req, src)
        self.assertEqual(res['status'], 'ok', res)
        self.assertEqual(res['findings'], [])
        self.assertEqual(res['questions'], [])
        self.assertEqual(res['not_checked'], [])

        # Quote check is case-sensitive and does NOT replace <br>
        self.assertEqual(norm_quote('A  <br>  B'), 'A <br> B')
        req_bad_quote = self.write_json('req_bq.json', {
            'requirements': [
                {'status': 'approved', 'id': 'BR-1', 'kind': 'step', 'name': 'Duyệt phiếu', 'quote': 'quản lý duyệt phiếu'},
                {'status': 'approved', 'id': 'BR-2', 'kind': 'step', 'name': 'Trả phiếu', 'quote': 'Trả phiếu'},
                {'status': 'approved', 'id': 'BR-3', 'kind': 'role', 'name': 'Quản lý', 'quote': 'Quản lý'},
                {'status': 'approved', 'id': 'BR-4', 'kind': 'branch', 'from': 'Duyệt phiếu', 'condition': 'Từ chối', 'to': 'Trả phiếu', 'quote': 'từ chối'},
            ],
        })
        res_bq = check_diagram(mmd, req_bad_quote, src)
        self.assertEqual(res_bq['status'], 'findings')
        self.assertEqual([f['code'] for f in res_bq['findings']], ['quote_not_found'])
        self.assertIsNone(res_bq['findings'][0]['line'])
        self.assertIsNone(res_bq['findings'][0]['diagram'])

    def test_wrong_branch_endpoint_and_scoped_alias(self):
        md = self.write('two.md', (
            '```mermaid\n'
            'flowchart TD\n'
            'A[Duyệt] -->|OK| B[Xong]\n'
            'B --> E([End])\n'
            '```\n'
            '```mermaid\n'
            'flowchart TD\n'
            'A[Duyệt] -->|OK| C[Khác]\n'
            'C --> E([End])\n'
            '```\n'
        ))
        req = self.write_json('req.json', {
            'requirements': [
                {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'Duyệt phiếu', 'aliases': ['Duyệt'], 'quote': 'q1', 'diagram': 1},
                {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'Xong', 'quote': 'q2', 'diagram': 1},
                {'status': 'approved', 'id': 'B1', 'kind': 'branch', 'from': 'Duyệt phiếu', 'condition': 'OK', 'to': 'Xong', 'quote': 'q3', 'diagram': 1},
                {'status': 'approved', 'id': 'S3', 'kind': 'step', 'name': 'Duyệt', 'quote': 'q4', 'diagram': 2},
                {'status': 'approved', 'id': 'S4', 'kind': 'step', 'name': 'Khác', 'quote': 'q5', 'diagram': 2},
                # Diagram 1 alias "Duyệt" must NOT leak to diagram 2
                {'status': 'approved', 'id': 'B2', 'kind': 'branch', 'from': 'Duyệt phiếu', 'condition': 'OK', 'to': 'Khác', 'quote': 'q6', 'diagram': 2},
            ],
        })
        res = check_diagram(md, req)
        self.assertEqual(res['status'], 'findings')
        codes = [(f['code'], f['diagram'], f['requirement_id'], f['text']) for f in res['findings']]
        # Diagram 1 matches B1 via S1's alias; Diagram 2 fails B2 -> both missing_branch and extra_branch
        self.assertEqual(codes, [
            ('missing_branch', 2, 'B2', 'OK'),
            ('extra_branch', 2, None, 'OK'),
        ])

    def test_sequence_ignores_branch_from_to_and_deduplicates(self):
        mmd = self.write('seq.mmd', (
            'sequenceDiagram\n'
            'participant A as Nhân viên\n'
            'participant B as Quản lý\n'
            'alt Lỗi\n'
            '  A->>B: Báo lỗi\n'
            'else Khác\n'
            '  A->>B: Báo lỗi\n'
            'end\n'
            'opt Khác\n'
            '  A->>B: Thừa\n'
            'end\n'
        ))
        req = self.write_json('req.json', {
            'requirements': [
                {'status': 'approved', 'id': 'R1', 'kind': 'role', 'name': 'Nhân viên', 'quote': 'q'},
                {'status': 'approved', 'id': 'R2', 'kind': 'role', 'name': 'Quản lý', 'quote': 'q'},
                {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'Báo lỗi', 'quote': 'q'},
                {'status': 'approved', 'id': 'B1', 'kind': 'branch', 'from': 'X', 'to': 'Y', 'condition': 'Lỗi', 'quote': 'q'},
            ],
        })
        res = check_diagram(mmd, req)
        self.assertEqual(res['status'], 'findings')
        # "Khác" appears twice (line 6 & line 9) -> 1 extra_branch at line 6; "Thừa" -> extra_step at line 10
        got = [(f['code'], f['line'], f['text']) for f in res['findings']]
        self.assertEqual(got, [
            ('extra_branch', 6, 'Khác'),
            ('extra_step', 10, 'Thừa'),
        ])

    def test_open_requirements_and_unsupported_routing(self):
        md = self.write('mix.md', (
            '```mermaid\n'
            'flowchart TD\n'
            'A[Bước 1] --> B[Bước mở]\n'
            '```\n'
            '```mermaid\n'
            'pie title Unsupported\n'
            '"A" : 1\n'
            '```\n'
        ))
        src = self.write('src.md', 'Bước 1 có trong tài liệu.')
        req = self.write_json('req.json', {
            'requirements': [
                {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'Bước 1', 'quote': 'Bước 1 có trong tài liệu'},
                # Bước open với terminal=True được miễn dead_end theo brief.
                {'id': 'S2', 'kind': 'step', 'name': 'Bước mở', 'quote': 'KHÔNG CÓ', 'status': 'open', 'terminal': True},
                # Open missing step with bad quote: in questions(found=False), no missing_*, no quote_not_found
                {'id': 'S3', 'kind': 'step', 'name': 'Chưa chốt', 'quote': 'KHÔNG CÓ', 'status': 'open'},
                # Approved missing step with diagram=None while diagram 2 is unsupported -> not_checked
                {'status': 'approved', 'id': 'S4', 'kind': 'step', 'name': 'Bước 2', 'quote': 'Bước 1'},
            ],
        })
        res = check_diagram(md, req, src)
        self.assertEqual(res['status'], 'unsupported')
        self.assertEqual(res['findings'], [])
        self.assertEqual(res['questions'], [
            {'requirement_id': 'S2', 'text': 'Bước mở', 'quote': 'KHÔNG CÓ', 'found': True},
            {'requirement_id': 'S3', 'text': 'Chưa chốt', 'quote': 'KHÔNG CÓ', 'found': False},
        ])
        self.assertEqual(
            [(nc['what'], nc['ref']) for nc in res['not_checked']],
            [('diagram', 2), ('requirement', 'S4')],
        )

    def test_unsupported_status_exit_0_when_no_findings(self):
        md = self.write('unsup.md', (
            '```mermaid\n'
            'flowchart TD\n'
            'A[Bước 1] --> E([End])\n'
            '```\n'
            '```mermaid\n'
            'pie\n'
            '"X": 1\n'
            '```\n'
        ))
        req = self.write_json('req.json', {
            'scope': ['step'],
            'requirements': [
                {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'Bước 1', 'quote': 'q'},
                {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'Bước thiếu', 'quote': 'q'},
            ],
        })
        proc, data = self.cli('check-diagram', '--input', md, '--requirements', req)
        self.assertEqual(proc.returncode, 0, data)
        self.assertEqual(data['status'], 'unsupported')
        self.assertEqual(data['findings'], [])
        # Stable not_checked order: quotes -> scope(role, branch) -> diagram(2) -> requirement(S2)
        self.assertEqual(
            [(nc['what'], nc['ref']) for nc in data['not_checked']],
            [('quotes', None), ('scope', 'role'), ('scope', 'branch'), ('diagram', 2), ('requirement', 'S2')],
        )

    # --- Dead-end algorithm: all Contract §6 edge cases ---

    def test_dead_end_edge_cases_flowchart(self):
        # 1. Last explicit label & shape: A --> B([End]); B[Duyệt] -> B is dead_end
        m1 = self.write('d1.mmd', 'flowchart TD\nA --> B([End])\nB[Duyệt]\n')
        r1 = self.write_json('r1.json', {'scope': ['step'], 'requirements': [
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'A', 'quote': 'q'},
            {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'Duyệt', 'quote': 'q'},
        ]})
        res1 = check_diagram(m1, r1)
        self.assertEqual([(f['code'], f['text'], f['requirement_id']) for f in res1['findings']], [
            ('dead_end', 'Duyệt', 'S2'),
        ])

        # 2. ([Hoàn tất]) is step & NOT dead_end; [Kết thúc] is step & IS dead_end
        m2 = self.write('d2.mmd', 'flowchart TD\nA --> H([Hoàn tất])\nA --> K[Kết thúc]\n')
        r2 = self.write_json('r2.json', {'scope': ['step'], 'requirements': [
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'A', 'quote': 'q'},
            {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'Hoàn tất', 'quote': 'q'},
            {'status': 'approved', 'id': 'S3', 'kind': 'step', 'name': 'Kết thúc', 'quote': 'q'},
        ]})
        res2 = check_diagram(m2, r2)
        self.assertEqual([(f['code'], f['text']) for f in res2['findings']], [('dead_end', 'Kết thúc')])

        # 3. terminal=True exempts from dead_end
        r2t = self.write_json('r2t.json', {'scope': ['step'], 'requirements': [
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'A', 'quote': 'q'},
            {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'Hoàn tất', 'quote': 'q'},
            {'status': 'approved', 'id': 'S3', 'kind': 'step', 'name': 'Kết thúc', 'quote': 'q', 'terminal': True},
        ]})
        self.assertEqual(check_diagram(m2, r2t)['status'], 'ok')

        # 4. Self-loop entered vs isolated; closed cycle
        m3 = self.write('d3.mmd', 'flowchart TD\nX --> A\nA --> A\nB --> B\nS --> C\nC --> D\nD --> C\n')
        r3 = self.write_json('r3.json', {'scope': ['step'], 'requirements': [
            {'status': 'approved', 'id': f'S{i}', 'kind': 'step', 'name': nm, 'quote': 'q'}
            for i, nm in enumerate(['X', 'A', 'B', 'S', 'C', 'D'])
        ]})
        res3 = check_diagram(m3, r3)
        de3 = [(f['line'], f['text'], f['elements'], f['requirement_id']) for f in res3['findings']]
        self.assertEqual(de3, [
            (2, 'A', ['A'], 'S1'),
            (5, 'C', ['C', 'D'], 'S4'),
        ])

        # 5. Subgraph outgoing edge escapes; subgraph incoming edge enters dead_end
        m4 = self.write('d4.mmd', 'flowchart TD\nsubgraph G[Nhóm]\nA --> B\nend\nG --> Z([End])\n')
        r4 = self.write_json('r4.json', {'requirements': [
            {'status': 'approved', 'id': 'R1', 'kind': 'role', 'name': 'Nhóm', 'quote': 'q'},
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'A', 'quote': 'q'},
            {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'B', 'quote': 'q'},
        ]})
        self.assertEqual(check_diagram(m4, r4)['status'], 'ok')

        m5 = self.write('d5.mmd', 'flowchart TD\nX --> G\nsubgraph G[Nhóm]\nA --> B\nend\n')
        r5 = self.write_json('r5.json', {'requirements': [
            {'status': 'approved', 'id': 'R1', 'kind': 'role', 'name': 'Nhóm', 'quote': 'q'},
            {'status': 'approved', 'id': 'S0', 'kind': 'step', 'name': 'X', 'quote': 'q'},
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'A', 'quote': 'q'},
            {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'B', 'quote': 'q'},
        ]})
        res5 = check_diagram(m5, r5)
        self.assertEqual([(f['code'], f['text']) for f in res5['findings']], [('dead_end', 'B')])

        # 6. Two-way labeled arrow
        m6 = self.write('d6.mmd', 'flowchart TD\nA <-->|Đổi| B\nB --> E([End])\n')
        r6 = self.write_json('r6.json', {'requirements': [
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'A', 'quote': 'q'},
            {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'B', 'quote': 'q'},
            {'status': 'approved', 'id': 'B1', 'kind': 'branch', 'from': 'A', 'condition': 'Đổi', 'to': 'B', 'quote': 'q'},
            {'status': 'approved', 'id': 'B2', 'kind': 'branch', 'from': 'B', 'condition': 'Đổi', 'to': 'A', 'quote': 'q'},
        ]})
        self.assertEqual(check_diagram(m6, r6)['status'], 'ok')

    def test_dead_end_composite_states(self):
        # Escape via P --> [*]
        s1 = self.write('st1.mmd', 'stateDiagram-v2\nstate P {\n[*] --> A\nA --> B\n}\nP --> [*]\n')
        r1 = self.write_json('rs1.json', {'scope': ['step'], 'requirements': [
            {'status': 'approved', 'id': 'S0', 'kind': 'step', 'name': 'P', 'quote': 'q'},
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'A', 'quote': 'q'},
            {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'B', 'quote': 'q'},
        ]})
        self.assertEqual(check_diagram(s1, r1)['status'], 'ok')

        # Cross-boundary ref X --> A & descendant target P --> B where B --> [*]
        s2 = self.write('st2.mmd', 'stateDiagram-v2\nstate P {\n[*] --> A\nB --> [*]\n}\nX --> A\nP --> B\n')
        r2 = self.write_json('rs2.json', {'scope': ['step'], 'requirements': [
            {'status': 'approved', 'id': 'S0', 'kind': 'step', 'name': 'P', 'quote': 'q'},
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'A', 'quote': 'q'},
            {'status': 'approved', 'id': 'S2', 'kind': 'step', 'name': 'B', 'quote': 'q'},
            {'status': 'approved', 'id': 'S3', 'kind': 'step', 'name': 'X', 'quote': 'q'},
        ]})
        self.assertEqual(check_diagram(s2, r2)['status'], 'ok')

        # Composite with no exit -> B is dead_end
        s3 = self.write('st3.mmd', 'stateDiagram-v2\n[*] --> P\nstate P {\n[*] --> A\nA --> B\n}\n')
        res3 = check_diagram(s3, r1)
        self.assertEqual([(f['code'], f['text']) for f in res3['findings']], [('dead_end', 'B')])

    # --- CLI exit codes ---

    def test_cli_exit_codes(self):
        mmd = self.write('c.mmd', 'flowchart TD\nA[Bước 1] --> E([End])\n')
        req_ok = self.write_json('ok.json', {'scope': ['step'], 'requirements': [
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'Bước 1', 'quote': 'q'},
        ]})
        proc_ok, data_ok = self.cli('check-diagram', '--input', mmd, '--requirements', req_ok)
        self.assertEqual(proc_ok.returncode, 0)
        self.assertEqual(data_ok['status'], 'ok')

        req_miss = self.write_json('miss.json', {'scope': ['step'], 'requirements': [
            {'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'Bước khác', 'quote': 'q'},
        ]})
        proc_f, data_f = self.cli('check-diagram', '--input', mmd, '--requirements', req_miss)
        self.assertEqual(proc_f.returncode, 1)
        self.assertEqual(data_f['status'], 'findings')

        req_bad = self.write_json('bad.json', {'requirements': []})
        proc_i, data_i = self.cli('check-diagram', '--input', mmd, '--requirements', req_bad)
        self.assertEqual(proc_i.returncode, 1)
        self.assertEqual(data_i['status'], 'invalid')

        proc_e, data_e = self.cli('check-diagram', '--input', self.root / 'nope.mmd', '--requirements', req_ok)
        self.assertEqual(proc_e.returncode, 1)
        self.assertEqual(data_e['status'], 'error')

    # --- Performance tests (< 3s each, Contract §7) ---

    def test_perf_1mib_general_end_to_end(self):
        lines = ['flowchart TD']
        for i in range(13000):
            lines.append(f'n{i}[Bước {i}] -->|Điều kiện {i}| n{i + 1}[Bước {i + 1}]')
        lines.append('n13000 --> E([End])')
        payload = '\n'.join(lines) + '\n'
        self.assertGreater(len(payload.encode('utf-8')), 750_000)
        self.assertLessEqual(len(payload.encode('utf-8')), MAX_INPUT_BYTES)

        mmd = self.write('perf_general.mmd', payload)
        req = self.write_json('perf_general.json', {
            'scope': ['step'],
            'requirements': [{'status': 'approved', 'id': 'S0', 'kind': 'step', 'name': 'Bước 0', 'quote': 'q'}],
        })
        t0 = time.monotonic()
        res = check_diagram(mmd, req)
        elapsed = time.monotonic() - t0
        self.assertEqual(res['status'], 'findings')
        self.assertEqual(sum(1 for f in res['findings'] if f['code'] == 'dead_end'), 0)
        self.assertLess(elapsed, 3.0)

    def test_perf_large_ampersand_fan_in_fan_out(self):
        left = ' & '.join(f'A{i}[L{i}]' for i in range(200))
        right = ' & '.join(f'B{i}[R{i}]' for i in range(200))
        ends = '\n'.join(f'B{i} --> E([End])' for i in range(200))
        mmd = self.write('perf_amp.mmd', f'flowchart TD\n{left} -->|Chung| {right}\n{ends}\n')
        req = self.write_json('perf_amp.json', {
            'scope': ['branch'],
            'requirements': [{'status': 'approved', 'id': 'B1', 'kind': 'branch', 'condition': 'Chung', 'quote': 'q'}],
        })
        t0 = time.monotonic()
        res = check_diagram(mmd, req)
        elapsed = time.monotonic() - t0
        self.assertEqual(res['status'], 'ok')
        self.assertLess(elapsed, 3.0)

    def test_perf_deep_nested_composites(self):
        depth = 1500
        lines = ['stateDiagram-v2']
        for i in range(depth):
            lines.append(f'state P{i} {{')
        lines.append('[*] --> Leaf')
        for _ in range(depth):
            lines.append('}')
        lines.append('P0 --> [*]')
        mmd = self.write('perf_deep.mmd', '\n'.join(lines) + '\n')
        req = self.write_json('perf_deep.json', {
            'scope': ['step'],
            'requirements': [{'status': 'approved', 'id': 'S1', 'kind': 'step', 'name': 'Leaf', 'quote': 'q'}],
        })
        t0 = time.monotonic()
        res = check_diagram(mmd, req)
        elapsed = time.monotonic() - t0
        self.assertEqual(sum(1 for f in res['findings'] if f['code'] == 'dead_end'), 0)
        self.assertLess(elapsed, 3.0)

    def test_perf_repeated_branch_condition_distinct_endpoints(self):
        n = 1500
        lines = ['flowchart TD']
        reqs = []
        for i in range(n):
            lines.append(f'A{i}[S{i}] -->|OK| B{i}[T{i}]')
            lines.append(f'B{i} --> E([End])')
            reqs.append({'status': 'approved', 'id': f'BR-{i}', 'kind': 'branch', 'from': f'S{i}', 'condition': 'OK', 'to': f'T{i}', 'quote': 'q'})
        mmd = self.write('perf_branch.mmd', '\n'.join(lines) + '\n')
        req = self.write_json('perf_branch.json', {'scope': ['branch'], 'requirements': reqs})
        t0 = time.monotonic()
        res = check_diagram(mmd, req)
        elapsed = time.monotonic() - t0
        self.assertEqual(res['status'], 'ok')
        self.assertLess(elapsed, 3.0)

class T201CommandTests(unittest.TestCase):
    """Hồi quy qua CLI cho cú pháp thực tế và giới hạn tài nguyên."""

    setUp = DiagramCheckerTests.setUp
    write = DiagramCheckerTests.write
    write_json = DiagramCheckerTests.write_json
    cli = DiagramCheckerTests.cli

    def run_diagram(self, content, requirements, scope=None, suffix='.mmd', timeout=5):
        diagram = self.write('regression' + suffix, content)
        req = self.write_json('requirements.json', {
            'scope': scope or ['step', 'role', 'branch'], 'requirements': requirements,
        })
        started = time.monotonic()
        proc = subprocess.run(
            [sys.executable, '-B', str(PACK / 'spec_validators.py'), 'check-diagram',
             '--input', str(diagram), '--requirements', str(req)],
            capture_output=True, timeout=timeout,
        )
        elapsed = time.monotonic() - started
        self.assertIn(proc.returncode, (0, 1), proc.stderr.decode())
        self.assertEqual(proc.stderr, b'')
        result = json.loads(proc.stdout)
        self.assertNotIn(result['status'], ('error', 'invalid'))
        return result, elapsed

    @staticmethod
    def requirement(kind, text, **kwargs):
        key = 'condition' if kind == 'branch' else 'name'
        return {'status': 'approved', 'id': kwargs.pop('id', text), 'kind': kind, key: text, 'quote': text, **kwargs}

    def test_t201_sequence_names_with_spaces(self):
        for declaration in ('', 'participant Khách hàng\nactor Lễ tân\n',
                            'participant KH as Khách hàng\nparticipant LT as Lễ tân\n'):
            message = 'KH->>LT' if ' as ' in declaration else 'Khách hàng->>Lễ tân'
            with self.subTest(declaration=declaration):
                result, _ = self.run_diagram(
                    f'sequenceDiagram\n{declaration}{message}: Đặt phòng\n',
                    [self.requirement('role', 'Khách hàng'), self.requirement('role', 'Lễ tân'),
                     self.requirement('step', 'Đặt phòng')])
                self.assertEqual(result['status'], 'ok', result)

    def test_t201_header_statement_and_attached_class(self):
        for statement in ('graph TD;A-->B', 'graph LR; A-->B',
                          'flowchart TD\nA[N]:::hot-->B'):
            with self.subTest(statement=statement):
                a = 'N' if '[N]' in statement else 'A'
                result, _ = self.run_diagram(statement, [
                    self.requirement('step', a), self.requirement('step', 'B', terminal=True)])
                self.assertEqual(result['status'], 'ok', result)

    def test_t201_accessibility_and_sequence_metadata(self):
        for header, body in (('flowchart TD', 'A'), ('stateDiagram-v2', 'state A'),
                             ('sequenceDiagram', 'A->>B: A')):
            for metadata in ('accTitle: Tên sơ đồ', 'accDescr: Mô tả',
                             'accDescr {\nMô tả nhiều dòng\n}', 'accDescr { mô tả }'):
                with self.subTest(header=header, metadata=metadata):
                    result, _ = self.run_diagram(f'{header}\n{metadata}\n{body}',
                                                [self.requirement('step', 'A')], ['step'])
                    self.assertEqual(result['status'], 'ok', result)
        result, _ = self.run_diagram(
            'sequenceDiagram\ntitle Đặt phòng\nlink A: Trợ giúp @ https://example.test\n'
            'links B: {"Tài liệu": "https://example.test"}\nA->>B: A',
            [self.requirement('step', 'A')], ['step'])
        self.assertEqual(result['status'], 'ok', result)

    def test_t201_autonumber_and_message_semicolon(self):
        result, _ = self.run_diagram('sequenceDiagram\nautonumber 10 10\nA->>B: Gửi;B->>A: Nhận;\n',
                                    [self.requirement('step', 'Gửi'), self.requirement('step', 'Nhận')], ['step'])
        self.assertEqual(result['status'], 'ok', result)

    def test_t201_blank_subgraph_title(self):
        result, _ = self.run_diagram('graph TD\nsubgraph S [ ]\nA\nend',
                                    [self.requirement('step', 'A')], ['step'])
        self.assertEqual(result['status'], 'ok', result)

    def test_t201_multiline_label_and_line_numbers(self):
        content = '# Ví dụ\n\n```mermaid\ngraph TD\nA["Duyệt\nphiếu"] --> B\nB-->C\n```\n'
        result, _ = self.run_diagram(content, [self.requirement('step', 'Duyệt phiếu')], ['step'], '.md')
        self.assertTrue(result['diagrams'][0]['supported'], result)
        self.assertEqual([(f['code'], f['line'], f['text']) for f in result['findings']],
                         [('extra_step', 6, 'B'), ('extra_step', 7, 'C'), ('dead_end', 7, 'C')])

    def test_t201_multiline_quote_preserves_content_and_following_statement(self):
        content = 'graph TD\nA["Duyệt\n%% ghi chú\n\nphiếu"]; B-->C\n'
        result, _ = self.run_diagram(content, [self.requirement('step', 'Duyệt %% ghi chú phiếu')], ['step'])
        self.assertTrue(result['diagrams'][0]['supported'], result)
        self.assertEqual([(f['code'], f['line'], f['text']) for f in result['findings']],
                         [('extra_step', 5, 'B'), ('extra_step', 5, 'C'), ('dead_end', 5, 'C')])

    def test_t201_entities_in_labels(self):
        for header, body in (('graph TD', 'A["#quot;Duyệt#quot; #38; #9829; #lt;x#gt;"]'),
                             ('stateDiagram-v2', 'state "#quot;Duyệt#quot; #38; #9829; #lt;x#gt;" as A'),
                             ('sequenceDiagram', 'A->>B: #quot;Duyệt#quot; #38; #9829; #lt;x#gt;')):
            with self.subTest(header=header):
                result, _ = self.run_diagram(header + '\n' + body,
                    [self.requirement('step', '"Duyệt" & ♥ <x>')], ['step'])
                self.assertEqual(result['status'], 'ok', result)

    def test_t201_nfd_identifiers(self):
        nid = unicodedata.normalize('NFD', 'Duyệt')
        for header, body in (('graph TD', f'{nid}[A] --> E([End])\nDuyệt --> E'),
                             ('stateDiagram-v2', f'state "A" as {nid}\n[*] --> Duyệt\n{nid} --> [*]'),
                             ('sequenceDiagram', f'participant {nid} as Người duyệt\nDuyệt->>B: A')):
            with self.subTest(header=header):
                reqs = [self.requirement('step', 'A')]
                scope = ['step']
                if header == 'sequenceDiagram':
                    reqs += [self.requirement('role', 'Người duyệt'), self.requirement('role', 'B')]
                    scope.append('role')
                result, _ = self.run_diagram(header + '\n' + body, reqs, scope)
                self.assertEqual(result['status'], 'ok', result)

    def test_t201_speed_and_depth(self):
        cases = {
            '50000_nodes': ('graph TD\nsubgraph G[N]\n' + '\n'.join(f'N{i}' for i in range(50000)) + '\nend', 'ok'),
            '20000_bad_shapes': ('graph TD\n' + 'A((x) & ' * 20000, 'unsupported'),
            '200000_note_spaces': ('sequenceDiagram\nnote over a' + ' ' * 200000 + 'b', 'unsupported'),
            '30000_subgraphs': ('graph TD\n' + '\n'.join(f'subgraph G{i}[N]' for i in range(30000)) +
                                '\nA\n' + 'end\n' * 30000, 'ok'),
        }
        for name, (content, expected) in cases.items():
            with self.subTest(name=name):
                self.assertLessEqual(len(content.encode()), MAX_INPUT_BYTES)
                result, elapsed = self.run_diagram(content, [self.requirement('role', 'N')], ['role'])
                self.assertEqual(result['status'], expected, result)
                self.assertLess(elapsed, 5)

    def test_t201_branch_messages_name_endpoints(self):
        reqs = [self.requirement('branch', 'Có', id=f'B{i}', **{'from': src, 'to': dst})
                for i, (src, dst) in enumerate((('A', 'B'), ('C', 'D'), ('E', 'F')))]
        result, _ = self.run_diagram('graph TD\nA-->|Có|Z\nC-->|Có|Y\nE-->|Có|X', reqs, ['branch'])
        branches = [f for f in result['findings'] if f['code'] in ('missing_branch', 'extra_branch')]
        self.assertEqual(len(branches), 6)
        for f, (src, dst) in zip(branches[:3], (('A', 'B'), ('C', 'D'), ('E', 'F'))):
            self.assertIn(f'"{src}"', f['message'])
            self.assertIn(f'"{dst}"', f['message'])
        for f, (src, dst) in zip([f for f in branches if f['code'] == 'extra_branch'],
                                 (('A', 'Z'), ('C', 'Y'), ('E', 'X'))):
            self.assertIn(f'"{src}"', f['message'])
            self.assertIn(f'"{dst}"', f['message'])

    def test_t201_refactor_preserves_repeated_group_endpoints(self):
        content = ('graph TD\nsubgraph G[N]\nA\nB\nend\nB-->B & B\n'
                   'G-->E([End])\nX-->B')
        result, _ = self.run_diagram(content, [self.requirement('role', 'N')], ['role'])
        self.assertEqual([(f['code'], f['text']) for f in result['findings']], [('dead_end', 'B')])

    def test_t201_open_terminal(self):
        result, _ = self.run_diagram('graph TD\nA-->B', [self.requirement('step', 'A'),
            self.requirement('step', 'B', status='open', terminal=True)], ['step'])
        self.assertEqual(result['status'], 'ok', result)
        self.assertTrue(result['questions'][0]['found'])

    def test_t201_sample_quotes_prove_branches(self):
        source = ROOT / 'sample-project/booking-flow-source.md'
        requirements = ROOT / 'sample-project/booking-flow-requirements.json'
        data = json.loads(requirements.read_text())
        branches = {r['id']: r for r in data['requirements'] if r['kind'] == 'branch'}
        self.assertEqual(branches['BR-07']['quote'],
                         'Với yêu cầu đã tạo, nếu còn kỹ thuật viên, điều phối viên phân công kỹ thuật viên.')
        self.assertEqual(branches['BR-08']['quote'],
                         'Với yêu cầu đã tạo, nếu khách hủy trước giờ hẹn, hệ thống cập nhật trạng thái đã hủy.')
        proc, result = self.cli('check-diagram', '--input', ROOT / 'sample-project/booking-flow.md',
                                '--requirements', requirements, '--source', source)
        self.assertEqual(proc.returncode, 0, result)
        self.assertEqual(result['status'], 'ok')


class T203RegressionTests(unittest.TestCase):
    """Hồi quy các ca đã đối chiếu với Mermaid 11.17.2 trong T-203."""

    setUp = DiagramCheckerTests.setUp
    write = DiagramCheckerTests.write
    write_json = DiagramCheckerTests.write_json
    cli = DiagramCheckerTests.cli
    parse_str = MermaidParserTests.parse_str
    run_diagram = T201CommandTests.run_diagram
    requirement = staticmethod(T201CommandTests.requirement)

    def test_t203_subgraph_first_closed_membership(self):
        content = ('flowchart TD\nS([Bắt đầu]) --> B\nsubgraph SG1 [Phòng A]\n'
                   'A[Bước treo]\nend\nsubgraph SG2 [Phòng B]\n'
                   'B[Bước chính] -->|Chuyển| A\nend\nSG2 --> E([Kết thúc])')
        result, _ = self.run_diagram(content, [self.requirement('step', 'Bước treo'),
                                              self.requirement('step', 'Bước chính')], ['step'])
        self.assertEqual([(f['code'], f['text'], f['line']) for f in result['findings']],
                         [('dead_end', 'Bước treo', 4)])
        parsed = self.parse_str(content)
        self.assertEqual(parsed.subgraph_members, {'SG1': ['A'], 'SG2': ['B']})

        outside = ('flowchart TD\nA[Bước treo]\nsubgraph SG2 [Phòng B]\n'
                   'B[Bước chính] --> A\nend\nSG2 --> E([Kết thúc])')
        result, _ = self.run_diagram(outside, [self.requirement('step', 'Bước treo'),
                                              self.requirement('step', 'Bước chính')], ['step'])
        self.assertEqual(result['status'], 'ok', result)
        self.assertEqual(self.parse_str(outside).subgraph_members['SG2'], ['B', 'A'])
        nested = self.parse_str('flowchart TD\nsubgraph P\nA\nsubgraph Q\nA --> B\nend\nend')
        self.assertTrue(nested.supported, nested.error_reason)
        self.assertEqual(nested.subgraph_members, {'P': ['Q'], 'Q': ['A', 'B']})

    def test_t203_sequence_cross_in_id_is_unsupported(self):
        for content, line in (
            ('sequenceDiagram\nparticipant bo-xu-ly as Bộ xử lý\n'
             'participant kho-hang as Kho hàng\nbo-xu-ly->>kho-hang: Gửi', 4),
            ('sequenceDiagram\nparticipant A\nA->>bo-xu-ly: Gửi', 3),
            ('sequenceDiagram\nA->>B->>C: Gửi', 2),
        ):
            with self.subTest(content=content):
                parsed = self.parse_str(content)
                self.assertFalse(parsed.supported)
                self.assertEqual(parsed.error_line, line)
                self.assertIn(f'Dòng {line}', parsed.error_reason)
                self.assertEqual(parsed.roles, [])
                result, _ = self.run_diagram(content, [self.requirement('step', 'Gửi')], ['step'])
                self.assertEqual(result['status'], 'unsupported', result)
                self.assertEqual(result['findings'], [])
        result, _ = self.run_diagram(
            'sequenceDiagram\nparticipant phieu-xuat as Phiếu\n'
            'kho-hang->>bo-ly: Gửi\nA-xB: Nhận',
            [self.requirement('role', role) for role in ('Phiếu', 'kho-hang', 'bo-ly', 'A', 'B')]
            + [self.requirement('step', text) for text in ('Gửi', 'Nhận')])
        self.assertEqual(result['status'], 'ok', result)

    def test_t203_state_semicolon_only_at_end(self):
        for body in ('[*] --> S1; S1 --> S2 : Duyệt; S2 --> [*]',
                     'S1 : Nháp; S2 : Duyệt', 'S1 --> S2 : Duyệt; Tiếp',
                     'S1 : "Nháp; Duyệt"', 'state "Nháp; Duyệt" as S1',
                     'S1 --> S2;;'):
            with self.subTest(body=body):
                parsed = self.parse_str('stateDiagram-v2\n' + body)
                self.assertFalse(parsed.supported)
                self.assertEqual(parsed.error_line, 2)
                self.assertIn('Dòng 2', parsed.error_reason)
        for header in ('stateDiagram-v2', 'stateDiagram-v2;'):
            with self.subTest(header=header):
                result, _ = self.run_diagram(
                    header + '\n[*] --> S1;\nS1 : Nháp #59;\n'
                    'S1 --> S2 : Duyệt #59;;\nS2 : Xong;\nS2 --> [*];',
                    [self.requirement('step', 'Nháp ;'), self.requirement('step', 'Xong'),
                     self.requirement('branch', 'Duyệt ;')], ['step', 'branch'])
                self.assertEqual(result['status'], 'ok', result)
        parsed = self.parse_str('stateDiagram-v2; S1 --> S2')
        self.assertFalse(parsed.supported)
        self.assertEqual(parsed.error_line, 1)

    def test_t203_unentered_composite_does_not_enter_children(self):
        for nested in (False, True):
            for entry in ('', '[*] --> P\n', '[*] --> Q\n'):
                if not nested and 'Q' in entry:
                    continue
                with self.subTest(nested=nested, entry=entry):
                    content = ('stateDiagram-v2\n[*] --> A\nA --> [*]\n' + entry
                               + ('state Q {\n' if nested else '')
                               + 'state P {\nstate "Bước chưa nối" as B\n}\n'
                               + ('}\n' if nested else ''))
                    labels = ('A', 'P', 'Bước chưa nối', 'Q') if nested else ('A', 'P', 'Bước chưa nối')
                    result, _ = self.run_diagram(content,
                        [self.requirement('step', label) for label in labels], ['step'])
                    self.assertEqual([(f['code'], f['text']) for f in result['findings']],
                                     [('dead_end', 'Bước chưa nối')] if entry else [])
        result, _ = self.run_diagram(
            'stateDiagram-v2\n[*] --> P\nstate P {\n[*] --> A\nA --> [*]\n}',
            [self.requirement('step', 'P'), self.requirement('step', 'A')], ['step'])
        self.assertEqual(result['status'], 'ok', result)

    def test_t203_odd_quotes_in_free_text_preserve_newlines(self):
        sequence = self.parse_str(
            'sequenceDiagram\nparticipant NV as Màn hình 15"\n'
            'Note right of NV: Màn hình 15"\nNV->>QL: Màn hình 15"\n'
            'note over NV\nMàn hình 15"\nend note\nNV->>QL: Gửi phiếu')
        self.assertTrue(sequence.supported, sequence.error_reason)
        self.assertEqual([r.name for r in sequence.roles], ['Màn hình 15"', 'QL'])
        self.assertEqual([(text, line) for text, line, _ in sequence.seq_steps],
                         [('Màn hình 15"', 4), ('Gửi phiếu', 8)])
        state = self.parse_str(
            'stateDiagram-v2\nA : Màn hình 15"\nA --> B : Nhãn 15"\n'
            'note right of B : Màn hình 15"\nnote left of A\nstate "15\n'
            'end note\nstate "Duyệt\nphiếu" as C\nB --> C\nC --> [*]')
        self.assertTrue(state.supported, state.error_reason)
        self.assertEqual(state.nodes['A'].label, 'Màn hình 15"')
        self.assertEqual(state.edges[0].condition, 'Nhãn 15"')
        self.assertEqual(state.nodes['C'].label, 'Duyệt\nphiếu')
        self.assertEqual(state.edges[1].line, 10)
        bad = self.parse_str('flowchart TD\nA[Kiểm tra màn hình 15"]\nA --> E([Kết thúc])')
        self.assertFalse(bad.supported)
        self.assertEqual(bad.error_line, 2)
        valid = self.parse_str('flowchart TD\nA["Kiểm tra\nmàn hình 15#quot;"]\nA --> E([Kết thúc])')
        self.assertTrue(valid.supported, valid.error_reason)
        self.assertEqual(valid.nodes['A'].label, 'Kiểm tra\nmàn hình 15"')
        self.assertEqual(valid.edges[0].line, 4)

    def test_t203_small_sequence_syntax_and_subgraph_entity(self):
        for autonumber in ('autonumber', 'autonumber 10', 'autonumber 10 5', 'autonumber off'):
            with self.subTest(autonumber=autonumber):
                result, _ = self.run_diagram(
                    'sequenceDiagram\n' + autonumber + '\nparticipant HT as Hệ thống: CRM\n'
                    'alt Có\nHT->>B: Gửi\nend %% hết nhánh\nB->>HT: Nhận',
                    [self.requirement('role', 'Hệ thống: CRM'), self.requirement('role', 'B'),
                     self.requirement('step', 'Gửi'), self.requirement('step', 'Nhận'),
                     self.requirement('branch', 'Có')])
                self.assertEqual(result['status'], 'ok', result)
        result, _ = self.run_diagram('flowchart TD\nsubgraph "Phòng #38; Ban"\nA\nend',
                                    [self.requirement('role', 'Phòng & Ban')], ['role'])
        self.assertEqual(result['status'], 'ok', result)
        plain = self.parse_str('flowchart TD\nsubgraph Phòng #38; Ban\nA\nend')
        self.assertFalse(plain.supported)
        self.assertEqual(plain.error_line, 2)
        plain_valid = self.parse_str('flowchart TD\nsubgraph Phòng ban\nA\nend')
        self.assertTrue(plain_valid.supported, plain_valid.error_reason)

    def test_t203_documented_source_case_and_main_endpoint_names(self):
        readme = (PACK / 'README.md').read_text(encoding='utf-8')
        self.assertIn('case-sensitive', readme)
        self.assertIn('`from`/`to` của nhánh dùng `name` chính của bước', readme)
        content = 'flowchart TD\nA[Duyệt] -->|Từ chối| B[Trả lại]\nB --> E([Kết thúc])'
        diagram = self.write('main-names.mmd', content)
        source = self.write('source.md', 'Duyệt phiếu. Trả phiếu. Từ chối.')
        reqs = [self.requirement('step', 'Duyệt phiếu', aliases=['Duyệt']),
                self.requirement('step', 'Trả phiếu', aliases=['Trả lại']),
                self.requirement('branch', 'Từ chối', **{'from': 'Duyệt phiếu', 'to': 'Trả phiếu'})]
        requirements = self.write_json('main-names.json', {'scope': ['step', 'branch'], 'requirements': reqs})
        self.assertEqual(check_diagram(diagram, requirements, source)['status'], 'ok')
        source.write_text('duyệt phiếu. Trả phiếu. Từ chối.', encoding='utf-8')
        result = check_diagram(diagram, requirements, source)
        self.assertEqual([(f['code'], f['text']) for f in result['findings']],
                         [('quote_not_found', 'Duyệt phiếu')])
        reqs[-1].update({'from': 'Duyệt', 'to': 'Trả lại'})
        diagram.write_text('flowchart TD\nA[Duyệt phiếu] -->|Từ chối| B[Trả phiếu]\n'
                           'B --> E([Kết thúc])', encoding='utf-8')
        requirements = self.write_json('alias-endpoints.json', {'scope': ['step', 'branch'], 'requirements': reqs})
        result = check_diagram(diagram, requirements)
        self.assertEqual([f['code'] for f in result['findings']], ['missing_branch', 'extra_branch'])


if __name__ == '__main__':
    unittest.main()

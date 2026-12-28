# SPDX-License-Identifier: MIT
import codecs
import csv
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from core.engine import CORE_SKILLS, init
from scripts.allowlist_tool import working_inventory, inventory, SAMPLE_FIXTURES
from tests.helpers import ROOT, module

memory = module('p2_memory', 'packs/tools/local-memory/local_memory.py')
tracker = module('p2_tracker', 'packs/tools/csv-json-tracker/tracker.py')
factory = module('p2_factory', 'packs/tools/test-data-factory/factory.py')


class SkillTests(unittest.TestCase):
    def test_frontmatter_routing_and_size(self):
        self.assertEqual({p.name for p in (ROOT / 'core/skills').iterdir() if p.is_dir()}, set(CORE_SKILLS))
        for name in CORE_SKILLS:
            text = (ROOT / 'core/skills' / name / 'SKILL.md').read_text(encoding='utf-8')
            self.assertLessEqual(len(text.splitlines()), 180)
            parts = text.split('---', 2)
            self.assertEqual(parts[0], '')
            fields = dict(line.split(': ', 1) for line in parts[1].strip().splitlines())
            self.assertEqual(fields['name'], name)
            self.assertEqual(fields['license'], 'MIT')
            desc = json.loads(fields['description'])
            self.assertLess(len(desc), 950)
            self.assertIn('Not for', desc)
            self.assertRegex(desc, r'[à-ỹ]')
            self.assertIn('Vietnamese', text)
            self.assertIn('~/.claude/ba-ai-os/safety-floor.md', text)

    def test_embedded_floor_is_seven_lines_and_covers_core(self):
        core = (ROOT / 'core/safety-floor.md').read_text()
        block = core[core.index('## Safety Floor (Embedded)'):].strip()
        self.assertEqual(len(block.splitlines()), 7)
        for name in CORE_SKILLS:
            text = (ROOT / 'core/skills' / name / 'SKILL.md').read_text()
            self.assertEqual(text[text.index('## Safety Floor (Embedded)'):].strip(), block)
        for concept in ['facts, owners, deadlines, severity, root causes, or estimates',
                        'Read/Plan', 'explicit human approval', 'Facts, Assumptions, and Recommendations',
                        'one rule, one place', 'MUST', 'SHALL', 'phải', 'không được', 'numbers, IDs, enums, field names']:
            self.assertIn(concept, core[:core.index('## Safety Floor (Embedded)')])
            self.assertIn(concept, block)
        self.assertIn('Inspect actual files/results', block)

    def test_no_dangling_skill_refs_or_tool_refs(self):
        for name in CORE_SKILLS:
            text = (ROOT / 'core/skills' / name / 'SKILL.md').read_text()
            for ref in re.findall(r'\bba-[a-z]+(?:-[a-z]+)+\b', text):
                if ref != 'ba-ai-os':
                    self.assertIn(ref, CORE_SKILLS)
            for tool in re.findall(r'packs/([a-z-]+)/([a-z_]+\.py)', text):
                self.assertTrue((ROOT / 'packs/tools' / tool[0] / tool[1]).is_file())

    def test_sample_memory_roundtrip_in_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'project'
            shutil.copytree(ROOT / 'sample-project', project)
            store = memory.LocalMemory(project)
            for file in ['STATUS.md', 'facts.md', 'decisions/ADR-001.md']:
                self.assertIn('HomeCare', store.read(file))
            before = store.read('STATUS.md')
            store.initialize()
            self.assertEqual(before, store.read('STATUS.md'))
            store.write('STATUS.md', before + '\nĐã kiểm thử read-back.\n')
            self.assertIn('read-back', store.read('STATUS.md'))
            store.write_decision(2, '# ADR-002 — Quyết định giả lập\n')
            self.assertIn('ADR-002', store.read('decisions/ADR-002.md'))

    def audit_cli(self, name):
        result = subprocess.run([sys.executable, str(ROOT / 'packs/tools/csv-json-tracker/tracker.py'),
                                 'audit', str(ROOT / 'sample-project' / name), '--require',
                                 'owner,acceptance_criteria', '--as-of', '2026-12-14'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_sample_backlog_assessable_but_has_defects(self):
        result = self.audit_cli('backlog.csv')
        self.assertTrue(result['audit_ready'])
        self.assertEqual(result['fetched_count'], 12)
        self.assertEqual(result['missing_values_by_field'], {'owner': 3, 'acceptance_criteria': 3})
        stale = result['stale_check']['stale_items']
        self.assertEqual({i['id'] for i in stale if i['status'] == 'in_progress'}, {'HC-002', 'HC-004', 'HC-007', 'HC-010'})
        for item in result['items']:
            self.assertTrue('2026-10-01' <= item['updated_at'] <= '2026-12-01')

    def test_sample_missing_column_is_unassessable(self):
        result = self.audit_cli('backlog-missing-owner-col.csv')
        self.assertFalse(result['audit_ready'])
        self.assertIn('owner', result['unassessable_fields'])
        self.assertIn('Không đánh giá được', result['field_assessments']['owner']['assessment'])
        self.assertIsNone(result['missing_values_by_field']['owner'])

    def test_sample_factory_end_to_end_and_fk(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, str(ROOT / 'packs/tools/test-data-factory/factory.py'),
                                     '--ddl', str(ROOT / 'sample-project/schema.sql'),
                                     '--rows', str(ROOT / 'sample-project/rows.json'), '--output', tmp],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            output = Path(tmp)
            rows = json.loads((output / 'data.json').read_text())
            self.assertEqual(list(rows), ['customers', 'technicians', 'service_orders'])
            connection = factory.connect((ROOT / 'sample-project/schema.sql').read_text())
            self.addCleanup(connection.close)
            connection.executescript((output / 'data.sql').read_text())
            self.assertEqual(connection.execute('PRAGMA foreign_keys').fetchone()[0], 1)
            self.assertEqual(connection.execute('PRAGMA foreign_key_check').fetchall(), [])
            for table, data in rows.items():
                path = output / (table + '.csv')
                self.assertTrue(path.read_bytes().startswith(codecs.BOM_UTF8))
                with path.open(encoding='utf-8-sig', newline='') as f:
                    self.assertEqual(len(list(csv.DictReader(f))), len(data))
                self.assertEqual(connection.execute('SELECT count(*) FROM ' + table).fetchone()[0], len(data))
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO service_orders VALUES (99,999,1,'BOOKED',0,'2026-12-01')")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO service_orders VALUES (99,1,1,'UNKNOWN',-1,'2026-12-01')")

    def test_sample_csv_bom_and_init_preservation(self):
        for name in ['issues.csv', 'backlog.csv', 'backlog-missing-owner-col.csv']:
            self.assertTrue((ROOT / 'sample-project' / name).read_bytes().startswith(codecs.BOM_UTF8))
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            shutil.copytree(ROOT / 'sample-project', repo / 'sample-project')
            before = {p.relative_to(repo): p.read_bytes() for p in repo.rglob('*') if p.is_file()}
            init(repo)
            self.assertTrue(all((repo / p).read_bytes() == value for p, value in before.items()))

    def test_allowlist_narrow_fixtures_without_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in SAMPLE_FIXTURES | {'other/.ba-os/STATUS.md', 'sample-project/.ba-os/secret.md',
                                            'sample-project/.ba-os/decisions/ADR-002.md', '.ba-os/facts.md',
                                            'local/private.md', 'README.md'}:
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('Dữ liệu giả lập')
            self.assertEqual(set(working_inventory(root)), SAMPLE_FIXTURES | {'README.md'})
            with patch('scripts.allowlist_tool.subprocess.run', return_value=subprocess.CompletedProcess([], 1, b'')):
                self.assertEqual(set(inventory(root)), SAMPLE_FIXTURES | {'README.md'})

    def test_ten_numbered_homecare_pitfalls(self):
        text = (ROOT / 'docs/ba-ai-pitfalls.md').read_text()
        self.assertEqual(re.findall(r'^(\d+)\. ', text, re.M), list(map(str, range(1, 11))))
        blocks = re.split(r'^\d+\. ', text, flags=re.M)[1:]
        for block in blocks:
            self.assertIn('Tình huống (HomeCare)', block)
            self.assertIn('AI làm sai:', block)
            self.assertIn('Hậu quả:', block)
            self.assertIn('Lớp chặn trong `ba-ai-os`:', block)
            self.assertTrue(5 <= len(block.strip().splitlines()) <= 7)

    def test_w2_skill_count_edge_dimensions_and_pack_fallback(self):
        self.assertEqual(len(CORE_SKILLS), 10)
        self.assertLess(len((ROOT / 'core/safety-floor.md').read_bytes()), 2200)
        spec = (ROOT / 'core/skills/ba-requirement-spec/SKILL.md').read_text()
        for dimension in ['Empty/null', 'Boundary/limits', 'Format/encoding', 'Concurrency/race',
                          'Idempotency/retry', 'Permissions/RBAC', 'State transitions',
                          'Integration/timeout', 'Timezone/DST', 'Partial failure',
                          'Migration/backward-compat', 'Audit/compliance']:
            self.assertIn(dimension, spec)
        for name in CORE_SKILLS:
            text = (ROOT / 'core/skills' / name / 'SKILL.md').read_text()
            self.assertTrue(45 <= len(text.splitlines()) <= 70, name)
            for token in ['to-md', '~/.claude/ba-ai-os/packs/PACK/` exists', 'disabled', 'Markdown']:
                self.assertIn(token, text)
            # profile.toml chỉ có ở checkout, không được cài vào HOME.
            self.assertNotIn('profile.toml', text)

    def test_w2_sample_api_and_wireframe_validate(self):
        validator = ROOT / 'packs/tools/spec-validators/spec_validators.py'
        result = subprocess.run([sys.executable, '-B', str(validator), 'validate-openapi',
                                 str(ROOT / 'sample-project/api-booking.openapi.json')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'valid')
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'wireframe.html'
            result = subprocess.run([sys.executable, '-B', str(validator), 'build-wireframe',
                                     '--input', str(ROOT / 'sample-project/wireframe-booking.json'),
                                     '--output', str(target)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('HomeCare', target.read_text())

    def test_configured_tools_precede_defaults(self):
        floor = ' '.join((ROOT / 'core/safety-floor.md').read_text(encoding='utf-8').split())
        rule6_cfg = 'with the configured converter'
        rule6_default = 'or `office_docs.py to-md` by default'
        self.assertIn(rule6_cfg, floor)
        self.assertIn(rule6_default, floor)
        self.assertLess(floor.index(rule6_cfg), floor.index(rule6_default))
        self.assertIn('microsoft/markitdown', floor)
        embedded_bullet = (
            'Convert non-Markdown documents with the configured converter, '
            'or office_docs.py to-md when none is configured; read cached Markdown to save tokens.'
        )
        self.assertIn(embedded_bullet, floor)
        conv_cfg = "Before document ingest, convert with the document converter that the user's or project's instructions name"
        conv_default = 'when they name none, run `office-docs/office_docs.py to-md FILE`.'
        office_cfg = (
            "When those instructions name an Office tool, create and check Office files with "
            "that tool and keep this skill's sections, columns and data checks;"
        )
        office_default = 'the `office_docs.py` write and verify commands below are the default when none is named.'
        old_disabled = 'If office-docs or spec-validators is disabled'
        new_disabled = (
            'If office-docs is disabled and no Office tool is configured, return Markdown '
            'tables/spec text. If spec-validators is disabled, mark validation unexecuted. '
            'State what did not run and which pack would enable it.'
        )
        for name in CORE_SKILLS:
            text = (ROOT / 'core/skills' / name / 'SKILL.md').read_text(encoding='utf-8')
            norm = ' '.join(text.split())
            self.assertNotIn(old_disabled, norm, name)
            for phrase in (conv_cfg, conv_default, office_cfg, office_default, new_disabled, embedded_bullet):
                self.assertIn(phrase, norm, name)
            self.assertLess(norm.index(conv_cfg), norm.index(conv_default), name)
            self.assertLess(norm.index(office_cfg), norm.index(office_default), name)

    def test_backlog_audit_workbook_matches_spec(self):
        pack_dir = str(ROOT / 'packs/tools/office-docs')
        added = pack_dir not in sys.path
        if added:
            sys.path.insert(0, pack_dir)
            self.addCleanup(lambda: sys.path.remove(pack_dir) if pack_dir in sys.path else None)
        import xlsx_writer
        envelope = {
            'status': 'ok',
            'pagination_complete': True,
            'fetched_count': 1,
            'total_known': 1,
            'audit_ready': True,
            'available_fields': ['id', 'title', 'status', 'owner'],
            'missing_fields': [],
            'unassessable_fields': [],
            'field_assessments': {'owner': {'missing_value_count': 1, 'assessment': 'Đánh giá được'}},
            'items': [{'id': 'T-1', 'title': 'Mục mẫu', 'status': 'todo', 'owner': ''}],
        }
        spec = xlsx_writer.build_audit_workbook_spec(envelope)
        text = (ROOT / 'core/skills/ba-backlog-audit/SKILL.md').read_text(encoding='utf-8')
        norm = ' '.join(text.split())
        match = re.search(
            r'these sheets:\s+(\w+)\s+\(([^,]+),[^)]+\),\s+(\w+)\s+\(([^,]+),[^)]+\),\s+'
            r'(\w+)\s+\(([^)]+)\)\s+and\s+(\w+)\s+\(',
            norm,
        )
        self.assertIsNotNone(match)
        skill_sheets = [match.group(1), match.group(3), match.group(5), match.group(7)]
        self.assertEqual(skill_sheets, [sheet['name'] for sheet in spec['sheets']])
        by_name = {sheet['name']: sheet for sheet in spec['sheets']}
        self.assertEqual(len(skill_sheets), 4)
        self.assertEqual([h.strip() for h in match.group(2).split('|')], by_name[skill_sheets[0]]['headers'])
        self.assertEqual([h.strip() for h in match.group(4).split('|')], by_name[skill_sheets[1]]['headers'])
        self.assertEqual(len(by_name[skill_sheets[1]]['headers']), 5)
        self.assertEqual(len(by_name[skill_sheets[1]]['rows']), 1)
        self.assertEqual([h.strip() for h in match.group(6).split('|')], by_name[skill_sheets[2]]['headers'])

    def test_weekly_status_prefers_project_status_before_ba_os(self):
        text = (ROOT / 'core/skills/ba-weekly-status/SKILL.md').read_text(encoding='utf-8')
        norm = ' '.join(text.split())
        step1_cfg = (
            "Find the status source first: the living status file that the project's "
            "instructions name; otherwise the project's own `STATUS.md`;"
        )
        step1_default = 'otherwise `./.ba-os/STATUS.md`.'
        step2_guard = 'When `.ba-os/` is the status source'
        step5_cfg = (
            "For requested status updates, write only to the source found in step 1. "
            "Follow the update workflow that the project's instructions name, such as "
            "a skill that pulls, commits and pushes. When they name none, edit a project "
            "status file directly,"
        )
        step5_default = 'and update `.ba-os/` with `local_memory.py . write --path STATUS.md --text CONTENT`.'
        for phrase in (step1_cfg, step1_default, step2_guard, step5_cfg, step5_default):
            self.assertIn(phrase, norm)
        self.assertLess(norm.index(step1_cfg), norm.index(step1_default))
        self.assertLess(norm.index(step1_default), norm.index('local_memory.py . read'))
        self.assertLess(norm.index(step2_guard), norm.index('local_memory.py . init'))
        self.assertLess(norm.index(step5_cfg), norm.index(step5_default))

    def test_routing_descriptions_pinned_byte_identical(self):
        pinned = {
            'ba-discovery-and-options': (
                'Use when no solution/baseline is approved and the output is problem framing, '
                'evidence gathering, Option A/B/C trade-offs, a recommended direction or proposal ADR, '
                'including a decision deck in Word/PPTX. Vietnamese cues: khảo sát bài toán, so sánh '
                'phương án, chọn giải pháp, phân tích trade-off, viết ADR đề xuất hướng đi. Not for CR '
                'impact against an existing baseline (ba-change-impact), detailed SRS/User Stories/AC '
                '(ba-requirement-spec), or weekly progress (ba-weekly-status).'
            ),
            'ba-meeting-to-action': (
                'Use when meeting notes/transcripts need Minutes of Meeting (MOM), agreed Decisions, '
                'Action Items and Open Questions, including export MOM to Word and saving agreed facts '
                'locally. Vietnamese cues: viết biên bản họp, tóm tắt cuộc họp, tách action items, lọc '
                'quyết định từ note họp, xuất MOM Word. Not for exactly one bug/feature ticket '
                '(ba-work-item-intake), cross-source weekly progress (ba-weekly-status), or a proposed '
                'solution ADR (ba-discovery-and-options).'
            ),
            'ba-requirement-spec': (
                'Use when a chosen solution needs an SRS/BRD, detailed User Stories, Business Rules or '
                'measurable acceptance criteria, including export of that spec to Word. Vietnamese cues: '
                'viết đặc tả, soạn user story, tiêu chí chấp nhận, xuất đặc tả Word. Not for choosing a '
                'solution/ADR (ba-discovery-and-options), CR impact against a baseline (ba-change-impact), '
                'OpenAPI/UI handoff (ba-api-ui-blueprint), a ticket (ba-work-item-intake), or QA RTM '
                '(ba-verify-and-demo).'
            ),
            'ba-change-impact': (
                'Use when a Change Request or requirement revision must be assessed against an existing '
                'system/baseline/spec, yielding a Change Impact Matrix and Go/No-Go/Split recommendation, '
                'including Word/Excel export. Vietnamese cues: đánh giá tác động thay đổi, phân tích ảnh '
                'hưởng CR, rà soát đổi yêu cầu, change impact analysis. Not for options before a baseline '
                'exists (ba-discovery-and-options), greenfield SRS/AC (ba-requirement-spec), ticket '
                'payloads, or backlog hygiene (ba-backlog-audit).'
            ),
            'ba-api-ui-blueprint': (
                'Use when requirements need Dev/UI handoff: OpenAPI 3.0/3.1 JSON contract, UI ↔ API ↔'
                ' DB Field Mapping, interactive HTML wireframe, Mermaid validation or Offline Diagram'
                ' Preview; also when an existing process/flow diagram, even a short one, must be '
                'compared with its requirements for missing or wrong steps, roles or branches. '
                'Vietnamese cues: thiết kế API contract, viết OpenAPI, lập bảng mapping UI API DB, vẽ'
                ' wireframe HTML bấm thử, kiểm tra sơ đồ Mermaid, sơ đồ quy trình có khớp yêu cầu '
                'không, sơ đồ thiếu bước nào, flow vẽ đúng chưa, tài liệu bàn giao Dev. Not for '
                'business SRS/User Stories/AC (ba-requirement-spec), QA Test Cases/RTM/seed data '
                '(ba-verify-and-demo), or solution discovery.'
            ),
            'ba-work-item-intake': (
                'Use when a discrete bug or feature needs exactly one tracker-ready Work Item draft, '
                'duplicate check or ticket payload. Vietnamese cues: tạo ticket, ghi nhận lỗi, lập bug, '
                'nháp work item. Not for MOM/decisions/action items from meeting notes '
                '(ba-meeting-to-action), CR impact across an existing baseline (ba-change-impact), full '
                'SRS (ba-requirement-spec), backlog audit or weekly status.'
            ),
            'ba-backlog-audit': (
                'Use when an existing backlog export needs per-ID missing-owner/AC findings, staleness '
                'and coverage checks, including export audit to Excel. Vietnamese cues: rà soát backlog, '
                'audit backlog, ticket thiếu owner, xuất audit Excel. Not for weekly executive progress '
                '(ba-weekly-status), CR impact (ba-change-impact), one ticket (ba-work-item-intake), or '
                'exporting QA testcases/RTM (ba-verify-and-demo).'
            ),
            'ba-verify-and-demo': (
                'Use when approved requirements/AC need QA Test Cases, RTM or FK-checked Desk Check/Demo '
                'seed data, including export testcase/RTM to Excel. Vietnamese cues: viết testcase, ma '
                'trận truy vết, dữ liệu demo, kiểm thử biên, xuất testcase Excel. Not for new business '
                'AC/SRS (ba-requirement-spec), OpenAPI/UI/API/DB mapping or wireframes '
                '(ba-api-ui-blueprint), backlog hygiene, or bug intake.'
            ),
            'ba-weekly-status': (
                'Use when multiple project sources need a weekly/sprint progress report, executive status '
                'brief or Weekly Deck, including Word/PPTX export, or a standalone update of living '
                'project status. Vietnamese cues: báo cáo tuần, tiến độ sprint, cập nhật STATUS, xuất báo '
                'cáo tuần PowerPoint. Not for MOM/actions from one meeting (ba-meeting-to-action), '
                'choosing options/ADR before approval (ba-discovery-and-options), or per-ID backlog '
                'defects (ba-backlog-audit).'
            ),
        }
        pinned['ba-memory'] = 'Use when a project with .ba-os/ needs local fact recall or approved fact storage: nhớ giúp, ghi fact, dự án này đã chốt gì, lưu vào bộ nhớ, recall an earlier decision or convention; also when the user asks to open the kit control panel: mở bảng điều khiển. Not for projects connected to Agent Memory (use its own skill), meeting minutes or action extraction (ba-meeting-to-action), or weekly/status reports (ba-weekly-status).'
        self.assertEqual(set(pinned), set(CORE_SKILLS))
        for name, expected in pinned.items():
            raw = (ROOT / 'core/skills' / name / 'SKILL.md').read_bytes()
            desc_lines = [line for line in raw.split(b'\n') if line.startswith(b'description:')]
            self.assertEqual(len(desc_lines), 1, name)
            expected_line = b'description: ' + json.dumps(expected, ensure_ascii=False).encode('utf-8')
            self.assertEqual(desc_lines[0], expected_line, name)

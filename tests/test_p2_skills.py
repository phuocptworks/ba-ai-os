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
        self.assertEqual(len(CORE_SKILLS), 9)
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
            for token in ['to-md', 'profile.toml', 'disabled', 'Markdown']:
                self.assertIn(token, text)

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

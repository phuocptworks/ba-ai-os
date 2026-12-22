# SPDX-License-Identifier: MIT
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tests.helpers import module

contract = module('ba_contract_test', 'packs/tools/csv-json-tracker/contract.py')
tracker = module('ba_tracker_test', 'packs/tools/csv-json-tracker/tracker.py')


class SemanticTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'issues.csv'
        self.source.write_text('id,title,owner\n1,Kiểm tra,\n2,Đánh giá,An\n', encoding='utf-8-sig')

    def assess(self, envelope, required=('id', 'owner')):
        return contract.evaluate_audit_readiness(envelope, required)

    def test_ok_blank_cell_is_a_missing_value(self):
        envelope = tracker.list_items(self.source, required_fields=['owner'])
        result = self.assess(envelope)
        self.assertTrue(result['audit_ready'])
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['field_assessments']['owner']['missing_value_count'], 1)

    def test_missing_column_unassessable(self):
        self.source.write_text('id,title\n1,Mẫu\n', encoding='utf-8')
        envelope = tracker.list_items(self.source, required_fields=['owner'])
        self.assertEqual(envelope['missing_fields'], ['owner'])
        result = self.assess(envelope)
        self.assertFalse(result['audit_ready'])
        self.assertEqual(result['field_assessments']['owner']['assessment'], 'Không đánh giá được (thiếu cột)')
        self.assertIsNone(result['field_assessments']['owner']['missing_value_count'])

    def test_partial_pagination(self):
        for kwargs in [{'limit': 1}, {'offset': 1}, {'limit': 0}, {'offset': 20}]:
            result = tracker.list_items(self.source, **kwargs)
            self.assertEqual(result['status'], 'partial')
            self.assertFalse(result['pagination_complete'])
            self.assertFalse(self.assess(result)['audit_ready'])
        self.assertTrue(tracker.list_items(self.source, limit=5)['pagination_complete'])

    def test_empty(self):
        self.source.write_text('id,owner\n', encoding='utf-8')
        result = tracker.list_items(self.source)
        self.assertEqual(result['status'], 'empty')
        self.assertEqual(result['fetched_count'], 0)
        self.assertFalse(self.assess(result)['audit_ready'])

    def test_forbidden(self):
        with patch.object(Path, 'open', side_effect=PermissionError):
            result = tracker.list_items(self.source)
        self.assertEqual(result['status'], 'forbidden')
        self.assertFalse(self.assess(result)['audit_ready'])

    def test_unsupported(self):
        path = self.root / 'data.txt'
        path.write_text('x')
        result = tracker.list_items(path)
        self.assertEqual(result['status'], 'unsupported')
        self.assertFalse(self.assess(result)['audit_ready'])

    def test_unknown(self):
        path = self.root / 'data.json'
        path.write_text('{invalid')
        result = tracker.list_items(path)
        self.assertEqual(result['status'], 'unknown')
        self.assertFalse(self.assess(result)['audit_ready'])

    def test_count_mismatch_forces_unknown(self):
        result = tracker.list_items(self.source)
        result['fetched_count'] = 50
        assessed = self.assess(result)
        self.assertEqual(assessed['status'], 'unknown')
        self.assertFalse(assessed['audit_ready'])

    def test_all_statuses(self):
        for status in sorted(contract.STATUSES):
            result = self.assess(contract.Envelope(status=status, pagination_complete=True,
                       fetched_count=1, total_known=1, available_fields=['id', 'owner'],
                       items=[{'id': 1, 'owner': 'An'}]))
            self.assertEqual(result['audit_ready'], status == 'ok')

    def test_json_bom_and_null(self):
        source = self.root / 'data.json'
        source.write_text(json.dumps([{'id': 1, 'owner': None}, {'id': 2, 'owner': '  '}]), encoding='utf-8-sig')
        result = self.assess(tracker.list_items(source))
        self.assertEqual(result['field_assessments']['owner']['missing_value_count'], 2)
        self.assertTrue(result['audit_ready'])

    def test_get_search_and_no_write(self):
        before = self.source.read_bytes()
        self.assertEqual(tracker.get_item(self.source, 1)['fetched_count'], 1)
        self.assertEqual(tracker.get_item(self.source, 9)['status'], 'empty')
        result = tracker.search_items(self.source, 'đÁNH')
        self.assertEqual(result['fetched_count'], 1)
        self.assertTrue(result['pagination_complete'])
        self.assertEqual(self.source.read_bytes(), before)

    def test_duplicate_json_and_csv_columns_rejected(self):
        source = self.root / 'data.json'
        source.write_text('[{"id":1,"id":2}]')
        self.assertEqual(tracker.list_items(source)['status'], 'unknown')
        self.source.write_text('id,id\n1,2\n')
        self.assertEqual(tracker.list_items(self.source)['status'], 'unknown')

    def test_invalid_types_and_negative_pagination(self):
        result = tracker.list_items(self.source)
        result['pagination_complete'] = 'true'
        self.assertEqual(self.assess(result)['status'], 'unknown')
        for kwargs in [{'offset': -1}, {'limit': -1}, {'limit': True}]:
            with self.assertRaises(ValueError):
                tracker.list_items(self.source, **kwargs)

    def test_complete_page_with_known_missing_rows_is_unknown(self):
        result = tracker.list_items(self.source)
        result['total_known'] = 12
        assessed = self.assess(result)
        self.assertEqual(assessed['status'], 'unknown')
        self.assertFalse(assessed['audit_ready'])
        self.assertIn('pagination_complete', assessed['coverage_note'])

    def cli(self, *args):
        import subprocess
        import sys
        result = subprocess.run([sys.executable, str(Path(tracker.__file__)), *map(str, args)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_cli_audit_require_as_of(self):
        self.source.write_text('id,owner,acceptance_criteria,updated_at,status\n1,,Đủ,2026-10-01,in_progress\n2,An,,2026-12-01,todo\n', encoding='utf-8-sig')
        result = self.cli('audit', self.source, '--require', 'owner,acceptance_criteria', '--as-of', '2026-12-14')
        self.assertTrue(result['audit_ready'])
        self.assertEqual(result['unassessable_fields'], [])
        self.assertEqual(result['missing_values_by_field'], {'owner': 1, 'acceptance_criteria': 1})
        self.assertEqual(result['stale_check']['stale_items'], [{'id': '1', 'age_days': 74, 'status': 'in_progress'}])
        self.assertEqual(result, self.cli('audit', self.source, '--require', 'owner,acceptance_criteria', '--as-of', '2026-12-14'))
        self.assertFalse(self.cli('audit', self.source, '--require', 'owner', '--limit', '1', '--as-of', '2026-12-14')['audit_ready'])

    def test_cli_audit_missing_updated_at_and_anchor(self):
        result = self.cli('audit', self.source, '--require', 'owner', '--as-of', '2026-12-14')
        self.assertEqual(result['stale_check']['assessment'], 'Không đánh giá được (thiếu cột updated_at)')
        self.source.write_text('id,updated_at\n1,2026-12-01\n')
        self.assertEqual(self.cli('audit', self.source, '--require', 'id')['stale_check']['assessment'], 'Không đánh giá được (thiếu --as-of)')

    def test_stale_boundary_invalid_future_and_no_clock(self):
        self.source.write_text('id,updated_at\n1,2026-11-14\n2,2026-11-13\n3,invalid\n4,2026-12-15\n')
        result = tracker.audit_items(self.source, ['id'], '2026-12-14')
        self.assertEqual([r['id'] for r in result['stale_check']['stale_items']], ['2'])
        self.assertEqual(result['stale_check']['unassessable_ids'], ['3', '4'])
        with self.assertRaises(ValueError):
            tracker.audit_items(self.source, ['id'], 'not-a-date')

    def test_audit_placeholders_and_duplicate_ids_are_reported_not_counted_blank(self):
        self.source.write_text('id,owner\n1,TBD\n2, n/a \n3,\n1,An\n4,Tba Nguyễn\n', encoding='utf-8')
        result = tracker.audit_items(self.source, ['owner'])
        self.assertEqual(result['missing_values_by_field'], {'owner': 1})
        self.assertEqual(result['placeholder_values'], [
            {'position': 1, 'id': '1', 'field': 'owner', 'value': 'TBD'},
            {'position': 2, 'id': '2', 'field': 'owner', 'value': 'n/a'}])
        self.assertEqual(result['duplicate_ids'], {'assessment': 'Đã đánh giá trên các item được trả về',
                                                   'items': [{'id': '1', 'count': 2}]})

    def test_duplicate_ids_unassessable_without_id_column(self):
        self.source.write_text('key,owner\n1,An\n1,An\n', encoding='utf-8')
        result = tracker.audit_items(self.source, ['owner'])
        self.assertEqual(result['duplicate_ids'], {'assessment': 'Không đánh giá được (thiếu cột id)', 'items': []})

    def test_cli_search_and_legacy_list(self):
        result = self.cli('search', self.source, '--query', 'đÁNH')
        self.assertEqual(result['items'][0]['id'], '2')
        self.assertEqual(result['total_known'], 1)
        self.assertTrue(result['pagination_complete'])
        self.assertEqual(self.cli(self.source), self.cli('list', self.source))
        self.assertEqual(self.cli('search', self.source, '--query', '', '--limit', '1')['status'], 'partial')

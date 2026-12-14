# SPDX-License-Identifier: MIT
import json
import unittest
from tests.helpers import ROOT, module

lock = module('ba_spec_lock', 'evals/spec_lock.py')


class SpecLockTests(unittest.TestCase):
    def cases(self):
        return json.loads((ROOT / 'evals/spec_lock_golden.json').read_text())

    def test_golden_pass_cases(self):
        for case in self.cases():
            if case['expected_valid']:
                self.assertTrue(lock.validate(case['source'], case['polished'])['valid'], case['id'])
        self.assertTrue(lock.golden_check())

    def test_four_mandatory_mutations(self):
        names = {'modal-softening', 'number-change', 'operator-change', 'cross-ac-swap'}
        found = set()
        for case in self.cases():
            if case['id'] in names:
                found.add(case['id'])
                result = lock.validate(case['source'], case['polished'])
                self.assertFalse(result['valid'], case['id'])
                self.assertGreater(result['drift_count'], 0)
        self.assertEqual(found, names)

    def test_all_negative_golden_cases(self):
        for case in self.cases():
            if not case['expected_valid']:
                self.assertFalse(lock.validate(case['source'], case['polished'])['valid'], case['id'])

    def test_all_strong_modalities_and_softening_words(self):
        for modal in ['MUST', 'SHALL', 'MUST NOT', 'SHALL NOT', 'phải', 'không được', 'bắt buộc', 'cấm']:
            source = f'AC-01: Hệ thống {modal} giữ lịch HC-001.'
            self.assertFalse(lock.validate(source, source.replace(modal, 'thực hiện'))['valid'])
        source = 'REQ-001: Hệ thống phải giữ lịch.'
        for word in ['nên', 'có thể', 'should', 'may', 'khoảng']:
            self.assertFalse(lock.validate(source, source + ' ' + word)['valid'], word)

    def test_comparators_units_ids_fields_enums(self):
        for token in ['<=', '>=', '<', '>', '=', '≤', '≥', '30 phút', '24 giờ', '100.000 VND', '5 lần', 'HC-001', '`status`', '`CANCELLED`']:
            source = 'AC-01: Hệ thống phải giữ ' + token
            self.assertFalse(lock.validate(source, 'AC-01: Hệ thống phải giữ')['valid'], token)

    def test_multiline_clauses_duplicates_and_missing_ids(self):
        source = '- AC-01: Hệ thống phải lưu\n  `status` trong <= 30 phút.\n- AC-02: Khách không được hủy trong 24 giờ.'
        self.assertTrue(lock.validate(source, source)['valid'])
        self.assertFalse(lock.validate(source, source.replace('30 phút', '15 phút'))['valid'])
        self.assertFalse(lock.validate(source, source + '\nAC-01: Trùng ID')['valid'])
        self.assertFalse(lock.validate('Không có ID', 'Không có ID')['valid'])
        self.assertFalse(lock.validate(source, source.replace('AC-02', 'AC-03'))['valid'])

    def test_newly_softened_but_existing_word_allowed(self):
        source = 'AC-01: Gợi ý nên hiển thị; hệ thống phải lưu `status`.'
        self.assertTrue(lock.validate(source, source)['valid'])
        self.assertFalse(lock.validate(source, source + ' nên')['valid'])

    def test_markdown_heading_clauses(self):
        source = '### REQ-001\nHệ thống phải lưu `status`.\n### AC-01\nĐơn phải xác nhận trong <= 30 phút.'
        self.assertTrue(lock.validate(source, source)['valid'])
        self.assertEqual(set(lock.parse_clauses(source)), {'REQ-001', 'AC-01'})
        self.assertFalse(lock.validate(source, source.replace('30 phút', '15 phút'))['valid'])

    def test_softening_outside_structured_clauses_is_not_drift(self):
        source = 'REQ-001: Hệ thống phải lưu `status`.\n\n## Ghi chú\nGhi chú dành cho tác giả.'
        polished = source.replace('Ghi chú dành cho tác giả.', 'Tác giả có thể bổ sung bối cảnh.')
        self.assertTrue(lock.validate(source, polished)['valid'])
        self.assertTrue(lock.validate(source, 'Người đọc nên xem ghi chú.\n' + polished)['valid'])

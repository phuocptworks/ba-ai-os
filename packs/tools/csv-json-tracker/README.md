# csv-json-tracker

License: MIT. Đọc CSV/JSON bằng UTF-8 hoặc UTF-8 BOM, không sửa nguồn.
`list_items(source, limit=None, offset=0, required_fields=())`,
`get_item(source, item_id)` và `search_items(source, query)` trả envelope Contract v1.

Envelope có status, pagination_complete, fetched_count, total_known,
available_fields, missing_fields, coverage_note và items. Status có sáu giá trị:
`ok`, `partial`, `empty`, `forbidden`, `unsupported`, `unknown`.

`evaluate_audit_readiness(envelope, required_fields)` chỉ cho audit_ready khi
status ok, coverage đầy đủ, số item khớp và đủ cột. Thiếu cột trả
“Không đánh giá được (thiếu cột)”; ô trống được đếm riêng từng item.
Audit_ready cho biết coverage đủ, không có nghĩa dữ liệu không có lỗi.
Limit/offset chỉ trả một phần sẽ có partial; tìm theo ID hoặc query đánh giá coverage
trên tập kết quả của truy vấn đó. JSON không có rows không thể suy ra tên cột.

### CLI P2: audit và search

```sh
python3 packs/tools/csv-json-tracker/tracker.py list sample-project/backlog.csv
python3 packs/tools/csv-json-tracker/tracker.py search sample-project/backlog.csv --query "hủy" --limit 10 --offset 0
python3 packs/tools/csv-json-tracker/tracker.py audit sample-project/backlog.csv --require owner,acceptance_criteria --as-of 2026-12-14 --stale-days 30
```

Cú pháp P1 `tracker.py SOURCE [--limit N] [--offset N]` vẫn được giữ. Search trả
cùng envelope, `total_known` là tổng số item khớp truy vấn trước khi phân trang.
Audit trả toàn bộ envelope, `audit_ready`, `unassessable_fields`,
`missing_values_by_field`, `field_assessments`, `placeholder_values`,
`duplicate_ids` và `stale_check`.
`placeholder_values` liệt kê ô có chữ giữ chỗ như `TBD`, `N/A`, `-`, `chưa có` ở
các trường bắt buộc, kèm `position` (thứ tự item, từ 1). Các ô này cần xác nhận và
không cộng vào `missing_values_by_field`. `duplicate_ids` liệt kê ID xuất hiện
nhiều lần sau khi bỏ khoảng trắng đầu cuối; thiếu cột `id` thì không đánh giá được.
`audit_ready` chỉ nói có đủ dữ liệu để đánh giá; các ô trống vẫn là findings.

Nếu `pagination_complete=true` mà `fetched_count < total_known`, contract chuyển
status sang unknown. Cột thiếu khác ô trống: cột thiếu không thể đánh giá, còn ô
trống được đếm. Stale nghĩa là tuổi cập nhật lớn hơn `stale_days`, tính bằng ngày
lịch so với `--as-of` cho các item được trả về. Không có `--as-of` thì không đánh
giá stale; không có cột updated_at thì báo “Không đánh giá được (thiếu cột updated_at)”.
Ngày lỗi hoặc sau as-of được liệt kê unassessable; không dùng giờ hiện tại.

```sh
python3 -m unittest tests.test_semantic_contract -v
```

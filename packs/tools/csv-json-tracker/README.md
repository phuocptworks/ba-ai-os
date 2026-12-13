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

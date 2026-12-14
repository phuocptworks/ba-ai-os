# CR-EXPRESS: Đề xuất slot ưu tiên

Dữ liệu giả lập. Trạng thái: đề xuất, chưa phê duyệt.

### Baseline

ADR-001 trong `.ba-os/decisions/ADR-001.md` đã chốt khách chọn slot còn chỗ.
`raw-request.md` mô tả điều phối gán kỹ thuật viên. `schema.sql` có `service_orders`
với `slot`, `status`, `customer_id`, `technician_id` và `fee_vnd`.
Chưa có bằng chứng về API production hoặc schema lưu sức chứa từng slot.

### Thay đổi được đề nghị

Cho khách thấy và chọn một nhóm slot ưu tiên riêng trong luồng đặt lịch hiện có.
Đề nghị rà tác động lên Process/Flow, Roles/Permissions, UI, API, Data/DB, Backlog,
Test/Regression và Rollout/Migration trước khi khuyến nghị Go/No-Go/Split.

### Chưa xác định

Cách cấp sức chứa, mức phí, SLA, quyền đặt slot ưu tiên, fallback khi hết chỗ và
cách chuyển dữ liệu cũ đều chưa được quyết định. Owner và deadline CR chưa có.
Không tự tạo các giá trị đó để hoàn thành Change Impact Matrix.

# HomeCare Booking — Cổng Đặt Lịch Bảo Trì Thiết Bị Gia Dụng

Toàn bộ nhân vật, dữ liệu và quyết định trong ví dụ đều giả lập. Dùng bản cài thử
với HOME riêng; không đưa dữ liệu thật vào prompt. Cài local vẫn dùng cloud AI
inference khi gọi Claude Code; các CLI Python bên dưới chạy offline.

### Walkthrough 10 phút

| Phút | Thử skill | Prompt gợi ý |
| --- | --- | --- |
| 0–2 | ba-requirement-spec | Đọc raw-request.md, viết đặc tả và user stories; liệt kê câu hỏi mở về SLA, phí hủy muộn và quyền kỹ thuật viên. |
| 2–4 | ba-work-item-intake | Đọc bug-report.md, tìm trùng trong backlog.csv, soạn một Work Item Preview; phân biệt triệu chứng và giả thuyết. |
| 4–6 | ba-backlog-audit | Audit backlog.csv theo owner,acceptance_criteria với as-of 2026-12-14; nêu lỗi theo ID. Thử lại backlog-missing-owner-col.csv. |
| 6–8 | ba-verify-and-demo | Từ các AC đã được duyệt, tạo Testcase & RTM và chạy factory với schema.sql, rows.json cho Desk Check. |
| 8–10 | ba-weekly-status | Đọc .ba-os, viết báo cáo tuần theo mốc giả lập 2026-12-14, dẫn ADR-001 và để unknown cho owner chưa có. |

Đứng tại thư mục gốc repository để chạy các lệnh sau. CLI chỉ đọc nguồn hoặc ghi
vào thư mục output chỉ định; việc tạo ticket trên hệ thống ngoài cần duyệt payload.

```sh
python3 packs/tools/csv-json-tracker/tracker.py audit sample-project/backlog.csv --require owner,acceptance_criteria --as-of 2026-12-14
python3 packs/tools/csv-json-tracker/tracker.py audit sample-project/backlog-missing-owner-col.csv --require owner,acceptance_criteria --as-of 2026-12-14
python3 packs/tools/csv-json-tracker/tracker.py search sample-project/backlog.csv --query "hủy"
python3 packs/tools/local-memory/local_memory.py sample-project read --path decisions/ADR-001.md
python3 packs/tools/test-data-factory/factory.py --ddl sample-project/schema.sql --rows sample-project/rows.json --output local/homecare-demo
```

Kết quả mong đợi: backlog đủ cột có audit_ready=true nhưng vẫn có ô trống và item
cũ; bản thiếu cột owner có audit_ready=false và “Không đánh giá được”. Dữ liệu demo
phải vượt FK/CHECK, có CSV UTF-8 BOM và JSON/SQL. Không suy ra Pass từ việc chỉ lập testcase.

### Spec-Lock và quyết định

Khi chỉ chỉnh câu chữ đặc tả, giữ nguyên nghĩa vụ, số, toán tử và token theo từng ID.
ADR-001 chỉ chốt việc khách chọn khung giờ; SLA và phí hủy muộn vẫn chưa được quyết định.
Nguồn mẫu được giữ nguyên khi chạy `setup.py init`; output phát sinh nên đặt dưới `local/`.

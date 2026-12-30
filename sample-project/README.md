# HomeCare Booking: bài tập BA với dữ liệu giả lập

Tất cả dữ liệu, người tham gia và quyết định dưới đây là giả lập. CLI Python chạy
cục bộ; khi gọi Claude Code, prompt vẫn dùng cloud inference. Đặt output trong
`local/`, không thêm Office/PDF/ZIP binary vào Git.

### Thử cả 10 skill

| Skill | Nguồn và prompt gợi ý |
| --- | --- |
| `ba-requirement-spec` | Đọc raw-request.md và ADR-001, viết đặc tả với AC và edge-case matrix 12 chiều; xuất Word. |
| `ba-work-item-intake` | Dùng bug-report.md, tìm trùng backlog.csv rồi soạn đúng một Work Item Preview. |
| `ba-backlog-audit` | Audit backlog.csv theo owner,acceptance_criteria, as-of 2026-12-14; thử lại backlog-missing-owner-col.csv. Xuất audit Excel. |
| `ba-verify-and-demo` | Từ AC được duyệt, lập Test Cases/RTM và chạy factory với schema.sql, rows.json; xuất ba sheet Excel. |
| `ba-weekly-status` | Dùng .ba-os và backlog, tổng hợp tuần với cutoff giả lập 2026-12-14; xuất brief Word hoặc Weekly Deck PPTX. |
| `ba-discovery-and-options` | Dùng discovery-brief.md so sánh A/B/C cho nhắc lịch, khuyến nghị hướng đi và ADR Proposed. |
| `ba-meeting-to-action` | Dùng meeting-notes.md viết MOM/actions, giữ owner/deadline thiếu là TBD; lưu facts đã đồng thuận và xuất MOM Word. |
| `ba-change-impact` | So cr-express-slot.md với ADR-001/raw-request/schema, tạo ma trận 8 chiều và khuyến nghị Go/No-Go/Split. |
| `ba-api-ui-blueprint` | Validate api-booking.openapi.json, xuất field map Excel, dựng wireframe-booking.json và preview Mermaid. |
| `ba-memory` | Hỏi lại lựa chọn đặt lịch trong .ba-os/ bằng context tiếng Việt và tiếng Anh; thêm fact chỉ sau khi xem và duyệt. |

ADR-001 đã chốt chọn slot còn chỗ; chưa chốt SLA, phí hủy hay quyền kỹ thuật viên.
Contract API và wireframe mới chỉ là minh họa đề xuất, không bổ sung quyết định
nghiệp vụ. Discovery nhắc lịch chưa có baseline; CR express đánh giá baseline đặt lịch.

### Tracker, memory và dữ liệu demo

Chạy tại gốc repository. Lệnh audit trả JSON trên stdout, có thể lưu nguyên
receipt dưới local/ để đưa vào audit-to-xlsx.

```sh
python3 -B packs/tools/csv-json-tracker/tracker.py audit sample-project/backlog.csv --require owner,acceptance_criteria --as-of 2026-12-14
python3 -B packs/tools/csv-json-tracker/tracker.py audit sample-project/backlog-missing-owner-col.csv --require owner,acceptance_criteria --as-of 2026-12-14
python3 -B packs/tools/csv-json-tracker/tracker.py search sample-project/backlog.csv --query "hủy"
python3 -B packs/tools/local-memory/local_memory.py sample-project read --path decisions/ADR-001.md
python3 -B packs/tools/local-memory/local_memory.py sample-project context "cách đặt lịch đã chọn" "booking slots decision"
python3 -B packs/tools/test-data-factory/factory.py --ddl sample-project/schema.sql --rows sample-project/rows.json --output local/homecare-demo
```

Backlog đủ cột có audit_ready=true nhưng vẫn có ô trống và item cũ. Bản thiếu cột
owner có audit_ready=false và “Không đánh giá được”. Dữ liệu demo phải qua FK/CHECK;
việc tạo testcase chưa chứng minh testcase đã Pass.

### Office: chuyển trước khi đọc và xuất kết quả

```sh
python3 -B packs/tools/office-docs/office_docs.py to-md sample-project/backlog.csv --stdlib-only
python3 -B packs/tools/office-docs/office_docs.py write-docx --from-markdown sample-project/meeting-notes.md --output local/mom-source.docx
python3 -B packs/tools/office-docs/office_docs.py to-md local/mom-source.docx
python3 -B packs/tools/office-docs/office_docs.py audit-to-xlsx --input local/audit.json --output local/audit.xlsx
python3 -B packs/tools/office-docs/office_docs.py to-md local/audit.xlsx --max-rows 200
python3 -B packs/tools/office-docs/office_docs.py read-table local/audit.xlsx --sheet Findings --to-csv local/findings.csv
```

Đọc cached `.md` theo receipt. `mom-source.docx` chỉ chuyển nguyên nguồn ghi chép,
chưa phải MOM đã tổng hợp. `local/audit.json` là envelope audit đã lưu từ tracker;
không dùng preview Markdown giới hạn hàng làm nguồn audit đầy đủ.

Để thử PPTX, lưu JSON sau thành `local/weekly-deck.json`, rồi chạy lệnh bên dưới.
Đây là deck minh họa, không khẳng định công việc đã hoàn tất.

```json
{"slides":[{"layout":"title","title":"HomeCare: ví dụ báo cáo tuần","subtitle":"Dữ liệu giả lập"},{"layout":"bullets","title":"Câu hỏi mở","bullets":["SLA xác nhận chưa chốt","Phí hủy muộn chưa chốt","Quyền kỹ thuật viên chưa chốt"]}]}
```

```sh
python3 -B packs/tools/office-docs/office_docs.py write-pptx --input local/weekly-deck.json --output local/weekly.pptx
python3 -B packs/tools/office-docs/office_docs.py verify local/weekly.pptx
python3 -B packs/tools/office-docs/office_docs.py to-md local/weekly.pptx
```

Testcase workbook dùng `write-xlsx --input local/verification.json --output local/verification.xlsx`
với ba sheets RTM, Test Cases và Sample Data, mỗi sheet có headers/rows. Xem
[schema và giới hạn Office](../packs/tools/office-docs/README.md); công thức cần
recalculate trong spreadsheet engine trước khi dùng kết quả tổng hợp.

### Spec validators: Dev handoff

`spec-index.json` là ví dụ tổng hợp khai báo tài liệu gốc, hash, một AC approved
đã liên kết testcase và một AC open. Đây là liên kết minh họa, chưa phải kết quả
test đã chạy. Mở rộng chỉ mục theo từng tài liệu đang dùng; xem
[schema check-trace](../packs/tools/spec-validators/README.md).

```sh
python3 -B setup.py check-trace --index sample-project/spec-index.json
python3 -B packs/tools/spec-validators/spec_validators.py validate-openapi sample-project/api-booking.openapi.json
python3 -B packs/tools/spec-validators/spec_validators.py extract-field-map sample-project/api-booking.openapi.json --output local/field-map.json
python3 -B packs/tools/office-docs/office_docs.py write-xlsx --input local/field-map.json --output local/field-map.xlsx
python3 -B packs/tools/spec-validators/spec_validators.py build-wireframe --input sample-project/wireframe-booking.json --output local/booking.html
python3 -B packs/tools/spec-validators/spec_validators.py validate-mermaid sample-project/booking-flow.md
python3 -B packs/tools/spec-validators/spec_validators.py check-diagram --input sample-project/booking-flow.md --requirements sample-project/booking-flow-requirements.json --source sample-project/booking-flow-source.md
python3 -B packs/tools/spec-validators/spec_validators.py diagram-html --input sample-project/booking-flow.md --output local/diagram.html
```

Ví dụ `booking-flow.md` và `booking-flow-requirements.json` là dữ liệu giả lập có
kèm một câu hỏi mở (`BR-09`, phí hủy muộn). YAML phải chuyển sang JSON
trước validate-openapi. UI Field/DB Column chưa có chứng cứ giữ TBD; prototype
chỉ kiểm cục bộ, không gọi API thật. Lint không thay kiểm thử tương tác trình duyệt.

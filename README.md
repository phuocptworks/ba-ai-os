[English](README.en.md) | **Tiếng Việt**

# ba-ai-os (MIT)

`ba-ai-os` cung cấp 9 skill BA cho Claude Code, quy tắc BA Safety Floor và 5 pack
công cụ cục bộ. IT BA, PO và PM có thể soạn đặc tả, rà backlog, chuẩn bị kiểm thử
và bàn giao Dev từ cùng một bộ nguồn mở.

Runtime mặc định chỉ dùng Python 3.11+ standard library trên Windows 10/11 và
Linux. Không cần pip, Node, Rust, Chromium hoặc quyền Admin để chạy các CLI cốt lõi.

### Chọn skill theo đầu ra

| Skill | Đầu ra thuộc phạm vi |
| --- | --- |
| `ba-requirement-spec` | SRS/BRD, User Stories, AC, ma trận edge case 12 chiều; xuất đặc tả Word. |
| `ba-work-item-intake` | Một ticket bug/feature, evidence, tìm trùng và payload chờ duyệt. |
| `ba-backlog-audit` | Lỗi theo ID, thiếu owner/AC, stale và coverage; xuất audit Excel. |
| `ba-verify-and-demo` | Test Cases, RTM, dữ liệu demo có kiểm FK; xuất Excel nhiều sheet. |
| `ba-weekly-status` | Tổng hợp tiến độ tuần/sprint, STATUS, Word brief hoặc Weekly Deck PPTX. |
| `ba-discovery-and-options` | Bài toán chưa chốt giải pháp, so sánh A/B/C, khuyến nghị và ADR Proposed. |
| `ba-meeting-to-action` | MOM, quyết định đã thống nhất, action items và câu hỏi mở; xuất MOM Word. |
| `ba-change-impact` | CR so với baseline, tác động 8 chiều và khuyến nghị Go/No-Go/Split. |
| `ba-api-ui-blueprint` | OpenAPI JSON, mapping UI/API/DB, wireframe HTML và preview sơ đồ offline. |

Định dạng xuất không đổi skill sở hữu nội dung: “xuất RTM Excel” vẫn là
`ba-verify-and-demo`; “xuất audit Excel” vẫn là `ba-backlog-audit`. Các skill giữ
thông tin thiếu ở trạng thái TBD và yêu cầu duyệt phạm vi trước khi ghi hệ thống ngoài.

### Công cụ cục bộ

| Pack | Việc thực hiện |
| --- | --- |
| `local-memory` | Lưu STATUS, facts và ADR trong `./.ba-os/`, chặn path traversal. |
| `csv-json-tracker` | Đọc/tìm/audit CSV và JSON, báo coverage và trường không đánh giá được. |
| `test-data-factory` | Sinh SQL, CSV UTF-8 BOM và JSON; kiểm CHECK/FK bằng SQLite. |
| `office-docs` | Đọc, ghi, verify DOCX/XLSX/PPTX và chuyển tài liệu sang Markdown có cache. |
| `spec-validators` | Kiểm OpenAPI JSON, trích field map, lint Mermaid và dựng prototype offline. |

### Cài và kiểm tra

Chạy tại gốc repository. Trên Linux dùng `python3`; Windows có thể dùng `py -3`.

```sh
python3 -B check_env.py
python3 -B setup.py init --defaults
python3 -B setup.py sync --dry-run
python3 -B setup.py sync
python3 -B setup.py doctor
```

`init` tạo `local/profile.toml`, giữ nguyên dữ liệu mẫu đã có. Với profile cũ,
`python3 -B setup.py init --upgrade-profile` bổ sung các pack mặc định còn thiếu.
`sync` chép tools vào `~/.claude/ba-ai-os/` và 9 skill vào `~/.claude/skills/`;
file sửa tay và skill riêng được bảo vệ. `sync --rollback` khôi phục snapshot trước đó.

Doctor kiểm file được quản lý, pack đã bật và khả năng cung cấp công cụ cho skill.
Nếu chủ động tắt `office-docs` hoặc `spec-validators`, skill dùng Markdown và ghi rõ
phần export/validation chưa thực hiện. Xem [cơ chế sync](core/README.md).

### Chuyển trước khi đọc

```sh
python3 -B packs/tools/office-docs/office_docs.py to-md input.docx
python3 -B packs/tools/office-docs/office_docs.py to-md backlog.xlsx --stdlib-only --max-rows 200
```

Lệnh trả JSON chứa đường dẫn `.ba-os/converted/<stem>-<sha8>.md`. Đọc file đó để
giảm token; cùng SHA-256 và tùy chọn sẽ dùng cache. Stdlib hỗ trợ DOCX, XLSX, PPTX,
HTML, CSV, TSV và JSON; bảng lớn có preview giới hạn, audit cần dữ liệu đầy đủ.

[Microsoft MarkItDown](https://github.com/microsoft/markitdown) là converter MIT
tùy chọn, được tự phát hiện khi cài riêng. Cài không cần Admin bằng lệnh sau:

```sh
pip install --user "markitdown[pdf,docx,xlsx,pptx]"
```

Nếu MarkItDown thiếu hoặc lỗi, định dạng native dùng fallback stdlib. PDF có thể
thử `pdftotext` nếu sẵn có; các định dạng mở rộng cần converter tương ứng. Hook
Read là opt-in, cách bật và ngoại lệ raw source có trong [hướng dẫn office-docs](packs/tools/office-docs/README.md).

### Thử và bảo trì

[HomeCare Booking](sample-project/README.md) có ví dụ cho cả 9 skill, không cần
tracker token. [10 cạm bẫy BA](docs/ba-ai-pitfalls.md) minh họa lỗi và lớp kiểm tra.

CLI Python xử lý cục bộ. Khi gọi Claude Code, prompt vẫn đi qua cloud inference;
chỉ cung cấp dữ liệu được phép chia sẻ. Repository không sửa CLAUDE.md cá nhân;
có thể import `@~/.claude/ba-ai-os/safety-floor.md` trong CLAUDE.md của dự án.

Mã và skill gốc dùng [MIT](LICENSE), không kèm third-party skills. Xem
[tài liệu bảo trì](docs/maintenance/README.md), [eval](evals/README.md) và
[thông báo thành phần tùy chọn](THIRD_PARTY_NOTICES.md).

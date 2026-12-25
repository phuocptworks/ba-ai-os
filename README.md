[English](README.en.md) | **Tiếng Việt**

# ba-ai-os (MIT)

`ba-ai-os` là bộ trợ lý AI nguồn mở đầy đủ vòng đời cho **IT BA, PO và PM** trên **Claude Code và Antigravity** (Windows 10/11 và Linux). Bộ này gom trọn 9 kỹ năng nghiệp vụ BA, lớp kiểm soát an toàn nền, công cụ đọc/xuất Office, kiểm định đặc tả Dev và luồng chuyển tài liệu sang Markdown để tiết kiệm token.

Toàn bộ công cụ cốt lõi chạy bằng **Python 3.11+ standard library**, không cần quyền Admin, pip bắt buộc, Node.js, Rust hay Docker, và giữ nguyên skill cùng cấu hình cá nhân trên máy.

---

### Tính năng chính

#### 1. Phủ trọn vòng đời công việc BA (9 Skill 100% MIT)

| Nhóm công việc | Skill | Đầu ra nhận được |
|---|---|---|
| **Khám phá & Chốt hướng** | `ba-discovery-and-options` | Phân tích bài toán, so sánh phương án A/B/C kèm trade-offs, khuyến nghị và đề xuất ADR |
| **Họp & Chốt hành động** | `ba-meeting-to-action` | Biên bản họp (MOM), quyết định đã thống nhất, action items rõ owner/deadline, câu hỏi mở; xuất `.docx` |
| **Đặc tả yêu cầu** | `ba-requirement-spec` | SRS/BRD gồm phạm vi In/Out, Actors, Business Rules, User Stories + AC đo được, ma trận edge case 12 chiều; xuất `.docx` |
| **Đánh giá tác động CR** | `ba-change-impact` | Quét ảnh hưởng của Change Request theo 8 chiều (Flow, Role, UI, API, DB, Backlog, Test, Rollout) và khuyến nghị Go/No-Go/Split; xuất `.docx`/`.xlsx` |
| **Bàn giao kỹ thuật Dev/UI** | `ba-api-ui-blueprint` | Hợp đồng OpenAPI JSON, bảng Field Mapping UI/API/DB (`.xlsx`), Wireframe HTML bấm thử offline và bản xem trước sơ đồ Mermaid |
| **Lập ticket chuẩn** | `ba-work-item-intake` | Nháp bug/feature ticket tách hiện tượng thực tế khỏi suy đoán nguyên nhân, kiểm tra trùng backlog, payload chờ duyệt |
| **Kiểm toán backlog** | `ba-backlog-audit` | Soát ticket thiếu owner, thiếu AC hoặc treo lâu theo từng ID, ghi rõ trường không đánh giá được; xuất báo cáo `.xlsx` nhiều sheet |
| **Kiểm thử & Demo** | `ba-verify-and-demo` | Bảng Testcase/RTM xuất `.xlsx` nhiều sheet kèm dữ liệu mẫu tiếng Việt chuẩn khóa ngoại (`.sql`, `.csv` UTF-8 BOM, `.json`) |
| **Báo cáo & Sổ dự án** | `ba-weekly-status` | Báo cáo tiến độ tuần (Markdown, `.docx` hoặc Slide `.pptx` 16:9) và cập nhật trạng thái dự án (mặc định `./.ba-os/`) |

#### 2. Đọc, xuất tài liệu Office & Tiết kiệm token

- **Xuất thẳng tài liệu bàn giao (`.docx`, `.xlsx`, `.pptx`):** Tạo tài liệu Word có bảng và đánh số trang, bảng tính Excel nhiều sheet có freeze pane/filter/công thức/màu trạng thái và slide PowerPoint 16:9 tự phân trang; đi kèm kiểm tra cấu trúc sau khi xuất.
- **Convert-Before-Read (`office-docs`):** Chuyển `.docx`, `.xlsx`, `.pptx`, `.html`, `.csv`, `.json` sang Markdown gọn lưu cache tại `./.ba-os/converted/` trước khi AI đọc để tiết kiệm token. Tự động nhận diện [Microsoft MarkItDown](https://github.com/microsoft/markitdown) (MIT, tùy chọn cài bằng `pip install --user "markitdown[pdf,docx,xlsx,pptx]"`) để hỗ trợ thêm `.pdf`, `.doc`, `.xls`, kèm hook tùy chọn chặn đọc thô file nhị phân.
- **Công cụ Office nâng cao, cài thêm khi cần:** [Agent Office Toolkit](https://github.com/phuocptworks/agent-office-toolkit) (MIT) sửa trực tiếp file Office có sẵn, đọc comment và tracked changes, so sánh hai bản và xuất PDF/PNG. Công cụ này cần Rust và Node.js nên không nằm trong bộ. Không cài thì mọi skill vẫn xuất Office bằng Python. Xem [cách bật](packs/tools/office-docs/README.md#agent-office-toolkit-tùy-chọn).

#### 3. Bộ công cụ cục bộ

- **Sổ dự án (`local-memory`):** Lưu `STATUS.md`, `facts.md` và `decisions/ADR-NNN.md` ngay trong `./.ba-os/` của dự án.
- **Sinh dữ liệu kiểm thử (`test-data-factory`):** Tạo dữ liệu tiếng Việt thực tế, kiểm tra khóa ngoại bằng SQLite `PRAGMA foreign_keys = ON` và xuất `.sql`, `.csv` (UTF-8 BOM), `.json`.
- **Đọc & kiểm toán backlog (`csv-json-tracker`):** Đọc, tìm và kiểm toán backlog `.csv`/`.json` (và `.xlsx` qua `office-docs`) với báo cáo độ phủ rõ ràng.
- **Kiểm định kỹ thuật (`spec-validators`):** Kiểm tra OpenAPI 3.0/3.1 JSON, xuất bảng Field Mapping, lint Mermaid kèm preview sơ đồ offline và tạo Wireframe HTML tương tác chạy offline trên trình duyệt.

#### 4. Lớp kiểm soát an toàn (`BA Safety Floor`)

- **Không bịa thông tin:** Giữ SLA, owner, deadline, độ ưu tiên hoặc nguyên nhân gốc chưa xác nhận ở trạng thái `Open Questions` / `TBD`.
- **Đọc trước, duyệt rồi mới ghi:** Luôn trình bản xem trước và chờ duyệt trước khi ghi ra hệ thống bên ngoài.
- **Khóa yêu cầu (`Spec-Lock`):** Giữ nguyên `MUST`, `SHALL`, `phải`, `không được`, con số, toán tử, ID, enum và tên field lúc chỉnh câu chữ.
- **Không báo backlog sạch sai:** Tự báo cắt trang và đánh dấu `Không đánh giá được` trên cột thiếu.
- **Tách riêng Sự thật, Giả định, Đề xuất** và luôn kiểm tra lại đầu ra thực tế.

#### 5. Dự án mẫu thử ngay (không cần token)

- **HomeCare Booking ([sample-project/README.md](sample-project/README.md)):** Bộ dữ liệu mẫu cho cả 9 skill, chạy thử trọn luồng trong 10 phút.
- **10 cạm bẫy AI của IT BA ([docs/ba-ai-pitfalls.md](docs/ba-ai-pitfalls.md)):** 10 tình huống AI dễ làm hỏng việc BA và lớp chặn tương ứng.

---

### Cài đặt nhanh

Chạy tại gốc repository *(trên Linux dùng `python3`, trên Windows dùng `py -3`)*:

```sh
python3 -B check_env.py
python3 -B setup.py init --defaults
python3 -B setup.py sync --dry-run
python3 -B setup.py sync
python3 -B setup.py doctor
```

Với bản cài cũ, chạy `python3 -B setup.py init --upgrade-profile` rồi `sync`; muốn quay lại snapshot trước thì dùng `sync --rollback`. Chi tiết xem tại [core/README.md](core/README.md) và [packs/tools/office-docs/README.md](packs/tools/office-docs/README.md).

### Runtime và cấu hình cá nhân

Phiên bản `1.2.0` dùng `claude-code` mặc định. Chọn `antigravity` hoặc `both` khi tạo
profile; `--runtime` trên `sync`, `doctor`, `rollback` ghi đè lựa chọn cho lần chạy đó.
Có thể dùng `runtimes = ["claude-code", "antigravity"]` trong `local/profile.toml`.

```sh
python3 -B setup.py init --runtime both
python3 -B setup.py sync --runtime both --dry-run
python3 -B setup.py sync --runtime both
python3 -B setup.py doctor --runtime both
python3 -B setup.py rollback --runtime antigravity
```

| Phạm vi | Claude Code | Antigravity |
|---|---|---|
| Công cụ và Safety Floor | `~/.claude/ba-ai-os/` | `~/.gemini/ba-ai-os/` |
| Skills | `~/.claude/skills/` | `~/.gemini/config/skills/` |
| Settings | `~/.claude/settings.json` | `~/.gemini/ba-ai-os/settings.json` |
| State | `~/.ai-os/managed-state.json` | `~/.ai-os/managed-state-antigravity.json` |
| Backup | `~/.ai-os/backups/` | `~/.ai-os/backups-antigravity/` |

Hai runtime sync và rollback độc lập. Engine giữ nguyên `CLAUDE.md`, `GEMINI.md`,
`config/AGENTS.md` và mọi skill cá nhân chưa được quản lý. Với Antigravity, thêm
`@~/.gemini/ba-ai-os/safety-floor.md` vào hướng dẫn cá nhân nếu cần; adapter không
khai báo hook support nên pack cần write guard được hạ xuống chỉ đọc.

Thư mục `local/` được gitignore. Đặt pack riêng trong `local/packs/<name>/` với
`pack.json` và adapter cho từng runtime đã chọn, hoặc skill riêng trong
`local/skills/<name>/SKILL.md`, rồi khai báo trong profile:

```toml
runtime = "both"
sync_mode = "copy"
enabled_packs = ["local-memory", "test-data-factory", "csv-json-tracker", "office-docs", "spec-validators"]
local_packs = ["personal-tools"]
local_skills = ["personal-notes"]
```

Pack riêng được cài vào `<base_dir>/local-packs/<name>/`, tách khỏi pack mặc định.
Chỉ overlay cá nhân được dùng license khác MIT và provenance `original`, `local`,
`internal`, `third-party`; schema và write guard vẫn được kiểm tra. Tên không được
chứa `/`, `\`, `..`, skill không được trùng `CORE_SKILLS`, và symlink bị từ chối.
Skill riêng có cùng kiểm tra SHA-256, collision và rollback như core skill, kể cả
khi dùng `--force`. `init --upgrade-profile` giữ runtime, overlay và comment.

---

### Lưu ý & Bảo trì

- **Phân loại dữ liệu:** Công cụ xử lý cục bộ trên máy, còn runtime AI có thể gửi prompt lên dịch vụ cloud đã cấu hình. Chỉ đưa dữ liệu được phép chia sẻ vào khung chat.
- **Bản quyền & bảo trì:** Mã và 9 skill phát hành theo [MIT License](LICENSE) (không kèm third-party skills). Xem thêm [tài liệu bảo trì](docs/maintenance/README.md), [bộ eval](evals/README.md) và [thông báo thành phần tùy chọn](THIRD_PARTY_NOTICES.md).

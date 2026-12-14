[English](README.en.md) | **Tiếng Việt**

# ba-ai-os — Bộ khung vận hành AI nguồn mở cho IT BA, PO & PM

**`ba-ai-os`** là bộ khung nguồn mở (MIT) gồm **5 kỹ năng BA cốt lõi**, **lớp bảo vệ an toàn (`BA Safety Floor`)** và **3 công cụ kiểm chứng cục bộ** chạy trên **Claude Code** (Windows 10/11 & Linux), được xây riêng cho **IT Business Analyst (BA), Product Owner (PO) và Project Manager (PM)**.

Hệ thống giải quyết 4 nỗi đau phổ biến nhất khi BA dùng AI: AI tự bịa quy tắc/SLA khi yêu cầu mơ hồ, kết luận "backlog sạch" trên dữ liệu thiếu cột hoặc bị cắt trang, làm mềm điều kiện nghiệm thu khi biên tập văn bản, và sinh dữ liệu demo giả tạo/gãy khóa ngoại. Toàn bộ lõi v1.0 chỉ dùng **Python 3.11+ standard library** (**0 third-party skills, 0 Node.js, 0 Rust, 0 Docker, 0 quyền Admin**).

---

### 1. Bên trong `ba-ai-os` có gì?

#### A. Lớp bảo vệ nền (`BA Safety Floor`)
- **Không bịa sự kiện:** Không tự điền owner, deadline, SLA, mức độ nghiêm trọng hay nguyên nhân gốc; phần chưa rõ phải đánh dấu `Open Questions`.
- **Tách Đọc/Lập kế hoạch khỏi Ghi:** Luôn yêu cầu người duyệt trước khi thay đổi trạng thái hệ thống bên ngoài.
- **Kiểm chứng kết quả thật** trên file/hệ thống và tách rõ **Sự thật / Giả định / Đề xuất**.
- **Khóa yêu cầu (`Spec-Lock`):** Khi biên tập văn phong, tuyệt đối không làm mềm `MUST`/`SHALL`/`phải`/`không được` hay sửa đổi số liệu, toán tử, ID, enum, tên field.

#### B. 5 Kỹ năng BA cốt lõi (`core/skills/`, 100% tự viết MIT)

| Kỹ năng (Skill) | Dùng để làm gì? | Đầu ra chính |
|---|---|---|
| **`ba-requirement-spec`** | Biến yêu cầu thô/mơ hồ thành đặc tả có cấu trúc | Phạm vi In/Out, Actors, Business Rules, User Stories + AC đo được, Mermaid text, Open Questions; hỗ trợ polish giữ Spec-Lock |
| **`ba-work-item-intake`** | Biến báo lỗi/ghi chú hỗ trợ thành 1 ticket chuẩn | Bản nháp Work Item (`observations-first`), check trùng backlog, payload chờ duyệt |
| **`ba-backlog-audit`** | Rà soát backlog tìm thiếu owner, thiếu AC, quá hạn | Báo cáo sai phạm theo từng ID + độ phủ dữ liệu (chỉ báo cáo, thiếu cột trả **Không đánh giá được**) |
| **`ba-verify-and-demo`** | Lập Testcase/RTM và tạo bộ dữ liệu mẫu sạch | Bảng Testcase/RTM + `.sql`, `.csv` *(UTF-8 BOM cho Excel Windows)*, `.json` đã kiểm khóa ngoại |
| **`ba-weekly-status`** | Viết báo cáo tiến độ tuần & duy trì trí nhớ dự án | Báo cáo điều hành gọn rõ + cập nhật `STATUS.md`, `facts.md`, `decisions/ADR-NNN.md` |

#### C. 3 Công cụ mặc định (`packs/tools/`, thuần Python stdlib)

| Tool Pack | Khả năng | Đầu ra |
|---|---|---|
| **`local-memory`** | Lưu trí nhớ dự án sống bên trong `./.ba-os/` (chống ghi vượt thư mục dự án) | `STATUS.md`, `facts.md`, `decisions/ADR-NNN.md` |
| **`test-data-factory`** | Sinh dữ liệu mẫu `vi_VN` thực tế (không cần mạng/`pip`), xác minh khóa ngoại bằng SQLite `PRAGMA foreign_keys = ON` | `.sql`, `.csv` (UTF-8 BOM), `.json` |
| **`csv-json-tracker`** | Đọc, tìm kiếm và kiểm toán file backlog `.csv`/`.json` theo Semantic Contract v1 (`--require`, `--as-of YYYY-MM-DD`) | Envelope chuẩn `status` / `audit_ready` / `unassessable_fields` |

#### D. Thực hành ngay không cần API token
- **Walkthrough 10 phút ([sample-project/README.md](sample-project/README.md)):** Dự án giả lập *HomeCare Booking* có sẵn yêu cầu thô, bug report, backlog có bẫy thiếu cột/owner và `schema.sql`.
- **10 cạm bẫy AI của IT BA ([docs/ba-ai-pitfalls.md](docs/ba-ai-pitfalls.md)):** 10 tình huống lỗi thực chiến giả lập cùng miền và lớp chặn tương ứng.

---

### 2. Cài đặt nhanh (Quickstart)

Chạy tại gốc repository (trên Linux dùng `python3`; trên Windows dùng `py -3` nếu `python3` mở Microsoft Store):

```sh
python check_env.py
python setup.py init --defaults
python setup.py sync --dry-run
python setup.py sync
python setup.py doctor
```

- `init` tạo `local/profile.toml` mà vẫn giữ nguyên `sample-project/`. Dùng `--repo DIR` hoặc `--home DIR` (`BA_AI_OS_HOME`) khi muốn chạy trên HOME cô lập.
- `sync` cài tools vào `.claude/ba-ai-os/` và 5 skill vào `.claude/skills/`, chỉ gộp key `ba_ai_os_managed` trong `.claude/settings.json` và giữ nguyên mọi skill/cấu hình riêng của người dùng. File bị user sửa được bảo vệ (bỏ qua nguyên tử theo từng skill trừ khi có `--force`; collision với skill chưa quản lý luôn bị từ chối). `sync --rollback` hoàn nguyên về snapshot trước đó.
- `doctor` kiểm tra Canary theo manifest và bỏ qua mọi skill riêng của người dùng. Chi tiết tại [core/README.md](core/README.md).

---

### 3. Môi trường, quyền riêng tư & kiểm thử

- **Cài đặt local không cần tracker, Node, pip hay quyền Admin.** Python >= 3.11 và Claude Code cần được cấp sẵn qua kênh IT; `check_env.py` chỉ đọc và in sẵn mẫu yêu cầu IT nếu thiếu.
- **Claude Code gửi prompt lên dịch vụ cloud Anthropic.** Cài local không thay đổi luồng suy luận này — chỉ đưa dữ liệu được phép chia sẻ vào prompt.
- **Không tự sửa `~/.claude/CLAUDE.md` cá nhân:** Để bật `Safety Floor` trong dự án, tham chiếu `@~/.claude/ba-ai-os/safety-floor.md` từ `CLAUDE.md` của dự án (xem `sample-project/CLAUDE.md`). Adapter mặc định đặt `supports_hooks: false` (fail-closed sang chỉ đọc).

```sh
# Chạy toàn bộ bộ test offline, eval và cổng clean-room
python -m unittest discover -s tests -v
python evals/routing_eval.py --offline-check
python evals/spec_lock.py --self-check
python scripts/clean_room_scan.py --commits
python scripts/allowlist_tool.py --verify
python scripts/install_git_hooks.py
```

Chi tiết bộ đánh giá `dev`/`held_out` và Spec-Lock tại [evals/README.md](evals/README.md). Mã gốc phát hành theo giấy phép [MIT](LICENSE); chính sách nguồn ngoài tại [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

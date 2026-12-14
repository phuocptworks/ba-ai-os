[English](README.en.md) | **Tiếng Việt**

# ba-ai-os (v1.0, MIT)

`ba-ai-os` là bộ khung nguồn mở cho **Claude Code** (Windows 10/11 và Linux), gồm **5 skill BA cốt lõi**, bộ quy tắc **BA Safety Floor** và **3 công cụ kiểm tra cục bộ** viết riêng cho IT BA, PO và PM.

Khi dùng AI làm tài liệu hay rà soát backlog, có 4 lỗi hay xảy ra nhất: AI tự bịa SLA khi đề bài còn hở, báo backlog "sạch" trên file thiếu cột hoặc bị cắt trang, tự đổi "phải" thành "nên" lúc chỉnh văn, và sinh dữ liệu mẫu lặp đi lặp lại bị gãy khóa ngoại. Toàn bộ lõi v1.0 chỉ dùng **Python 3.11+ standard library** (không kèm third-party skills, không cần Node.js, Rust, Docker hay quyền Admin).

---

### 1. Trong bộ này có gì?

#### A. Quy tắc nền (`BA Safety Floor`)
- **Không bịa thông tin:** Thiếu owner, deadline, SLA, độ ưu tiên hay nguyên nhân gốc thì ghi rõ `Open Questions`, không tự điền.
- **Tách Đọc/Lập kế hoạch khỏi Ghi:** Luôn chờ người duyệt trước khi thay đổi trạng thái hệ thống bên ngoài.
- **Kiểm tra lại đầu ra thực tế** trên file/hệ thống và tách riêng **Sự thật, Giả định, Đề xuất**.
- **Khóa yêu cầu (`Spec-Lock`):** Lúc biên tập câu chữ, giữ nguyên `MUST`, `SHALL`, `phải`, `không được`, con số, toán tử, ID, enum và tên field.

#### B. 5 Skill BA cốt lõi (`core/skills/`, tự viết mới 100% MIT)

| Skill | Dùng khi nào? | Đầu ra chính |
|---|---|---|
| **`ba-requirement-spec`** | Cần chuyển yêu cầu thô, còn mơ hồ thành đặc tả rõ ràng | Phạm vi In/Out, Actors, Business Rules, User Stories + AC đo được, Mermaid text, Open Questions; hỗ trợ chỉnh văn giữ Spec-Lock |
| **`ba-work-item-intake`** | Cần chuyển báo lỗi hoặc ghi chú hỗ trợ thành 1 ticket gọn | Nháp Work Item (`observations-first`), check trùng backlog, payload chờ duyệt |
| **`ba-backlog-audit`** | Cần rà backlog tìm thiếu owner, thiếu AC hoặc treo lâu | Danh sách lỗi theo từng ID và độ phủ dữ liệu (chỉ báo cáo; thiếu cột trả **Không đánh giá được**) |
| **`ba-verify-and-demo`** | Cần bảng Testcase/RTM và dữ liệu sạch cho Desk Check/Demo | Bảng Testcase/RTM kèm `.sql`, `.csv` *(UTF-8 BOM mở chuẩn trên Excel Windows)* và `.json` đã kiểm khóa ngoại |
| **`ba-weekly-status`** | Cần viết báo cáo tiến độ tuần và giữ sổ dự án | Báo cáo tuần ngắn gọn kèm cập nhật `STATUS.md`, `facts.md`, `decisions/ADR-NNN.md` |

#### C. 3 Công cụ cục bộ (`packs/tools/`, thuần Python stdlib)

| Công cụ | Việc nó làm | Đầu ra |
|---|---|---|
| **`local-memory`** | Lưu sổ dự án bên trong `./.ba-os/` (chặn ghi ra ngoài thư mục dự án) | `STATUS.md`, `facts.md`, `decisions/ADR-NNN.md` |
| **`test-data-factory`** | Sinh dữ liệu `vi_VN` thực tế không cần mạng/`pip`, kiểm tra khóa ngoại bằng SQLite `PRAGMA foreign_keys = ON` | `.sql`, `.csv` (UTF-8 BOM), `.json` |
| **`csv-json-tracker`** | Đọc, tìm và kiểm toán file backlog `.csv`/`.json` theo Semantic Contract v1 (`--require`, `--as-of YYYY-MM-DD`) | Envelope chuẩn `status` / `audit_ready` / `unassessable_fields` |

#### D. Bộ mẫu thử ngay (chưa cần API token)
- **Walkthrough 10 phút ([sample-project/README.md](sample-project/README.md)):** Dự án giả lập *HomeCare Booking* có sẵn yêu cầu thô, bug report, backlog có bẫy thiếu cột/owner và `schema.sql`.
- **10 cạm bẫy AI của IT BA ([docs/ba-ai-pitfalls.md](docs/ba-ai-pitfalls.md)):** 10 tình huống lỗi giả lập cùng miền và lớp chặn tương ứng.

---

### 2. Cài đặt nhanh

Chạy tại gốc repository (trên Linux dùng `python3`; trên Windows dùng `py -3` nếu `python3` mở Microsoft Store):

```sh
python check_env.py
python setup.py init --defaults
python setup.py sync --dry-run
python setup.py sync
python setup.py doctor
```

- `init` tạo `local/profile.toml` và giữ nguyên `sample-project/`. Dùng `--repo DIR` hoặc `--home DIR` (`BA_AI_OS_HOME`) nếu muốn cài vào HOME riêng.
- `sync` chép tools vào `.claude/ba-ai-os/` và 5 skill vào `.claude/skills/`, chỉ gộp key `ba_ai_os_managed` trong `.claude/settings.json` và giữ nguyên mọi skill hay cấu hình riêng. File đã sửa tay được bảo vệ (bỏ qua cả skill trừ khi có `--force`; không ghi đè skill trùng tên chưa quản lý). `sync --rollback` khôi phục lại snapshot trước đó.
- `doctor` kiểm tra Canary theo manifest và bỏ qua skill riêng của người dùng. Chi tiết xem thêm tại [core/README.md](core/README.md).

---

### 3. Môi trường, quyền riêng tư và kiểm thử

- **Cài đặt local không cần tracker, Node, pip hay quyền Admin.** Python >= 3.11 và Claude Code cần cài sẵn qua kênh IT; `check_env.py` chỉ đọc và in mẫu ticket IT nếu máy còn thiếu.
- **Claude Code gửi prompt lên cloud Anthropic.** Cài local không đổi luồng dữ liệu này, nên chỉ đưa thông tin được phép chia sẻ vào khung chat.
- **Không sửa `~/.claude/CLAUDE.md` cá nhân:** Để bật `Safety Floor` cho một dự án, import `@~/.claude/ba-ai-os/safety-floor.md` trong `CLAUDE.md` của dự án đó (xem `sample-project/CLAUDE.md`). Adapter mặc định đặt `supports_hooks: false` (tự hạ sang chỉ đọc).

```sh
# Chạy test offline, eval và cổng clean-room
python -m unittest discover -s tests -v
python evals/routing_eval.py --offline-check
python evals/spec_lock.py --self-check
python scripts/clean_room_scan.py --commits
python scripts/allowlist_tool.py --verify
python scripts/install_git_hooks.py
```

Chi tiết bộ đánh giá `dev`/`held_out` và Spec-Lock nằm tại [evals/README.md](evals/README.md). Mã nguồn phát hành theo [MIT License](LICENSE); chính sách thành phần ngoài tại [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

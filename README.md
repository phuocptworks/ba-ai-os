[English](README.en.md) | **Tiếng Việt**

# ba-ai-os v1.0

License: MIT · Python 3.11+ · Windows 10/11 và Linux.
Core P2 dùng standard library, có 0 third-party skills hoặc bundled dependencies.

### Phạm vi

Gate 0 kiểm kê provenance/SHA-256, quét working tree và toàn bộ Git history,
kiểm tra email tác giả/committer, và chạy gate trước push. P2 có năm BA Core Skills, Safety Floor,
sync bằng copy, backup/rollback, Canary theo manifest và ba tool pack mặc định.

| Pack | Khả năng | Đầu ra |
| --- | --- | --- |
| local-memory | Ghi nhớ dự án trong `.ba-os/` | STATUS, facts, ADR |
| test-data-factory | Dữ liệu vi_VN có kiểm tra SQLite FK/constraints | SQL, CSV BOM, JSON |
| csv-json-tracker | Đọc issue với coverage rõ ràng | Envelope Contract v1 |

### Quickstart

Chạy tại repository; trên Linux dùng `python3` thay cho `python` nếu cần.

```sh
python check_env.py
python setup.py init --defaults
python setup.py sync --dry-run
python setup.py sync
python setup.py doctor
```

`init` tạo `local/profile.toml` và `sample-project/`. `--repo DIR` chọn nguồn,
`--home DIR` hoặc `BA_AI_OS_HOME` chọn HOME đích; toàn bộ `.claude/` và `.ai-os/`
được đặt dưới HOME đó. Mọi test dùng HOME tạm và không cần Claude thật.

Sync cài tools vào `.claude/ba-ai-os/` và năm core skill vào `.claude/skills/`, merge duy nhất key `ba_ai_os_managed` trong
settings.json, giữ các key người dùng khác. File đã bị người dùng sửa được bỏ qua; với core skill, bỏ qua toàn skill để tránh
bản lai. `sync --force` chỉ ghi đè file đã quản lý sau backup; collision với skill
chưa quản lý luôn bị từ chối. Symlink ở thư mục skills làm bỏ qua phần cài skill. `sync --rollback` khôi phục snapshot trước lần
sync gần nhất có thay đổi, gồm nguyên byte settings cũ; backup nằm trong `.ai-os/backups/`.
Rollback từ chối nếu skill đã quản lý bị sửa sau sync. Rollback khôi phục settings tại thời điểm backup, vì vậy thay đổi settings sau đó
cũng bị hoàn nguyên. Doctor bỏ qua mọi skill riêng trong `.claude/skills/`.

### Runtime và quyền ghi

Runtime lưu bindings trong metadata và cài docs/mã pack; chưa đăng ký MCP, hooks hoặc
rule loader tự động. Để dùng Safety Floor trong Claude Code, tham chiếu bản đã cài
từ cấu hình hướng dẫn của dự án. Đây là thao tác chủ động của người dùng.

Adapter mặc định khai báo `supports_hooks: false`. Các pack cần write guard được
hạ xuống read-only: write_tools và opaque bindings bị loại khỏi cấu hình hiệu lực.
CLI pack ghi dữ liệu vẫn dùng được khi người dùng chủ động chạy lệnh và phê duyệt
đích ghi theo Safety Floor; adapter không coi hooks tồn tại là bằng chứng approval.

### Môi trường và quyền riêng tư

**Cài đặt local không cần tracker, Node, pip hoặc quyền Admin.** Python >= 3.11
và Claude Code phải được cung cấp sẵn qua kênh được IT chấp thuận. Checker chỉ đọc,
không cài phần mềm; khi CLI chưa có, chạy `claude --version` để kiểm tra PATH,
hoặc gửi mẫu yêu cầu IT trong output. Faker là enhancement tùy chọn, không bắt buộc.

**Claude Code cloud inference gửi prompts tới Anthropic.** Cài local không thay đổi
luồng inference đó. Chỉ đưa dữ liệu được phép chia sẻ vào prompt; công cụ stdlib
trong repository không tự gọi mạng. Không tuyên bố đã kiểm thử trên Windows thật.

### Kiểm thử và clean-room

```sh
python -m unittest discover -s tests -v
python scripts/clean_room_scan.py --commits
python scripts/allowlist_tool.py --verify
python scripts/install_git_hooks.py
```

Sau khi sửa nguồn, `git add .`, chạy `python scripts/allowlist_tool.py --generate`,
rồi stage lại manifest trước commit. Manifest deny-by-default phải khớp mọi tracked
file; khi Git chưa khởi tạo, helper chỉ kiểm kê working tree. Quy tắc tự hash
được ghi trong THIRD_PARTY_NOTICES.md. Scanner không thay thế kiểm tra provenance
của con người; file mới chỉ được đánh dấu original khi thực sự do dự án tạo.

Denylist ngoài repo: `--denylist FILE` hoặc `CLEANROOM_DENYLIST_FILE` với các key
`literals`, `word_boundary_case_sensitive`, `regexes` là list[str]. Email cho phép
qua `--allow-email` lặp lại hoặc `CLEANROOM_ALLOWED_EMAILS` phân cách bằng dấu phẩy.
Hook quét cả file đã bị xóa trong commit cũ. Không có dữ liệu nhạy cảm mẫu trong repo.

Mã gốc được phát hành theo [MIT](LICENSE); thông báo nguồn ngoài tại
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Bản v1.0 không bao gồm tracker kết nối
mạng, agent tự ghi external state hoặc tích hợp runtime tự động.

### Năm BA Core Skills và mẫu HomeCare

| Skill | Đầu ra chính |
| --- | --- |
| ba-requirement-spec | Đặc tả, user stories, AC; polish giữ Spec-Lock |
| ba-work-item-intake | Một Work Item Preview và payload chờ duyệt |
| ba-backlog-audit | Findings theo ID và coverage, chỉ báo cáo |
| ba-verify-and-demo | Testcase/RTM, SQL/CSV-BOM/JSON cho Desk Check |
| ba-weekly-status | Báo cáo điều hành và bộ nhớ STATUS/facts/ADR |

Thử cả năm trong [walkthrough HomeCare 10 phút](sample-project/README.md).
[10 cạm bẫy AI cho BA](docs/ba-ai-pitfalls.md) dùng tình huống giả lập cùng miền.
[Core sync](core/README.md) mô tả ownership, cleanup và rollback; [evals](evals/README.md)
mô tả dataset dev/held_out, parser stream-json, gate và giới hạn Spec-Lock.

```sh
python3 evals/routing_eval.py --offline-check
python3 evals/spec_lock.py --self-check
```

`sample-project/` được giữ nguyên khi init. Chỉ ba fixture STATUS/facts/ADR-001
được ngoại lệ khỏi ignore `.ba-os/`; bộ nhớ ở dự án khác vẫn được ignore.
Live eval cần được người vận hành chủ động chạy với model, credential và budget;
kiểm thử offline không chứng minh routing của model thực tế.

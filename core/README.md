# Core setup và Safe Skill Sync

`engine.py` dùng `RUNTIME_LAYOUTS` để quản lý công cụ, mười `CORE_SKILLS`, overlay
cá nhân và một key settings cho từng runtime. Claude Code giữ nguyên đường dẫn
`.ai-os/managed-state.json`. `pack_schema.py`
kiểm hợp đồng pack/adapter; `safety-floor.md` là nguồn block Safety Floor nhúng.

### Quy trình và giới hạn

`python3 setup.py init --defaults` tạo profile khi thiếu, giữ nguyên dự án mẫu và
chỉ bổ sung `issues.csv` nếu chưa có. `init --upgrade-profile` bổ sung đủ năm
pack từ `DEFAULTS` theo thứ tự, giữ runtime/sync_mode và pack người dùng đã chọn.
Runtime, `local_packs`, `local_skills` và comment được giữ nguyên khi nâng cấp.
Profile có khóa ngoài schema được giữ nguyên và báo lỗi để tránh mất cấu hình. `sync --dry-run` xem kế hoạch; `sync` copy các
file, lưu SHA-256 và snapshot; `sync --rollback` trở lại snapshot gần nhất có thay đổi.
Dùng `--repo` và `--home` để kiểm trong thư mục riêng; không cần cài package.

Ownership được kiểm trước khi đọc nội dung skill. Bất kỳ file/thư mục chưa quản lý
trong một core skill gây collision và bỏ qua toàn skill, kể cả với `--force`.
Chỉnh sửa file đã quản lý làm bỏ qua toàn skill khi không có `--force`. Thư mục
`.claude/skills` là symlink làm bỏ qua cài skill nhưng vẫn sync phần ba-ai-os.
`skipped_skills` ghi lý do `collision`, `symlink` hoặc `user_edit` theo từng tên.

File cũ không còn trong nguồn chỉ bị xóa khi SHA vẫn khớp; file có user edit được
giữ lại. Snapshot chỉ bao gồm target sắp thay đổi và settings/state; rollback
xác minh toàn bộ blob trước khi ghi. State `post_hashes` ghi SHA-256 thực của mọi
file đã quản lý và toàn bộ `.claude/settings.json` ngay sau sync; rollback từ chối
nếu bất kỳ file nào bị sửa/xóa sau đó, kể cả file ngoài snapshot gần nhất. File
đã bị sync xóa nhưng người dùng tạo lại cũng được bảo vệ. State cũ chưa có
`post_hashes` dùng `managed_files` làm fallback; byte settings sau sync được tái
dựng từ snapshot trước sync và `managed_settings_keys`, theo đúng quy tắc ghi
của engine. Nếu thiếu dữ kiện tái dựng, rollback từ chối trước khi ghi. Vì vậy
key settings riêng và cả thay đổi whitespace sau sync cũ cũng được bảo vệ.

Rollback khôi phục một bước theo snapshot của lần sync gần nhất có thay đổi và
hỗ trợ state `1.0.0`, `1.1.0` và `1.2.0`; không dùng snapshot làm cơ chế
merge settings. Trước khi rollback cần tự hợp nhất hoặc lưu thay đổi riêng và
khôi phục baseline hash. Không có `--force` cho rollback. Khi skill root vừa
thành symlink, sync giữ hash trước đó, không đọc xuyên symlink; rollback từ chối
cho tới khi cây thật được khôi phục.

Canary kiểm mọi hash đã quản lý và yêu cầu đủ mười SKILL.md trong state; chỉ
collision/symlink được miễn điều kiện hiện diện. Skill riêng chỉ thuộc phạm vi quản lý khi có tên trong `managed_local_skills`;
file thuộc skill không có tên trong danh sách bị từ chối, kể cả tên bắt đầu bằng `ba-`. Các thư mục rỗng do quản lý được
prune, nhưng không xóa `.claude/skills` hoặc skill anh em của người dùng.

```sh
python3 -m unittest tests.test_setup_sync tests.test_p2_skills -v
```

### Doctor và pack mặc định

Phiên bản `1.2.0` mặc định gồm `local-memory`, `test-data-factory`,
`csv-json-tracker`, `office-docs`, `spec-validators`, `control-panel`; `CORE_SKILLS` gồm mười skill. Sync cảnh báo profile cũ thiếu pack và nhắc `setup.py init --upgrade-profile`.
Doctor kiểm canary, schema pack/adapter, các file pack theo SHA-256 và metadata
`doctor_checks`. Ngoài `manifest`/`sha256`, chỉ chấp nhận grammar
`python3 -B {pack_dir}/script.py --help`, chạy bằng interpreter hiện tại không qua
shell, timeout 15 giây. Pack có file đã sửa không được thực thi doctor command.

`setup.py check-trace --index sample-project/spec-index.json` chạy checker chỉ đọc
của checkout, không cần sync trước. `--trace trace.json` nối thêm các testcase,
artifact và observation đã ghi; JSON/exit code theo [spec-validators](../packs/tools/spec-validators/README.md).
`SKILL_PACKS` nối `spec-validators` với cả bốn skill requirement, CR, API/UI và QA.

`SKILL_PACKS` ánh xạ skill sang pack cần cho workflow. Doctor báo lỗi khi pack
đã bật nhưng thiếu file; pack chủ động tắt được cảnh báo và skill dùng Markdown.
Hook Read trong adapter office-docs chỉ là metadata opt-in, không được cài vào
top-level hooks của settings.json. Xem [office-docs](../packs/tools/office-docs/README.md).

### Runtime độc lập và overlay cá nhân

`init(repo, upgrade_profile=False, runtime=None)` tạo profile từ `DEFAULTS` và
mặc định chọn Claude Code. `runtime` nhận `antigravity`, `codex`, `both`
(Claude Code và Antigravity), `all` (cả ba); `runtimes = ["claude-code", "codex"]` chọn danh sách riêng.
`RUNTIME_GROUPS` giữ nghĩa cũ của `both` để profile đã có không tự cài thêm Codex. `--runtime` trên
`init` lưu lựa chọn; trên `sync`, `doctor`, `rollback` chỉ ghi đè lần chạy đó.
`rollback` cũng có dạng tương thích `sync --rollback`. Khi thiếu profile,
`doctor` và `rollback` dùng Claude Code.

| Layout | Claude Code | Antigravity | Codex |
|---|---|---|---|
| `base_dir` | `.claude/ba-ai-os` | `.gemini/ba-ai-os` | `.codex/ba-ai-os` |
| `skills_dir` | `.claude/skills` | `.gemini/config/skills` | `.agents/skills` |
| `settings_file` | `.claude/settings.json` | `.gemini/ba-ai-os/settings.json` | `.codex/ba-ai-os/settings.json` |
| `state_file` | `.ai-os/managed-state.json` | `.ai-os/managed-state-antigravity.json` | `.ai-os/managed-state-codex.json` |
| `backups_dir` | `.ai-os/backups` | `.ai-os/backups-antigravity` | `.ai-os/backups-codex` |

Mỗi runtime có transaction, state và recovery riêng. Khi chạy `both` hoặc `all`, lỗi ở một
runtime không rollback runtime kia; CLI trả lỗi nếu một runtime thất bại. Snapshot
và hash không được chứa đường dẫn thuộc runtime khác. Các khóa mới trong state
là bổ sung tùy chọn; state Claude cũ không có overlay vẫn đọc và rollback được.

Không sửa `~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md`, `~/.gemini/config/AGENTS.md`,
`~/.codex/config.toml`, `~/.codex/hooks.json` hoặc `~/.codex/AGENTS.md`. Sync Antigravity in ghi chú
`@~/.gemini/ba-ai-os/safety-floor.md` để người dùng tự chọn đưa vào hướng dẫn.
Bản copy Markdown của core skill dùng đường dẫn công cụ theo `base_dir` của
Antigravity hoặc Codex; file nguồn và routing descriptions giữ nguyên. Personal skills được
copy nguyên byte. Cả năm adapter Antigravity và Codex có `supports_hooks = false`; pack
cần write guard bị hạ chỉ đọc trước khi tạo bindings. Không tự cài hook hay MCP.

Codex đọc skill người dùng ở `~/.agents/skills` theo [tài liệu skill](https://learn.chatgpt.com/docs/build-skills),
không theo `CODEX_HOME`. Codex có [hook](https://learn.chatgpt.com/docs/hooks), nhưng người dùng phải tự duyệt từng hook
và bộ này chưa có write guard chạy trên Codex, nên adapter vẫn khai `supports_hooks = false`.
Antigravity cũng đọc `~/.agents/skills`, nhưng ưu tiên bản cùng tên trong `~/.gemini/config/skills`.

`local_packs` và `local_skills` mặc định là `[]`. Engine đọc pack riêng từ
`local/packs/<name>/`, cài vào `<base_dir>/local-packs/<name>/`, và đọc skill riêng
từ `local/skills/<name>/SKILL.md`, cài vào `<skills_dir>/<name>/`. Tên phải duy nhất,
không có `/`, `\`, `..`, ký tự điều khiển hoặc `:`; skill không trùng `CORE_SKILLS`.
Tên local skill được so không phân biệt hoa/thường và không có dấu chấm cuối để
tránh alias trên Windows. Symlink ở thư mục nguồn, thư mục cha hay file con đều bị
từ chối trước khi cài.

Chỉ nhánh `local/packs/` gọi `load_pack(..., allow_local=True)`, cho phép license
chuỗi không rỗng và provenance `original`, `local`, `internal`, `third-party`.
`packs/tools/` luôn giữ MIT/original, exact keys, kiểm tra kiểu và fail-closed.
Bindings overlay dùng key `local-packs/<name>` để không đè bindings pack mặc định.

Từ v1.2.0-rc3, nếu chính thư mục đích của một skill cá nhân chưa được
quản lý là symlink, sync ghi `skipped_skills[name] = "symlink"` và bỏ qua
toàn bộ skill, kể cả khi dùng `--force`. Không đọc đích, không đưa file qua
link vào backup hoặc rollback. Doctor không xác nhận nội dung hay tính khả
dụng của skill ngoài bộ cài. Nếu file của skill đã thuộc managed state trước
khi thư mục bị thay bằng symlink, sync dừng để bảo vệ dữ liệu. Kiểm tra
nguồn quản lý rồi khôi phục thư mục gốc trước khi thử lại.

State lưu `managed_local_skills` cho các skill cá nhân đang chọn hoặc còn file đã
quản lý cần bảo vệ. Collision bỏ qua toàn skill kể cả `--force`; file đã sửa được
giữ lại khi bỏ chọn overlay. Mọi file được quản lý có SHA-256 và `post_hashes`.
Rollback dùng cả ownership trước và sau sync để khôi phục overlay vừa bị bỏ chọn,
nhưng không đọc hoặc xóa skill riêng ngoài danh sách. Không dùng profile hiện tại
để đoán ownership khi rollback.

```sh
python3 -B -m unittest tests.test_multiruntime_and_overlay tests.test_setup_sync -v
python3 -B setup.py init --runtime all
python3 -B setup.py sync --runtime antigravity --dry-run
python3 -B setup.py doctor --runtime all
python3 -B setup.py rollback --runtime antigravity
```

`check_env.py` phát hiện `agy`, `codex` qua PATH và đọc `--version` nếu có. Đây là kiểm
tra tùy chọn; doctor Antigravity và Codex cũng không yêu cầu Claude Code. Bộ test dùng HOME
tạm và mock CLI, nên không đo khả năng routing hay chạy prompt trên runtime thật.

### Bộ nhớ 2.0 và dọn snapshot

Skill lõi thứ mười `ba-memory` dùng `local-memory` cho fact, context và quan hệ.
Ba workflow meeting, weekly và discovery dùng `add` cho fact đã duyệt, `context`
để đọc; `write` vẫn dành cho STATUS/ADR. Model MIT được copy cùng pack cho mỗi
runtime, không cài dependency Python thêm.

Sau sync thành công (kể cả no-op), engine giữ năm snapshot có tên timestamp mới
nhất của riêng runtime và luôn giữ thư mục state đang trỏ. Chỉ dọn thư mục đúng
mẫu do engine tạo có snapshot.json; bỏ qua symlink ở mọi cấp và tên lạ. Không
dọn trong dry-run hoặc khi sync thất bại.

Backup cleanup skips a locked snapshot and continues with older snapshots; the active snapshot and five newest snapshots stay protected.

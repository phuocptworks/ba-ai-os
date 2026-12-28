[English](README.en.md) | **Tiếng Việt**

# Bảo trì ba-ai-os

Hướng dẫn này mô tả các hợp đồng cần giữ khi sửa nguồn. Người dùng mới có thể bắt
đầu với [README](../../README.vi.md) và [HomeCare Booking](../../sample-project/README.md).

### Sync và công cụ

`CORE_SKILLS` trong `core/engine.py` là nguồn danh sách 10 skill. Sync quản lý đúng
các thư mục đó, skill cá nhân đã chọn cùng pack đã bật, chỉ gộp key `ba_ai_os_managed` của settings.json.
File sửa tay, collision và symlink được bảo vệ; rollback xác minh hash trước khi ghi.

`SKILL_PACKS` khai báo công cụ các workflow cần. Doctor kiểm pack đã bật nhưng bị
thiếu; pack chủ động tắt được báo cùng hướng fallback Markdown. Adapter có
`supports_hooks` theo từng pack; pack cần write guard bị hạ chỉ đọc nếu thiếu hooks.

Hook Convert-Before-Read của office-docs nằm trong metadata adapter, không được
auto-install vào top-level settings. Xem [hợp đồng và cách bật hook](../../packs/tools/office-docs/README.md).
Cache dưới `.ba-os/converted/` là dữ liệu cục bộ, không đưa vào allowlist hay Git.

### Runtime và provenance

Mặc định chỉ dùng Python 3.11+ stdlib. MarkItDown được phát hiện qua PATH hoặc
module, chạy bằng subprocess không shell với timeout 60 giây; không vendored.
`check_env.py` báo dependency này là tùy chọn, kèm lệnh cài không cần Admin.
Agent Office Toolkit cần Rust và Node.js nên chỉ là công cụ cài riêng: bộ này chỉ
kiểm skill của nó đã có chưa, không gọi và không vendored mã.

Giữ các skill và mã mới nguyên gốc MIT, thêm SPDX cho mọi file Python mới. Không
đưa Office/PDF/ZIP binary, đường dẫn cá nhân, credential hoặc dữ liệu tổ chức vào
nguồn. Tạo binary fixture trong TemporaryDirectory và verify kết quả thực tế.

### Kiểm tra

```sh
python3 -B -m unittest discover -s tests -v
python3 -B evals/routing_eval.py --offline-check
python3 -B evals/spec_lock.py --self-check
python3 -B scripts/clean_room_scan.py
python3 -B scripts/allowlist_tool.py --verify
```

Routing có dev 82 và held_out 68 prompt. Harness tính phân bố theo CORE_SKILLS,
yêu cầu ít nhất 6/5 positive mỗi skill ở dev/held_out và có negative. Gate cần ít
nhất 2 repeats, ≥90% tổng, ≥80% từng skill, ≤10% negative false positive và 0 INVALID.
Pilot không đạt gate. Offline/mock chỉ kiểm harness; xem [live eval](../../evals/README.md).

### Allowlist khi không được sửa index thật

Helper dùng danh sách tracked từ index được Git chọn. Dùng index tạm để kiểm cả
file mới trong Worker; các lệnh dưới đây không commit hoặc đồng bộ remote:

```sh
task_index=$(mktemp)
rm "$task_index"
task_objects=$(mktemp -d)
export GIT_INDEX_FILE="$task_index"
export GIT_OBJECT_DIRECTORY="$task_objects"
export GIT_ALTERNATE_OBJECT_DIRECTORIES="$(git rev-parse --absolute-git-dir)/objects"
git read-tree HEAD
git add -A -- .
python3 -B scripts/allowlist_tool.py --generate
git add -- allowlist.toml
python3 -B scripts/allowlist_tool.py --verify
python3 -B -m unittest discover -s tests -v
rm "$task_index"
unset GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
rm -r "$task_objects"
```

Giữ cùng index/object environment khi chạy kiểm tra license để inventory thấy
file mới. Object directory tạm cho phép git add chạy khi .git/ chỉ đọc.
Có thể dùng `--denylist FILE` hoặc `CLEANROOM_DENYLIST_FILE` cho bộ lọc riêng bên
ngoài repo. Xem [notices](../../THIRD_PARTY_NOTICES.md) và [MIT](../../LICENSE).

### Antigravity, Codex và personal overlay

Phiên bản `1.2.0` giữ nguyên layout Claude Code và thêm `RUNTIME_LAYOUTS` cho
Antigravity: `.gemini/ba-ai-os/`, `.gemini/config/skills/`, settings trong
`.gemini/ba-ai-os/settings.json`, state `.ai-os/managed-state-antigravity.json`
và backup `.ai-os/backups-antigravity/`. Codex dùng
`.codex/ba-ai-os/`, `.agents/skills/`, state `.ai-os/managed-state-codex.json` và backup
`.ai-os/backups-codex/`. `--runtime claude-code|antigravity|codex|both|all`
áp dụng cho `init`, `sync`, `doctor`, `rollback`; `sync --rollback` vẫn dùng được.
Profile nhận `runtime` hoặc `runtimes`; nâng cấp giữ lựa chọn, overlay và comment.

State/backup chỉ được chứa target của đúng runtime. Với `both` (Claude Code và Antigravity) hoặc `all` (cả ba), mỗi runtime hoàn
thành hoặc recovery độc lập; kiểm cả hai rồi trả mã lỗi nếu một runtime thất bại.
State Claude `1.0.0`/`1.1.0` vẫn được đọc và rollback. Không sửa `CLAUDE.md`,
`GEMINI.md`, `AGENTS.md`, `config.toml` hoặc `hooks.json` của Codex; chỉ in đường dẫn Safety Floor cho Antigravity.
Bản cài core skill đổi đường dẫn công cụ theo runtime, giữ nguyên nguồn routing.

Giữ cả năm `adapters/antigravity.json` và năm `adapters/codex.json` với exact
`ADAPTER_KEYS`, đúng tên runtime, `supports_hooks: false`, MCP/hooks rỗng, rule snippets rỗng. Pack
có `requires_write_guard: true` bị hạ chỉ đọc; các local tool không cần guard vẫn
được giữ. `agy` và `codex` là dependency tùy chọn, thiếu không làm hỏng Claude preflight.

`local/` được gitignore và loại khỏi allowlist. `local_packs` chỉ đọc từ
`local/packs/<name>/`, cài vào namespace `local-packs/`; `local_skills` chỉ đọc từ
`local/skills/<name>/SKILL.md`, cài vào skills root của runtime. Cấm traversal,
symlink và tên skill trùng core. `allow_local=True` chỉ áp dụng pack cá nhân:
license không rỗng, provenance thuộc `original`, `local`, `internal`, `third-party`;
không nới schema hoặc write guard của bất kỳ pack nào trong `packs/tools/`.

Kiểm `managed_local_skills`, ownership SHA-256 và `post_hashes` khi sửa engine.
Skill chưa quản lý phải được giữ nguyên, kể cả collision khi `--force`; rollback
phải khôi phục ownership trước khi overlay bị bỏ chọn. Xem [hợp đồng engine](../../core/README.md)
và [test runtime/overlay](../../tests/test_multiruntime_and_overlay.py).


### Bảo trì local-memory 2.0

Runtime kèm một model MIT 3,16 MB, chỉ cần Python stdlib. Dựng lại bằng
`scripts/build_memory_model.py --source CACHE` (numpy chỉ dùng khi bảo trì).
Hai lần dựng phải cùng SHA-256
`7f15753c4a309f2077fbeb15801cb26d6aa6d6ba9773d90269aa256e8b9818d0`.
Đo hai quy tắc tokenizer, BA top-3, XQuAD, thời gian và dung lượng 1.000 fact bằng
`scripts/measure_memory.py --source CACHE --lab LAB`. Không đọc golden/full.
Allowlist chỉ chấp nhận third-party cho
`packs/tools/local-memory/memory_model.bin` và ba file trong `ui/vendor/`; pack
vẫn original/MIT. Khi nâng thư viện đồ thị, cập nhật `NOTICES.txt`, mã SHA-256
và phiên bản trong THIRD_PARTY_NOTICES rồi tái sinh allowlist. Máy chủ giao diện ở
`memory_ui.py`, kiểm bằng `tests.test_memory_ui`. Xem README
gói về các ngưỡng và THIRD_PARTY_NOTICES về toàn văn MIT và copyright model2vec đã được Coordinator xác minh.
Sync thành công giữ năm backup mới nhất của mỗi runtime và luôn giữ bản state
đang trỏ; không dọn symlink hay tên lạ.

| Phép đo | Kết quả | Ngưỡng |
| --- | --- | --- |
| BA top 3, bộ chỉnh | 18/24 | ≥18/24 |
| XQuAD vi→vi, 0 / mặc định | 95,75% / 95,75% | ≥94% ở mặc định |
| XQuAD en→vi, 0 / mặc định | 77,50% / 76,75% | ≥74% ở mặc định |
| XQuAD không dấu, 0 / mặc định | 94,25% / 94,25% | ≥91% ở mặc định |
| Câu vô đáp án trả rỗng | **15/42 = 35,71%** | Mục tiêu ≥70%, **không đạt** |
| Dựng chỉ mục 1.000 fact | 1,4057 giây | <10 giây |
| Search 1.000 fact gồm khởi động, 5 lần | 0,2421–0,2742 giây | <0,4 giây |
| Chỉ mục 1.000 fact | 827.392 byte | ≤2.700.000 byte |
| Model | 3.163.062 byte | ≤5.000.000 byte |

Quy tắc theo từng từ đạt XQuAD 95,75% / 76,75% / 94,25% ở threshold=0,
và 95,75% / 76,25% / 94,25% ở mặc định; BA cũng 18/24. Giữ quy tắc 60% cả
câu vì en→vi cao hơn. Chỉ chạy XQuAD một lượt sau khi chốt phần xếp hạng.

Tỉ lệ trả rỗng **chưa đạt mục tiêu**. Giữ ngưỡng 0,25 để bảo toàn BA 18/24 và
khả năng hỏi diễn đạt khác; đánh đổi là nhiều câu tiếng Việt không có đáp án
vẫn ra ứng viên. Không tăng ngưỡng hoặc thay câu thử để làm đẹp số. Kết quả tìm
kiếm không chứng minh kho có đáp án; agent cần đọc nội dung và kiểm nguồn.

Khi kiểm bằng index/object Git tạm, giữ biến môi trường cho inventory nguồn.
Fixture Git tự tạo trong test phải bỏ biến index, object và alternate-object;
khi quét lịch sử fixture, thay toàn bộ môi trường để không trộn object nguồn.


Đo lại T-010: nhãn khớp yếu ở kết quả đầu xuất hiện trên **6/24 câu có đáp án** và **9/42 câu không có đáp án**; kết quả rỗng không tính là khớp yếu. Nhãn dùng điểm <0,43 đồng thời trùng <60% từ có nghĩa, không đổi ngưỡng 0,25. `--json` là định dạng máy đọc: search/list/add giữ mảng, context trả object `notice` và `items`; dữ liệu bên trong vẫn cần kiểm nguồn.

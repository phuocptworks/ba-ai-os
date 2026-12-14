[English](README.en.md) | **Tiếng Việt**

# Bảo trì ba-ai-os

Hướng dẫn này mô tả các hợp đồng cần giữ khi sửa nguồn. Người dùng mới có thể bắt
đầu với [README](../../README.md) và [HomeCare Booking](../../sample-project/README.md).

### Sync và công cụ

`CORE_SKILLS` trong `core/engine.py` là nguồn danh sách 9 skill. Sync quản lý đúng
các thư mục đó cùng pack đã bật, chỉ gộp key `ba_ai_os_managed` của settings.json.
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

Routing có dev 72 và held_out 60 prompt. Harness tính phân bố theo CORE_SKILLS,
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

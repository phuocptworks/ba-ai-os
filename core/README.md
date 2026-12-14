# Core setup và Safe Skill Sync

`engine.py` quản lý `.claude/ba-ai-os/`, đúng chín tên trong `CORE_SKILLS` dưới
`.claude/skills/`, một key settings và `.ai-os/managed-state.json`. `pack_schema.py`
kiểm hợp đồng pack/adapter; `safety-floor.md` là nguồn block Safety Floor nhúng.

### Quy trình và giới hạn

`python3 setup.py init --defaults` tạo profile khi thiếu, giữ nguyên dự án mẫu và
chỉ bổ sung `issues.csv` nếu chưa có. `init --upgrade-profile` bổ sung đủ năm
pack từ `DEFAULTS` theo thứ tự, giữ runtime/sync_mode và pack người dùng đã chọn.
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
cần chạy engine khớp `ba_ai_os_version` của state; không dùng snapshot làm cơ chế
merge settings. Trước khi rollback cần tự hợp nhất hoặc lưu thay đổi riêng và
khôi phục baseline hash. Không có `--force` cho rollback. Khi skill root vừa
thành symlink, sync giữ hash trước đó, không đọc xuyên symlink; rollback từ chối
cho tới khi cây thật được khôi phục.

Canary kiểm mọi hash đã quản lý và yêu cầu đủ chín SKILL.md trong state; chỉ
collision/symlink được miễn điều kiện hiện diện. Skill riêng ngoài danh sách không
được claim qua state, kể cả tên bắt đầu bằng `ba-`. Các thư mục rỗng do quản lý được
prune, nhưng không xóa `.claude/skills` hoặc skill anh em của người dùng.

```sh
python3 -m unittest tests.test_setup_sync tests.test_p2_skills -v
```

### Doctor và pack mặc định

Phiên bản `1.1.0` mặc định gồm `local-memory`, `test-data-factory`,
`csv-json-tracker`, `office-docs`, `spec-validators`; `CORE_SKILLS` gồm chín skill. Sync cảnh báo profile cũ thiếu pack và nhắc `setup.py init --upgrade-profile`.
Doctor kiểm canary, schema pack/adapter, các file pack theo SHA-256 và metadata
`doctor_checks`. Ngoài `manifest`/`sha256`, chỉ chấp nhận grammar
`python3 -B {pack_dir}/script.py --help`, chạy bằng interpreter hiện tại không qua
shell, timeout 15 giây. Pack có file đã sửa không được thực thi doctor command.

`SKILL_PACKS` ánh xạ skill sang pack cần cho workflow. Doctor báo lỗi khi pack
đã bật nhưng thiếu file; pack chủ động tắt được cảnh báo và skill dùng Markdown.
Hook Read trong adapter office-docs chỉ là metadata opt-in, không được cài vào
top-level hooks của settings.json. Xem [office-docs](../packs/tools/office-docs/README.md).

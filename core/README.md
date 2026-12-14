# Core setup và Safe Skill Sync

`engine.py` quản lý `.claude/ba-ai-os/`, đúng năm tên trong `CORE_SKILLS` dưới
`.claude/skills/`, một key settings và `.ai-os/managed-state.json`. `pack_schema.py`
kiểm hợp đồng pack/adapter; `safety-floor.md` là nguồn block Safety Floor nhúng.

### Quy trình và giới hạn

`python3 setup.py init --defaults` tạo profile khi thiếu, giữ nguyên dự án mẫu và
chỉ bổ sung `issues.csv` nếu chưa có. `sync --dry-run` xem kế hoạch; `sync` copy các
file, lưu SHA-256 và snapshot; `sync --rollback` trở lại snapshot gần nhất có thay đổi.
Dùng `--repo` và `--home` để kiểm trong thư mục riêng; không cần cài package.

Ownership được kiểm trước khi đọc nội dung skill. Bất kỳ file/thư mục chưa quản lý
trong một core skill gây collision và bỏ qua toàn skill, kể cả với `--force`.
Chỉnh sửa file đã quản lý làm bỏ qua toàn skill khi không có `--force`. Thư mục
`.claude/skills` là symlink làm bỏ qua cài skill nhưng vẫn sync phần ba-ai-os.
`skipped_skills` ghi lý do `collision`, `symlink` hoặc `user_edit` theo từng tên.

File cũ không còn trong nguồn chỉ bị xóa khi SHA vẫn khớp; file có user edit được
giữ lại. Snapshot chỉ bao gồm target sắp thay đổi và settings/state; rollback
xác minh toàn bộ blob trước khi ghi và bảo vệ mọi skill đã bị sửa sau sync.
Rollback phần safety-floor và settings giữ hợp đồng P1: khôi phục byte snapshot,
kể cả chỉnh sửa sau sync. Snapshot không phải cơ chế merge settings.

Canary kiểm mọi hash đã quản lý và yêu cầu đủ năm SKILL.md trong state; chỉ
collision/symlink được miễn điều kiện hiện diện. Skill riêng ngoài danh sách không
được claim qua state, kể cả tên bắt đầu bằng `ba-`. Các thư mục rỗng do quản lý được
prune, nhưng không xóa `.claude/skills` hoặc skill anh em của người dùng.

```sh
python3 -m unittest tests.test_setup_sync tests.test_p2_skills -v
```

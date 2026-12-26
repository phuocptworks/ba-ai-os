# Công cụ kiểm kê và clean-room

`allowlist_tool.py` sinh và xác minh provenance MIT/SHA-256; manifest tự hash với
64 số 0 tại trường hash của chính nó. Khi có Git, inventory dùng tracked files;
Coordinator cần stage file mới trước khi `--generate`, rồi stage manifest.

Khi không có Git, `working_inventory` loại `local/`, cache và `.ba-os/` theo mặc
định. Chỉ ba fixture được giữ: `sample-project/.ba-os/STATUS.md`, `facts.md` và
`decisions/ADR-001.md` trong đúng thư mục đó. Không mở rộng ngoại lệ sang ADR khác,
file khác hoặc dự án khác; `.gitignore` có cùng phạm vi ngoại lệ.

`clean_room_scan.py` quét working tree; `--commits` thêm mọi blob lịch sử và email
người tạo/committer. Archive `.zip`, `.docx`, `.xlsx`, `.pptx` được stream-read
để quét XML/text member đã giải nén, nhận UTF-8/16/32 và ghi nhãn `archive!member`.
Trước khi đọc kiểm path/symlink/collision; giới hạn 2.000 entry, tổng byte thực
50 MiB và ratio 100 khi entry lớn hơn 1 MiB. Archive lỗi/vượt giới hạn là violation
fail-closed; không extract hoặc thực thi nội dung, không đọc XML bằng parser
có khả năng tải entity. XML được chặn DTD/entity/depth rồi quét cả text/attribute
đã decode entity, nhờ đó phát hiện nội dung bị chia giữa các XML text node. Các archive lồng nhau không được giải nén đệ quy.
 `install_git_hooks.py` cài gate pre-push khi được phép thay đổi
Git. Hook gỡ các biến `GIT_*` do git đặt nên push được từ cả clone chính và worktree phụ.
Các script chỉ dùng Python stdlib; denylist ngoài repo được hỗ trợ bằng flag.

```sh
python3 scripts/allowlist_tool.py --generate
python3 scripts/allowlist_tool.py --verify
python3 scripts/clean_room_scan.py
python3 -m unittest tests.test_licenses tests.test_clean_room tests.test_p2_skills -v
```

Manifest cũ sẽ làm test SHA thất bại sau sửa nguồn cho tới khi Coordinator tái sinh.
Worker không được sửa manifest hoặc Git theo task packet thì phải báo rõ gate này.

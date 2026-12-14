# Công cụ kiểm kê và clean-room

`allowlist_tool.py` sinh và xác minh provenance MIT/SHA-256; manifest tự hash với
64 số 0 tại trường hash của chính nó. Khi có Git, inventory dùng tracked files;
Coordinator cần stage file mới trước khi `--generate`, rồi stage manifest.

Khi không có Git, `working_inventory` loại `local/`, cache và `.ba-os/` theo mặc
định. Chỉ ba fixture được giữ: `sample-project/.ba-os/STATUS.md`, `facts.md` và
`decisions/ADR-001.md` trong đúng thư mục đó. Không mở rộng ngoại lệ sang ADR khác,
file khác hoặc dự án khác; `.gitignore` có cùng phạm vi ngoại lệ.

`clean_room_scan.py` quét working tree; `--commits` thêm mọi blob lịch sử và email
người tạo/committer. `install_git_hooks.py` cài gate pre-push khi được phép thay đổi
Git. Các script chỉ dùng Python stdlib; denylist ngoài repo được hỗ trợ bằng flag.

```sh
python3 scripts/allowlist_tool.py --generate
python3 scripts/allowlist_tool.py --verify
python3 scripts/clean_room_scan.py
python3 -m unittest tests.test_licenses tests.test_clean_room tests.test_p2_skills -v
```

Manifest cũ sẽ làm test SHA thất bại sau sửa nguồn cho tới khi Coordinator tái sinh.
Worker không được sửa manifest hoặc Git theo task packet thì phải báo rõ gate này.

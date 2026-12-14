[English](README.en.md) | **Tiếng Việt**

# Tài liệu bảo trì `ba-ai-os` (Upstream MIT)

Trang này dành cho người bảo trì mã nguồn gốc `ba-ai-os`. Người dùng mới chỉ cần xem [README.md](../../README.md) và [sample-project/README.md](../../sample-project/README.md).

---

### 1. Cơ chế đồng bộ, quyền sở hữu và rollback

- `sync` chép tools vào `.claude/ba-ai-os/` và đúng 5 skill trong hằng `CORE_SKILLS` vào `.claude/skills/`, chỉ gộp key `ba_ai_os_managed` trong `.claude/settings.json`.
- File đã sửa tay được bảo vệ (bỏ qua nguyên tử cả skill trừ khi có `--force`; collision với skill chưa quản lý luôn bị từ chối). `sync --rollback` khôi phục snapshot gần nhất.
- Adapter mặc định đặt `supports_hooks: false` (tự hạ sang chỉ đọc nếu pack yêu cầu write guard). Chi tiết xem tại [core/README.md](../../core/README.md).

### 2. Kiểm thử, eval và cổng clean-room

```sh
python -m unittest discover -s tests -v
python evals/routing_eval.py --offline-check
python evals/spec_lock.py --self-check
python scripts/clean_room_scan.py --commits
python scripts/allowlist_tool.py --verify
python scripts/install_git_hooks.py
```

- Sau khi thêm hoặc sửa file, chạy `git add .`, tái sinh manifest bằng `python scripts/allowlist_tool.py --generate`, rồi stage `allowlist.toml` trước khi commit.
- Có thể truyền denylist ngoài repo qua `--denylist FILE` hoặc `CLEANROOM_DENYLIST_FILE`. Chi tiết bộ eval `dev`/`held_out` và Spec-Lock xem tại [evals/README.md](../../evals/README.md).
- Mã gốc phát hành theo [MIT License](../../LICENSE); quy tắc thành phần ngoài tại [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md).

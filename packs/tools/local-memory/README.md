# local-memory

License: MIT. `LocalMemory(project_root)` chỉ đọc/ghi bên trong `.ba-os/`.
`initialize()` tạo `STATUS.md`, `facts.md` và `decisions/` khi còn thiếu;
`write_decision(1, text)` tạo `decisions/ADR-001.md`. Không ghi đè mẫu đã có.

Ví dụ: `python packs/tools/local-memory/local_memory.py sample-project init`.
Mọi traversal và symlink đều bị từ chối. Người gọi phải phê duyệt thao tác ghi.
Adapter P1 chưa có hooks nên sync hạ xuống read-only; CLI ghi chỉ chạy khi người
sử dụng chủ động gọi. P1 không đăng ký MCP hay hooks tự động.

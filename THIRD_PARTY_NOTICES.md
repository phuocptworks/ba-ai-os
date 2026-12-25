# Thông báo thành phần bên ngoài

License: MIT. Runtime mặc định có **0 third-party skills hoặc bundled dependencies**.
Mã chạy chỉ cần Python 3.11+ standard library. Faker là tùy chọn được cài riêng,
không được phân phối kèm repository. MarkItDown cũng chỉ được tích hợp lúc
runtime khi người dùng cài riêng, không vendored mã, dependency hoặc skill.
Agent Office Toolkit cũng cài riêng và không được phân phối kèm.

Mọi bổ sung trong `third_party/` phải có bản ghi dưới đây, giấy phép tương thích
và được phê duyệt trước khi bổ sung vào allowlist. Mặc định từ chối nguồn chưa rõ.

| Component | Upstream URL | Pinned Commit SHA | License | Notice / Modifications |
| --- | --- | --- | --- | --- |
| microsoft/markitdown (optional runtime) | https://github.com/microsoft/markitdown | Not pinned; separately installed | MIT | CLI/module auto-detection; no upstream source or license text bundled, no modifications. |
| phuocptworks/agent-office-toolkit (optional, used through its own skill) | https://github.com/phuocptworks/agent-office-toolkit | Not pinned; separately installed | MIT | Presence check only; no upstream source or license text bundled, no modifications. |

`allowlist.toml` kiểm kê từng file. Riêng hash của manifest được tính khi giá trị
hash của chính nó là 64 số 0, để tránh vòng lặp tự tham chiếu. Khi chưa có Git,
helper kiểm kê working tree; khi có Git, helper chỉ dùng danh sách tracked files.

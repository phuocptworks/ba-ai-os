# Thông báo thành phần bên ngoài

License: MIT. Bản v1.0 core có **0 third-party skills hoặc bundled dependencies**.
Mã chạy chỉ cần Python 3.11+ standard library. Faker là tùy chọn được cài riêng,
không được phân phối kèm repository.

Mọi bổ sung trong `third_party/` phải có bản ghi dưới đây, giấy phép tương thích
và được phê duyệt trước khi bổ sung vào allowlist. Mặc định từ chối nguồn chưa rõ.

| Component | Upstream URL | Pinned Commit SHA | License | Notice / Modifications |
| --- | --- | --- | --- | --- |

`allowlist.toml` kiểm kê từng file. Riêng hash của manifest được tính khi giá trị
hash của chính nó là 64 số 0, để tránh vòng lặp tự tham chiếu. Khi chưa có Git,
helper kiểm kê working tree; khi có Git, helper chỉ dùng danh sách tracked files.

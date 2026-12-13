# test-data-factory

License: MIT. Sinh dữ liệu `vi_VN` xác định bằng seed, dùng stdlib khi offline.
Tên, số điện thoại, địa chỉ, VND và ISO timestamps là dữ liệu tổng hợp; email dùng
`example.test`. `--faker` dùng Faker nếu đã được cài riêng, thiếu thì tự fallback.

`python packs/tools/test-data-factory/factory.py --count 10 --seed 42 --output local/fixtures`

Mỗi lần xuất đều nạp SQLite in-memory với `PRAGMA foreign_keys = ON`, kiểm tra FK,
UNIQUE, CHECK và NOT NULL trước khi ghi `data.sql`, `data.json`, CSV UTF-8 BOM.
`--ddl schema.sql --rows rows.json` hỗ trợ schema tùy chỉnh với mapping bảng sang
rows theo thứ tự bảng cha trước con. Schema DDL phải đến từ nguồn tin cậy.
`edge_case_fixtures()` cung cấp boundary, empty/null, Unicode dài, duplicate IDs
và broken FK để kiểm thử riêng; các fixture cố ý sai không nằm trong dataset hợp lệ.
Adapter chưa có write guard nên sync chỉ công bố read tools; CLI export cần lệnh
chủ động của người sử dụng. Không cần Node hoặc pip.

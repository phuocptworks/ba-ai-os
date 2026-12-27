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

### Model bộ nhớ cục bộ

`build_memory_model.py --source CACHE --output MODEL` dùng numpy khi bảo trì,
đọc `potion/tokenizer.json`, `model.safetensors` và `data/freq.pkl` đã có cục bộ;
không tải mạng. Cache pickle phải đến từ nguồn tin cậy. Chọn 30.000 token từ
bảng tần suất Wikipedia tiếng Việt/Simple English, thêm ký tự đơn và token bỏ
dấu theo cấu hình (30000, 2). Lượng tử trực tiếp 256 chiều/4 bit, nén zlib xác
định. Hai lần dựng cùng input phải có cùng SHA-256. Runtime không cần numpy.

`measure_memory.py --source CACHE --lab LAB` cần pyarrow để đọc XQuAD, đọc duy
nhất `lab/t.py` bằng AST để lấy bộ BA, không đọc golden/full. Thử cả quy tắc
60% cả câu và theo từ bằng `Model`/`Store.search` thật, in top-3, thời gian
index/search 1.000 fact, dung lượng chỉ mục và model. XQuAD đo cùng một lượt
với threshold=0 và ngưỡng mặc định; thêm 42 câu vô đáp án tự viết, chia đều
có dấu/không dấu/English trên kho BA. Bộ BA 24 câu đã dùng hạ ngưỡng 0,43
xuống 0,25 nên là bộ chỉnh, không phải số đo độc lập. Dùng dữ liệu tổng hợp
trong TemporaryDirectory, không thêm dữ liệu thử vào repo.

Allowlist giữ pack original/MIT. Chỉ đường dẫn cứng
`packs/tools/local-memory/memory_model.bin` và ba file `ui/vendor/` (giấy phép gộp
ghi theo từng file) có provenance `third-party`; tên
file cùng loại ở đường dẫn khác hoặc binary khác đều không được dùng ngoại lệ.
Worker dùng index/object tạm theo [hướng dẫn bảo trì](../docs/maintenance/README.md)
để kiểm file mới mà không sửa index thật.

`measure_memory.py` also counts weak top hits separately for the 24 answerable BA questions and 42 unanswerable questions; empty results are not weak hits.

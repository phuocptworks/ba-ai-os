# local-memory 2.0

Bộ nhớ dự án chạy offline bằng Python 3.11+ stdlib, không daemon hay dependency
Python cài thêm. Giao diện trình duyệt chạy theo lệnh, chỉ nghe trên máy. Có một model MIT đóng gói 3.163.062 byte, 30.736 token, 256 chiều,
4 bit; xem [notices](../../../THIRD_PARTY_NOTICES.md). Model thiếu/hỏng vẫn tìm theo từ.

```sh
python3 -B packs/tools/local-memory/local_memory.py sample-project init
python3 -B packs/tools/local-memory/local_memory.py sample-project context "đã chọn cách đặt lịch nào" "booking decision"
python3 -B packs/tools/local-memory/local_memory.py sample-project add --text "Chọn slot còn chỗ cho đặt lịch" --source ADR-001 --entity Booking --relation "Booking|uses|available slots"
python3 -B packs/tools/local-memory/local_memory.py sample-project search "booking slots" "đặt lịch" --limit 5 --json
python3 -B packs/tools/local-memory/local_memory.py --project-root sample-project stats
```

### Giao diện xem và quản trị

```sh
python3 -B packs/tools/local-memory/local_memory.py sample-project ui
python3 -B packs/tools/local-memory/local_memory.py sample-project ui --no-open --idle-minutes 30
```

Cách không cần lệnh: mở [Bảng điều khiển BA](../control-panel/README.md), vào trang Dự án và bấm **Mở bộ nhớ**.

Lệnh nghe trên `127.0.0.1` với cổng do hệ điều hành cấp, in địa chỉ và mở trình
duyệt mặc định. `--no-open` chỉ in địa chỉ để tự mở. Lệnh chạy tới khi bấm nút
Đóng, nhấn `Ctrl+C`, hoặc 15 phút không có yêu cầu hợp lệ (`--idle-minutes`).
Mỗi tiến trình phục vụ một dự án; không có tiến trình nền hay cache đồ thị.

Giao diện chỉ có nền sáng, không theo chế độ tối của hệ điều hành. Màu đồ thị nằm ở `PALETTE` trong `ui/app.js` và phải khớp các biến `--node-*`, `--edge-*` trong `ui/style.css`. Thanh chân trang vừa là chú thích vừa đếm số nút, liên kết đang vẽ sau bộ lọc.

Đồ thị 2D vẽ thực thể thành thẻ có chữ (thẻ to theo số liên kết), fact thành chấm, quan hệ thành đường cong nét đứt. Bố cục được tính xong trước khi hiện nên thẻ đứng yên; kéo được từng thẻ. Bước gỡ thẻ chồng nhau có hạn 0,9 giây, nên kho khoảng 1.000 fact có thể còn vài thẻ chạm nhau và trang đứng khoảng 2 giây lúc dựng. Tên quan hệ và nội dung fact chỉ hiện khi phóng to đủ và còn chỗ; nút đang chọn luôn có nhãn.
Đồ thị 3D luôn tự xoay chậm, kể cả sau khi kéo, cuộn hoặc chọn nút; chỉ đứng yên trong lúc đang kéo hoặc khi hệ điều hành yêu cầu giảm chuyển động.
Hạt sáng chạy từ nguồn tới đích trên các quan hệ, giữ khoảng 150 hạt; khi chọn một nút, hạt chỉ chạy trên liên kết của nút đó. Hạt ngừng phát khi giảm chuyển động, ẩn tab hoặc rời 3D.
Chế độ nhẹ gộp các liên kết `mention` vào một đối tượng đoạn thẳng khi có hơn 400 liên kết, vẫn giữ đủ liên kết và màu khi chọn/tìm kiếm. Mũi tên tự ẩn khi có hơn 400 quan hệ có hướng; nhãn được bố trí khoảng bốn lần mỗi giây và bố trí đầy đủ sau chuyển động cuối.

Kiểm tra hồi quy logic đồ thị 2D và 3D không cần socket/WebGL: `node tests/ui_3d.test.cjs` (chạy từ gốc repo). Bộ kiểm tra này không đo FPS hoặc thay thế kiểm tra hình ảnh trong trình duyệt.

Giao diện có đồ thị 2D/3D, danh sách, tìm kiếm và chi tiết fact; cho sửa bằng
bản thay thế (fact cũ giữ nguyên), đánh dấu hết hiệu lực và xóa sau khi xem
trước. Nếu CLI hoặc agent vừa ghi, thao tác trên trang cũ bị từ chối để xem lại.
Chỉ sửa được bản mới nhất và phải có thay đổi. Nếu một file fact đang bị khóa khi
xóa, thông báo nêu ID đã xóa và chưa xóa; đóng chương trình giữ file rồi xóa lại.
Mã trong địa chỉ chỉ dùng được một lần; không chia sẻ địa chỉ này. Trang khác
trong trình duyệt không đọc hoặc ghi được: máy chủ kiểm `Host`, `Origin`, mã
phiên và không bật CORS. Đây không phải lớp bảo vệ trước người dùng khác có
quyền đọc file dự án hay chương trình đang chạy dưới tài khoản của bạn. Thư viện
đồ thị đi kèm gói, xem [notices](../../../THIRD_PARTY_NOTICES.md).

### Lệnh và dữ liệu

`add` nhận đúng một trong `--text`, `--stdin`, `--batch FILE.json` (mảng object).
Mỗi object có `text`, `source`, `author`, `valid_from`, `valid_to`, `tags`, `entities`,
`relations` (mảng bộ ba chuỗi) và `supersedes` (mảng ID). Thiếu nguồn/author ghi
`chưa rõ`; thiếu ngày dùng ngày hiện tại. CLI dùng `--date`, `--tags TAG…`,
`--entity E` và `--relation "A|quan hệ|B"` lặp lại được. Kiểm toàn batch trước khi ghi,
chạy lại sau gián đoạn bỏ qua những dòng đã lưu, kể cả fact đã qua `valid_to` hoặc
đã có bản thay, và kể cả khi lô không ghi ngày được chạy lại vào hôm sau; chỉ fact có
sự kiện `expire` đến hạn mới được ghi lại thành bản mới. Muốn quay về nội dung cũ thì
thêm bản mới với `supersedes` trỏ tới bản hiện hành. Trùng chữ ở fact đang hiệu lực
trả lại ID cũ; riêng bản thay thế (`supersedes`) vẫn được lưu khi chỉ đổi nguồn,
thực thể, quan hệ hoặc thẻ. Tối đa ba fact tương tự được trả về để người dùng quyết định.

Mỗi fact là `.ba-os/memory/facts/YYYYMMDD-xxxxxxxx.md`, UTF-8/LF, front matter
`key: JSON` giữa hai dòng `---`. Nội dung tối đa 2.000 ký tự; danh sách tối đa 20
mục, từng chuỗi tối đa 120 ký tự. Ghi bằng tạo độc quyền và đổi tên nguyên tử,
thử lại ngắn nếu Windows/OneDrive đang giữ file. Khóa SQLite `BEGIN IMMEDIATE`
nằm ngoài dự án, tự nhả khi tiến trình chết. Máy khác merge file không cần chung
khóa; kết quả đọc khử trùng nguyên văn.

Fact được thay vẫn nguyên byte. Khoảng hiệu lực `[valid_from, valid_to)` suy ra từ
`supersedes` và sự kiện `expire ID --date YYYY-MM-DD --reason TEXT`. Hai nhánh
thay cùng ID đều được giữ; hiện `XUNG ĐỘT` khi ít nhất hai nhánh đang hiệu lực,
tính cả bản thay tiếp theo của mỗi nhánh. Bản gộp thay mọi nhánh thì hết xung đột.
Nhánh hết hạn hoặc chưa đến ngày bắt đầu không tạo cảnh báo hiện hành. `stats` báo vòng lặp, ID mồ côi,
file hỏng và tài liệu vượt trần. File lạ/hỏng bị bỏ qua, cảnh báo tên trên stderr.

`search Q…` hỗ trợ `--as-of YYYY-MM-DD`, `--history`, `--kind fact|doc|all`;
`list`, `show ID`, `graph --entity E [--as-of]`, `stats`, `reindex`, `export`
(JSONL) dùng cùng dữ liệu. `context Q… --max-chars 4000` gộp fact tìm được, một
bước liên kết qua thực thể, fact trước đó và đoạn tài liệu trong giới hạn ký tự.
Mỗi fact một dòng JSON gọn gồm `id`, `date` (khoảng hiệu lực), `status` khi đã
hết hiệu lực, `source` nếu đã biết và `text`. Không in metadata rỗng hoặc
`chưa rõ`; nguồn ngắn thì phần ngoài nội dung tối đa 120 ký tự. Nội dung chứa
xuống dòng, ID giả hay dấu phân cách vẫn nằm trong chuỗi JSON đã escape.
Mặc định search chỉ trả fact đang hiệu lực, không trả fact có ngày bắt đầu trong tương lai.

`delete ID --yes` xóa file và dựng lại chỉ mục sạch chữ cũ. Nếu fact đang thay
fact khác, chọn `--with-history` để xóa cả chuỗi trước hoặc `--restore-previous`
để khôi phục fact trước. `--with-history` bị từ chối khi một fact ngoài chuỗi còn
thay fact trong đó; thông báo nêu ID. Git, OneDrive và bản sao lưu có thể còn dữ liệu đã xóa.

### Chỉ mục và xếp hạng

Chỉ mục nằm ở `~/.ai-os/local-memory/index/<16 hex>.sqlite`; `BA_MEMORY_HOME`
đổi gốc cache và khóa. Mỗi lần dùng, đường dẫn dự án được ghi vào `projects/<16 hex>.json` cạnh đó để
bảng điều khiển liệt kê (nhiều nhất một lần mỗi giờ, bỏ qua thư mục tạm); ghi lỗi thì lệnh vẫn chạy. Meta chứa đường dẫn dự án resolve/normcase, schema và SHA
model. Mỗi lần mở đối chiếu mtime_ns, size và ctime_ns (bắt checkout giữ mtime).
Vector fact là int8 256 byte. Chỉ tính lại vector file đổi; `reindex` dựng lại hết.
SQLite hỏng, chỉ đọc hoặc bị khóa quá khoảng 3 giây dùng chỉ mục trong RAM.
Thiếu FTS5 dùng BM25 Python. Dọn chỉ mục mồ côi/90 ngày và giới hạn tổng 50 MB,
xóa cũ trước; thao tác dọn không đụng fact hay đi theo symlink.
Mỗi `Store` giữ một khóa đọc SQLite tại `BA_MEMORY_HOME/leases/<16 hex>.sqlite`
đến khi `close()`; cleanup chỉ xóa chỉ mục hoặc file phụ khi lấy được khóa
exclusive tương ứng. Nhiều Store và tiến trình có thể cùng giữ khóa đọc; khóa
tự nhả khi tiến trình chết. File lease được giữ lại để các tiến trình luôn khóa
cùng một file. Chỉ mục đang mở được giữ cả khi dự án chưa tồn tại, quá 90 ngày
hoặc cache vượt 50 MB; dọn lại sau khi Store đóng. Không giữ được lease thì dùng
chỉ mục RAM. Khóa lease tách khỏi khóa ghi fact trong `locks/`.

Đọc thêm các đoạn theo heading của `.ba-os/STATUS.md`, `facts.md`, `decisions/*.md`:
1.500 ký tự/đoạn, 500 KB/file, 2 MB/dự án. Chỉ đọc, không chuyển thành fact.

Unigram Viterbi dùng trực tiếp trọng số lượng tử, không PCA. Token bỏ dấu chỉ
áp dụng cho câu không có dấu tiếng Việt; thử dạng thường cho token viết hoa lạ.
Điểm là cosine + w × BM25 chuẩn hóa × độ tin, với w=0,3 (có dấu/English) hoặc
0,6 (tiếng Việt không dấu). Bằng chứng từ khóa là giá trị lớn hơn giữa
BM25 chuẩn hóa × min(1, BM25_max / max(3, 1,5 ln(N+2))) và tỉ lệ từ có nghĩa
của câu hỏi có trong fact, sau khi bỏ dấu và từ dừng. Fact khớp ít nhất 60%
số từ đó được giữ qua ngưỡng, kể cả kho chỉ có 1–10 fact.
`BM25_max` chỉ lấy từ tập ứng viên sau lọc hiệu lực, lịch sử và `kind`; fact
hết hạn, tương lai hoặc tài liệu bị loại không chi phối mẫu số chuẩn hóa.
Thống kê từ của FTS/BM25 vẫn tính trên toàn chỉ mục; đây không phải cam kết
điểm bất biến với mọi thay đổi corpus.
Ngưỡng tối thiểu **0,25** đã được hạ từ **0,43** bằng bộ BA **24 câu** trong
`lab/t.py`: đây là **bộ chỉnh**, không phải số đo độc lập. Các truy vấn
không có chữ/số trả rỗng. Đây là bộ tìm ứng viên, người dùng kiểm nguồn trước
khi xem là quyết định hiện tại.

Đo bằng `scripts/measure_memory.py` với binary và runtime thật, 400 câu XQuAD
chọn bằng seed 3, top 3 theo đoạn gốc sau khi xếp hạng câu. Mỗi truy vấn được
chạy với `threshold=0` và ngưỡng mặc định 0,25. XQuAD cũng từng được dùng khi
chọn tokenizer, vì vậy không phải đề chấm cuối độc lập. Không đọc golden/full.
Bộ 42 câu vô đáp án tự viết nằm trong script để chạy lại, gồm 14 câu có dấu,
14 câu không dấu và 14 câu tiếng Anh; kho đo là 24 fact BA.

| Phép đo | Kết quả | Ngưỡng |
| --- | --- | --- |
| BA top 3, bộ chỉnh | 18/24 | ≥18/24 |
| XQuAD vi→vi, 0 / mặc định | 95,75% / 95,75% | ≥94% ở mặc định |
| XQuAD en→vi, 0 / mặc định | 77,50% / 76,75% | ≥74% ở mặc định |
| XQuAD không dấu, 0 / mặc định | 94,25% / 94,25% | ≥91% ở mặc định |
| Câu vô đáp án trả rỗng | **15/42 = 35,71%** | Mục tiêu ≥70%, **không đạt** |
| Dựng chỉ mục 1.000 fact | 1,4057 giây | <10 giây |
| Search 1.000 fact gồm khởi động, 5 lần | 0,2421–0,2742 giây | <0,4 giây |
| Chỉ mục 1.000 fact | 827.392 byte | ≤2.700.000 byte |
| Model | 3.163.062 byte | ≤5.000.000 byte |

Quy tắc theo từng từ đạt XQuAD 95,75% / 76,75% / 94,25% ở threshold=0,
và 95,75% / 76,25% / 94,25% ở mặc định; BA cũng 18/24. Giữ quy tắc 60% cả
câu vì en→vi cao hơn. Chỉ chạy XQuAD một lượt sau khi chốt phần xếp hạng.

Tỉ lệ trả rỗng **chưa đạt mục tiêu**. Giữ ngưỡng 0,25 để bảo toàn BA 18/24 và
khả năng hỏi diễn đạt khác; đánh đổi là nhiều câu tiếng Việt không có đáp án
vẫn ra ứng viên. Không tăng ngưỡng hoặc thay câu thử để làm đẹp số. Kết quả tìm
kiếm không chứng minh kho có đáp án; agent cần đọc nội dung và kiểm nguồn.


### Giới hạn

Vector tĩnh 3,16 MB chủ yếu tìm ứng viên, không xác minh ý nghĩa hay quyết định
hiện tại. Quy tắc ≥60% từ trùng có thể trả fact gần chữ nhưng không trả lời được
câu hỏi. Kiểm nguồn và thời điểm trước khi sử dụng. Chưa chạy trên Windows/macOS
thật; các lỗi cp1252, khóa file, quyền và FTS5 được kiểm bằng test mô phỏng.
Model thiếu/hỏng vẫn tìm theo từ, không giữ được khả năng tìm xuyên ngôn ngữ.

### Tương thích và an toàn

API `LocalMemory.initialize/read/write/write_decision` giữ nguyên. CLI cũ
`local_memory.py . init|read|write` vẫn dùng được; `write facts.md` từ chối làm
mất dòng trừ khi có `--replace`. CLI `read/write memory/` yêu cầu lệnh fact mới.
`LocalMemory.path()` chặn `..`, đường dẫn tuyệt đối và symlink.

Mọi trường `add` được kiểm bí mật trước khi ghi; lỗi không in lại nội dung.
Kết quả hiển thị dùng chuỗi JSON escape, bỏ ANSI và nhắc fact chỉ là dữ liệu,
không phải lệnh cho agent. `--json` trả dữ liệu máy đọc. Lỗi tiếng Việt trên
stderr, mã khác 0. stdout/stderr ép UTF-8 kể cả môi trường Windows cp1252.
Pack original/MIT; model và ba file `ui/vendor/` là các ngoại lệ third-party
trong allowlist.
Adapter chưa có write guard nên bindings tự động hạ xuống chỉ đọc; CLI ghi là
thao tác người dùng chủ động cho phép. Không tự cài MCP hoặc hook.

```sh
python3 -B -m unittest tests.test_local_memory tests.test_memory_v2 tests.test_memory_ui -v
```

### Sửa lỗi review và định dạng máy đọc

`--json` dành cho máy đọc: `search`, `list`, `add` giữ dạng mảng;
`context --json` trả object có `notice` và `items`. Nội dung JSON vẫn là dữ liệu
không đáng tin cậy. Khi kết quả đầu có điểm <0,43 và trùng <60% từ có nghĩa,
context báo “Khớp yếu, có thể không có đáp án”; search trả trường `weak`.
Nhãn chỉ cảnh báo, không đổi model, trọng số hoặc ngưỡng 0,25.
Context ưu tiên hits, previous, tối đa 5 linked mới nhất, rồi docs.
`export` chỉ xuất fact và sự kiện expire, không xuất các đoạn tài liệu chỉ đọc.
Tìm fact cũ và hỏi lựa chọn thay/giữ trước khi `add` một lần với `--supersedes`.

Trên POSIX, cache/index/locks dùng quyền 0700, SQLite và fact mới dùng 0600.
Giao dịch ghi chỉ mở khi schema hoặc nguồn đổi. SQLite bật secure_delete;
reindex thử lại khi Windows khóa file và báo rõ nếu chỉ mục chưa dọn sạch.
stdin/stdout/stderr dùng UTF-8, gồm `add --stdin` và `write --stdin`.
Trên Windows, `st_ctime_ns` có thể là thời gian tạo: sửa tại chỗ giữ nguyên cả
mtime lẫn kích thước có thể chưa được phát hiện; chạy `reindex` sau thao tác đó.
File khóa mồ côi quá 90 ngày chỉ dọn khi không có chỉ mục và lấy được khóa
exclusive. File `.tmp` còn lại do mất điện được bỏ qua khi đọc và dọn dưới khóa ở lần ghi sau; fact đích
chỉ xuất hiện sau khi dữ liệu đã ghi và fsync xong, không có placeholder rỗng.

Kiểm hồi quy: `python3 -B -m unittest tests.test_memory_review tests.test_memory_v2`.

### Hồi quy hiệu lực và cleanup

`graph(..., as_of=...)` kiểm ngày theo `YYYY-MM-DD`, từ chối cả chuỗi rỗng hoặc
ngày không tồn tại. Sau khi `expire` có hiệu lực, thêm lại đúng fact cũ tạo ID
mới, kể cả trong cùng ngày và với bản thay thế. Chạy lại sự kiện expire hoặc
bản tương lai giống hệt vẫn khử trùng để retry không nhân đôi dữ liệu.

Chạy từ gốc repo, dùng toàn bộ fixture tổng hợp trong thư mục tạm:

```sh
PYTHONPATH=. python3 -P -B -m unittest tests.test_memory_regressions -v
PYTHONPATH=. python3 -P -B -m unittest tests.test_local_memory tests.test_memory_v2 tests.test_memory_review tests.test_memory_regressions -v
PYTHONPATH=. python3 -P -B -m unittest tests.test_memory_ui.MemoryUiPackagingTests tests.test_memory_ui.MemoryUiGraphLogicTests -v
```

Khi môi trường cho tạo socket loopback, chạy thêm
`PYTHONPATH=. python3 -P -B -m unittest tests.test_memory_ui.MemoryUiTests -v`.

Theo `ak-scenario`, phạm vi gồm input (ngày sai), timing (expire cùng ngày,
cleanup khác tiến trình), scale (cache vượt trần mô phỏng), state transitions
(mở/đóng, thêm lại, nhánh hết hạn), environment (SQLite thật trên Linux), error
cascades (mất chỉ mục dẫn đến fallback), data integrity (ID và retry) và business
logic (lọc tập chuẩn hóa). User types, authorization, integration và compliance
không có contract mới trong bản sửa offline này; các kiểm tra symlink, bí mật,
CLI và cô lập dự án vẫn do suite hiện có kiểm chứng. Bộ regression mới không
dùng dữ liệu thật, socket hay nguồn bên ngoài. Kiểm tra khác tiến trình không thay thế kiểm tra
khóa file trên Windows/macOS thật.

| Nhóm kịch bản | Mức ảnh hưởng | Số test mới | Bất biến kiểm tra |
| --- | --- | ---: | --- |
| Cleanup và lease | High | 6 | Không xóa index đang mở, kể cả khác tiến trình; đóng hết mới dọn; lease lỗi dùng RAM; không theo symlink |
| Ngày của graph | Medium | 1 | Ngày sai bị từ chối, biên cuối khoảng hiệu lực bị loại |
| Thêm lại sau expire | High | 2 | Tạo ID mới sau hết hạn, giữ retry expire và bản tương lai |
| Xung đột hiện hành | High | 2 | Hai nhánh hiệu lực mới cảnh báo; nhánh hết hạn/tương lai không tạo cảnh báo |
| Chuẩn hóa BM25 | Medium | 2 | Mẫu số theo ứng viên, giữ bộ lọc history/kind và điểm của fixture thật sau reindex |

Tổng 13 kịch bản hồi quy: 10 High, 3 Medium. Trên Linux/Python 3.12, bản nền
`868502c956d27fdc78809c2e9e0d8dadaa65dce2` thất bại ở 11 test tái hiện
(14 assertion thất bại và 1 TypeError trong subtest); 2 test còn lại kiểm soát
lease lỗi/symlink được thêm cùng cơ chế bảo vệ. Bản sửa đạt 103/103 test lõi
trong lệnh trên và 3/3 test offline của `MemoryUiPackagingTests`,
`MemoryUiGraphLogicTests`. 29 test `MemoryUiTests` không chạy được qua bước
khởi tạo server vì sandbox cấm tạo socket (`PermissionError: Operation not
permitted`), nên chưa xác minh HTTP. Probe QA cũ replay trên worktree với scratch
tạm đạt 25/25, không thay thế các assertion hồi quy; điểm BM25 của ca báo lỗi
giữ `0.570573 → 0.570573`. Không thay model, ngưỡng hoặc trọng số xếp hạng.


Đo lại T-010: nhãn khớp yếu ở kết quả đầu xuất hiện trên **6/24 câu có đáp án** và **9/42 câu không có đáp án**; kết quả rỗng không tính là khớp yếu. Nhãn dùng điểm <0,43 đồng thời trùng <60% từ có nghĩa, không đổi ngưỡng 0,25. `--json` là định dạng máy đọc: search/list/add giữ mảng, context trả object `notice` và `items`; dữ liệu bên trong vẫn cần kiểm nguồn.

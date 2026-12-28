# control-panel 1.0

Bảng điều khiển của ba-ai-os: trang web chạy trên máy để xem skill, dự án, tình trạng bộ cài và mở bộ nhớ dự án mà không cần nhớ lệnh. Chỉ dùng Python 3.11+ stdlib, không cần quyền admin, không gọi mạng.

### Cách mở

| Cách | Làm gì |
|---|---|
| Nhờ agent | Mở Claude Code, Codex hoặc Antigravity rồi nhắn "Mở bảng điều khiển" |
| Biểu tượng | Trong bảng điều khiển, vào trang Bộ cài và bấm **Tạo biểu tượng**. Các lần sau mở từ biểu tượng |
| Lệnh | `python3 -B packs/tools/control-panel/panel.py` |

Trang tự đóng sau 15 phút không dùng (`--idle-minutes`). Khi một trang bộ nhớ còn mở, chương trình chạy tiếp cho tới khi trang đó cũng đóng hoặc hết hạn.

### Bốn trang

- **Bắt đầu** nêu điều cần chú ý và tìm skill theo việc cần làm, kèm câu mẫu để chép.
- **Skill** liệt kê skill của bộ cài, skill tạo từ thói quen và skill tự gắn thêm; mỗi skill có vị trí file, agent dùng được và công cụ đi kèm.
- **Dự án** liệt kê dự án có bộ nhớ và mở bộ nhớ từng dự án ở một cổng riêng.
- **Bộ cài** cho biết phiên bản, file bị sửa hoặc thiếu, công cụ, vị trí token, quyền đọc lịch sử và biểu tượng.

Quyền đọc lịch sử của `habit-to-skill` là cài đặt duy nhất đổi được trên trang, riêng cho từng agent và có thông báo riêng tư trước khi bật. Cài đặt khác chỉ để xem, kèm câu nhắn cho agent.

### Lệnh

```sh
python3 -B packs/tools/control-panel/panel.py --no-open        # chỉ in địa chỉ
python3 -B packs/tools/control-panel/panel.py inventory        # in kiểm kê dạng JSON
python3 -B packs/tools/control-panel/panel.py launcher status  # hoặc create, remove
```

`--home` đổi thư mục home, dùng khi kiểm thử. Trên Windows, `launcher create` vẫn đặt biểu tượng ở Desktop và Start Menu thật.

### File

| File | Vai trò |
|---|---|
| `panel.py` | Máy chủ cục bộ và CLI |
| `inventory.py` | Kiểm kê agent, skill, công cụ, token, quyền. Chỉ đọc |
| `projects.py` | Danh sách dự án, lấy từ sổ do `local-memory` ghi và từ chỉ mục |
| `launcher.py` | Tạo và gỡ biểu tượng |
| `launch.py` | Điểm mở cố định, chép vào `~/.ai-os/panel/`; chọn bản mới nhất trong ba agent |
| `catalog.json` | Tên tiếng Việt, câu mẫu và từ khóa của skill và công cụ |
| `ui/` | Giao diện, không có thư viện ngoài |

Khi thêm skill hoặc công cụ vào bộ cài, thêm mục tương ứng trong `catalog.json`; test sẽ báo nếu thiếu. Bản nội bộ của công ty khai báo thêm token và công cụ trong `<company>/presets/panel.json` (`schema` 1, gồm `tokens` và `packs`).

### Dữ liệu và an toàn

- Trang chỉ nghe trên `127.0.0.1`, mở bằng mã dùng một lần và từ chối yêu cầu đến từ trang khác.
- File token không bao giờ được mở. Trang chỉ xem file có tồn tại, có rỗng, quyền đọc và ngày sửa.
- Mở thư mục chỉ nhận mã của vị trí đã kiểm kê, không nhận đường dẫn.
- Dữ liệu ghi ra gồm `~/.ai-os/local-memory/projects/` (đường dẫn dự án), `~/.ai-os/panel/` (điểm mở, nhật ký lỗi, sổ biểu tượng) và biểu tượng.
- Biểu tượng chỉ bị ghi đè hoặc gỡ khi nội dung vẫn là của bảng điều khiển; file khác nằm cùng chỗ được giữ nguyên.
- Thư mục không vào được chỉ báo ở dòng của nó. Ổ đĩa mạng mất kết nối có thể làm trang chờ tới khi hệ điều hành báo lỗi.
- Bỏ một dự án khỏi danh sách không xóa file nào của dự án.

### Biểu tượng theo hệ điều hành

- **Windows** tạo shortcut trên Desktop và Start Menu. Mở từ ứng dụng Claude bản Microsoft Store thì Start Menu có thể bị chuyển vào vùng riêng của ứng dụng; trang sẽ báo và chỉ giữ biểu tượng Desktop.
- **Linux** tạo mục trong menu ứng dụng.
- **macOS** chưa hỗ trợ biểu tượng; hãy nhờ agent mở.

Khi mở từ biểu tượng mà lỗi, trình duyệt hiện trang giải thích và chi tiết nằm trong `~/.ai-os/panel/panel.log`. Biểu tượng bỏ qua bản cài thiếu file và dùng bản đủ của agent khác. Gỡ bộ cài không tự gỡ biểu tượng: chạy `launcher remove` hoặc bấm **Gỡ biểu tượng** trước.

### Kiểm thử

```sh
python3 -B -m unittest tests.test_control_panel
```

Phần Windows được kiểm thử bằng hàm giả lập. Giao diện đã chạy đủ luồng trên Chrome và Firefox 161 ở Linux. Shortcut thật trên Windows và toàn bộ phần macOS chưa được thử.

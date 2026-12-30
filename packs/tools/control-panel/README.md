# control-panel 1.0

Bảng điều khiển của ba-ai-os: trang web chạy trên máy để xem skill, dự án, tình trạng bộ cài và mở bộ nhớ dự án mà không cần nhớ lệnh. Chỉ dùng Python 3.11+ stdlib, không cần quyền admin, không gọi mạng.

`catalog.json` giữ danh sách pack theo `SKILL_PACKS` trong `core/engine.py`;
`spec-validators` phục vụ bốn skill requirement, CR, API/UI và QA, gồm `check-trace`.

### Cách mở

| Cách | Làm gì |
|---|---|
| Nhờ agent | Mở Claude Code, Codex hoặc Antigravity rồi nhắn "Mở bảng điều khiển" |
| Biểu tượng | Trong bảng điều khiển, vào trang Bộ cài, mục **Biểu tượng mở nhanh** và bấm **Tạo biểu tượng**. Các lần sau mở từ dock, Desktop hoặc danh sách ứng dụng |
| Khay hệ thống | Bật công tắc **Khay hệ thống** ở trang Bộ cài, mục **Biểu tượng mở nhanh**. Menu khay mở bảng điều khiển và năm dự án dùng gần nhất |
| Lệnh | `python3 -B packs/tools/control-panel/panel.py` |

Khi trình duyệt mặc định là Edge, Chrome, Brave hoặc Chromium, bảng mở thành cửa sổ riêng như một ứng dụng. Trình duyệt khác thì mở một thẻ thường.

Trang tự đóng sau 15 phút không dùng (`--idle-minutes`). Khi một trang bộ nhớ còn mở, chương trình chạy tiếp cho tới khi trang đó cũng đóng hoặc hết hạn.

### Bốn trang

- **Bắt đầu** liệt kê việc có thể nhờ AI. Chọn một việc, điền vài chỗ, xem lại câu đã ghép rồi bấm mở agent trong thư mục dự án (xem mục Mở agent). Có file thiếu hoặc bị sửa thì một dải báo hiện ở đầu trang.
- **Skill** liệt kê skill của bộ cài, skill tạo từ thói quen và skill tự gắn thêm; mỗi skill có vị trí file, agent dùng được và công cụ đi kèm.
- **Dự án** liệt kê dự án có bộ nhớ và mở bộ nhớ từng dự án ở một cổng riêng. Bốn dự án gần nhất nằm ở thanh bên khi thanh đang mở rộng.
- **Bộ cài** chia thành các mục Tình trạng, Công cụ và quyền, Khóa truy cập, Vị trí file, Biểu tượng mở nhanh. Ở Tình trạng, mỗi ô vuông là một file của bộ cài: xanh là nguyên vẹn, cam là bị sửa, đỏ là thiếu, xanh đậm là bạn tự sửa, xám là chưa kiểm tra được. Mục Khóa truy cập chỉ hiện khi bộ cài có khai báo token.

Cảnh báo file khác với lúc cài có nút **Tôi tự sửa, bỏ qua**. Bảng nhớ đúng bản file đang thấy, nên file đổi tiếp thì cảnh báo hiện lại. File bị thiếu không bỏ qua được. Bấm **Nhắc lại file tôi tự sửa** trong danh sách file của agent để bật lại cảnh báo.

Trên trang đổi được ba thứ: biểu tượng mở nhanh, dấu file tự sửa và quyền đọc lịch sử của `habit-to-skill`. Quyền này đặt riêng cho từng agent và có thông báo riêng tư trước khi bật. Cài đặt khác chỉ để xem, kèm câu nhắn cho agent.

Thanh bên thu gọn được và nhớ lựa chọn bằng cookie của `127.0.0.1`. **Thoát** tắt chương trình và đóng cửa sổ; khi mở bằng thẻ trình duyệt thường thì bạn tự đóng thẻ.

### Mở agent

Bước 3 của mỗi việc có nút cho từng agent vừa có skill đó vừa mở được trên máy. Bảng không bao giờ gửi câu thay bạn. Câu cũng được chép sẵn vào bộ nhớ tạm.

| Agent | Cách mở, theo thứ tự ưu tiên |
|---|---|
| Claude Code | Ứng dụng Claude (`claude://code/new`), rồi terminal (`claude-cli://open`): câu được điền sẵn. Không có cả hai thì mở `claude` trong terminal và bạn tự dán |
| Codex | Ứng dụng (`codex://new`): câu được điền sẵn. Không có thì mở `codex` trong terminal và bạn tự dán |
| Antigravity | Mở `agy` trong terminal và bạn tự dán, vì `agy` chỉ có cờ chạy câu ngay (`-i`), không có cách điền sẵn |

- Thư mục lấy từ danh sách dự án hoặc đường dẫn bạn dán; thư mục mạng trên Windows (`\\máy\thư mục`) không được nhận.
- Ứng dụng Claude luôn hỏi có tin thư mục không. Câu điền sẵn thay chữ đang gõ dở trong ô chat mới của ứng dụng.
- Trình duyệt và hệ điều hành không báo lại ứng dụng đã mở hay chưa, nên trang chỉ nói "Đang mở".
- macOS chỉ có nút Sao chép.

### Báo lỗi

Ở trang Bộ cài, mục Tình trạng, bấm **Tạo báo cáo lỗi**. Bạn xem đúng từng chữ sẽ gửi, thêm mô tả, rồi sao chép hoặc lưu thành file `.txt`. Bảng không tự gửi đi đâu. Bảng không mở được thì nhờ agent chạy lệnh `panel.py report`.

| Có trong báo cáo | Không có trong báo cáo |
|---|---|
| Hệ điều hành, bản Python, bản bộ cài, trình duyệt và cỡ cửa sổ | Tên người dùng, tên máy, đường dẫn trên máy |
| Tên skill và công cụ có trong danh mục của bộ cài | Tên skill riêng, tên dự án, tên công ty; các mục này chỉ được đếm |
| File của bộ cài bị thiếu hoặc bị sửa: tên file quen thuộc như `SKILL.md`, còn lại chỉ ghi thư mục và loại file | Tên file lạ và nội dung mọi file |
| Loại lỗi, mã lỗi, dòng lỗi trong chương trình của bộ cài | Lời báo lỗi nguyên văn, vì hay chứa đường dẫn |
| Số khóa truy cập được khai báo, bị thiếu hoặc có cảnh báo | Tên, vị trí và nội dung khóa truy cập |

`report.py` chỉ ghép từ chữ có sẵn, tên trong danh mục, số đếm và giá trị đúng khuôn. Muốn thêm một trường thì theo cách đó, đừng chép giá trị thô từ kiểm kê. Phần mô tả do người dùng gõ được giữ nguyên.

Lỗi trong lúc dùng bảng được rút gọn và giữ trong bộ nhớ, tối đa 10 lỗi, mất khi bảng đóng. Lỗi khởi động lấy từ `panel.log`.

### Lệnh

```sh
python3 -B packs/tools/control-panel/panel.py --no-open        # chỉ in địa chỉ
python3 -B packs/tools/control-panel/panel.py inventory        # in kiểm kê dạng JSON
python3 -B packs/tools/control-panel/panel.py report           # in báo cáo lỗi đã bỏ thông tin riêng
python3 -B packs/tools/control-panel/panel.py launcher status  # hoặc create, remove, tray_on, tray_off
```

`--home` đổi thư mục home, dùng khi kiểm thử. Trên Windows, `launcher create` vẫn đặt biểu tượng ở Desktop và Start Menu thật.

### File

| File | Vai trò |
|---|---|
| `panel.py` | Máy chủ cục bộ và CLI |
| `inventory.py` | Kiểm kê agent, skill, công cụ, token, quyền. Chỉ đọc |
| `projects.py` | Danh sách dự án, lấy từ sổ do `local-memory` ghi và từ chỉ mục |
| `launcher.py` | Tạo và gỡ biểu tượng, ghim dock GNOME, bật tắt khay |
| `window.py` | Mở trang thành cửa sổ riêng |
| `opener.py` | Tìm agent trên máy và mở agent đúng thư mục |
| `report.py` | Tạo báo cáo lỗi không kèm thông tin riêng |
| `tray.py` | Biểu tượng khay hệ thống: AppIndicator trên Linux, `Shell_NotifyIcon` trên Windows |
| `launch.py` | Điểm mở cố định, chép vào `~/.ai-os/panel/`; chọn bản mới nhất trong ba agent |
| `catalog.json` | Tên tiếng Việt, câu mẫu và từ khóa của skill và công cụ |
| `ui/` | Giao diện, không có thư viện ngoài |

Khi thêm skill hoặc công cụ vào bộ cài, thêm mục tương ứng trong `catalog.json`; test sẽ báo nếu thiếu. Trường `form` chứa câu ghép và các ô cần điền; `blank` là chữ dùng khi ô bỏ trống, `lead` là chữ đứng trước nội dung đã điền. Trường `group` xếp skill vào một trong bốn nhóm việc. Bản nội bộ của công ty khai báo thêm token và công cụ trong `<company>/presets/panel.json` (`schema` 1, gồm `tokens` và `packs`).

### Dữ liệu và an toàn

- Trang chỉ nghe trên `127.0.0.1`, mở bằng mã dùng một lần và từ chối yêu cầu đến từ trang khác.
- File token không bao giờ được mở. Trang chỉ xem file có tồn tại, có rỗng, quyền đọc và ngày sửa.
- Câu bạn soạn chỉ đi qua liên kết đã mã hóa, không được ghép vào dòng lệnh.
- Mở thư mục chỉ nhận mã của vị trí đã kiểm kê, không nhận đường dẫn.
- Dữ liệu ghi ra gồm `~/.ai-os/local-memory/projects/` (đường dẫn dự án), `~/.ai-os/panel/` (điểm mở, nhật ký lỗi, sổ biểu tượng, dấu file tự sửa trong `accepted.json`) và biểu tượng.
- Biểu tượng chỉ bị ghi đè hoặc gỡ khi nội dung vẫn là của bảng điều khiển; file khác nằm cùng chỗ được giữ nguyên.
- Thư mục không vào được chỉ báo ở dòng của nó. Ổ đĩa mạng mất kết nối có thể làm trang chờ tới khi hệ điều hành báo lỗi.
- Bỏ một dự án khỏi danh sách không xóa file nào của dự án.

### Biểu tượng theo hệ điều hành

- **Windows** không cho chương trình tự ghim lên taskbar: mở bảng rồi bấm chuột phải vào biểu tượng trên taskbar và chọn ghim. Bộ cài tạo shortcut trên Desktop và Start Menu. Mở từ ứng dụng Claude bản Microsoft Store thì Start Menu có thể bị chuyển vào vùng riêng của ứng dụng; trang sẽ báo và chỉ giữ biểu tượng Desktop.
- **Linux** tạo mục trong menu ứng dụng; trên GNOME còn ghim vào dock. Dock nhận đúng cửa sổ khi chạy X11; Wayland chưa thử.
- **macOS** chưa hỗ trợ biểu tượng; hãy nhờ agent mở.

### Khay hệ thống

Bật khay thì có một tiến trình nhỏ luôn chạy và tự chạy lại khi đăng nhập (`~/.config/autostart/ba-control-panel-tray.desktop`, trên Windows là thư mục Startup). Máy chủ của bảng vẫn chỉ chạy khi bạn bấm mở. Tắt công tắc thì mục tự chạy bị gỡ và khay thoát sau vài giây; **Thoát** trong menu chỉ tắt tới lần đăng nhập sau. Khay tự chạy mà lỗi thì chỉ ghi vào `panel.log`, không mở trang lỗi.

Linux cần thư viện AppIndicator của hệ điều hành, có sẵn trên Ubuntu; máy thiếu thì công tắc bị khóa. Khay chạy bản đã nạp lúc khởi động, nên sau khi cập nhật bộ cài hãy tắt rồi bật lại hoặc đăng nhập lại.

Tạo biểu tượng khi chạy thẳng từ bản tải về thì biểu tượng dùng thư mục đó cho tới khi một agent được cài bảng điều khiển.

Khi mở từ biểu tượng mà lỗi, trình duyệt hiện trang giải thích và chi tiết nằm trong `~/.ai-os/panel/panel.log`. Biểu tượng bỏ qua bản cài thiếu file và dùng bản đủ của agent khác. Gỡ bộ cài không tự gỡ biểu tượng: chạy `launcher remove` hoặc bấm **Gỡ biểu tượng** trước.

### Kiểm thử

```sh
python3 -B -m unittest tests.test_control_panel
```

Phần Windows được kiểm thử bằng hàm giả lập. Giao diện đã chạy đủ luồng trên Chrome và Firefox 161 ở Linux. Dock và khay đã thử trên Ubuntu 24.04 (GNOME, X11). Trên máy này, link ứng dụng Claude và `agy` trong terminal đã mở thật; link Codex mới đối chiếu với tài liệu. Shortcut, khay và mở agent trên Windows, Wayland và toàn bộ phần macOS chưa được thử.

# habit-to-skill

License: MIT. Gói tùy chọn: khi bạn hỏi "tôi hay làm lặp lại việc gì?", agent đọc lịch sử
Claude Code của chính bạn (sau khi bạn đồng ý), tìm việc lặp lại đủ số ngày và đề nghị biến thành
skill. Skill được thử trên một ví dụ cũ trước khi cài. Gói chỉ chạy khi bạn yêu cầu: không hook,
không lịch chạy, không học văn phong.

## Bật gói

Gói có `default_enabled: false`. `setup.py sync` chép cả gói vào `~/.claude/ba-ai-os/packs/habit-to-skill/`
nhưng không đưa `SKILL.md` của pack vào `~/.claude/skills/`, nên cần khai thêm skill riêng một lần:

1. Chép `packs/tools/habit-to-skill/SKILL.md` thành `local/skills/ba-habit-to-skill/SKILL.md`.
2. Trong `local/profile.toml`, thêm `"habit-to-skill"` vào `enabled_packs` và `"ba-habit-to-skill"`
   vào `local_skills`.
3. Chạy `python3 -B setup.py sync`.

Khi cập nhật bộ kit, chép lại `SKILL.md` rồi sync. Lúc sync, engine in cảnh báo hạ gói xuống chỉ đọc
vì gói khai `requires_write_guard` mà không có hook. CLI vẫn chỉ ghi khi bạn đồng ý trong phiên chat.

## Lệnh

`python3 -B packs/tools/habit-to-skill/habit_scan.py LỆNH` (Python 3.11 trở lên, chỉ dùng stdlib).
Kết quả là JSON trên stdout, lỗi tiếng Việt trên stderr, mã thoát khác 0 khi lỗi. `--home` thay thư
mục home khi kiểm thử. Khi không có `--home`, biến `CLAUDE_CONFIG_DIR` (nếu có) được dùng làm thư mục
Claude.

| Lệnh | Việc làm |
|---|---|
| `consent status\|on\|off [--purge]` | Xem, bật, tắt đồng ý. `--purge` xóa trạng thái, không xóa skill |
| `preview [--days 30] [--exclude MẪU…]` | Chỉ trả số đếm, chạy được trước khi đồng ý |
| `extract [--days] [--exclude] [--to-file]` | Danh sách câu bạn gõ, đã che bí mật, tối đa 200 KB |
| `count --scan ID --groups FILE` | Đếm ngày theo giờ địa phương cho từng nhóm ID |
| `samples --scan ID --ids … [--to-file]` | Hội thoại quanh từng ID, tối đa 30 KB mỗi mẫu |
| `decide --name TÊN --answer build\|later\|never` | Nhớ câu trả lời; `later` ẩn 30 ngày |
| `install --draft THƯ_MỤC --name TÊN [--runtime all] [--replace]` | Cài skill đã được duyệt cho các agent |
| `install --name TÊN [--runtime all]` | Chép bản đã duyệt sang agent còn thiếu |
| `cleanup --scan ID` | Xóa thư mục tạm của lần quét |

Cách đếm: `repeat_days` = số ngày (giờ địa phương) khác nhau có yêu cầu mới, trừ 1. Đề xuất khi
`repeat_days >= 3`, tức từ ngày thứ tư. Câu nối tiếp (`continues`) không tính. Cửa sổ 30 ngày lịch,
tính cả hôm nay.

### Cài cho nhiều agent

`--runtime` nhận `all` (mặc định), `claude-code`, `codex` hoặc `antigravity`. `all` gồm Claude Code và
các agent có thư mục cấu hình trên máy (`~/.codex`, `~/.gemini`); agent vắng mặt nằm ở `not_installed`.
Cài agent mới sau này thì chạy lại `install --name TÊN`.

- Agent đã cài luôn được cập nhật cùng lúc, kể cả khi `--runtime` chỉ nêu một agent, nên các bản không lệch nhau.
- Lệnh từ chối và không ghi gì khi một agent đã có skill trùng tên, hoặc bản gốc hay một bản cài đã bị sửa.
  Với Codex, lệnh xét cả `~/.codex/skills`.
- Lỗi ghi giữa chừng thì mọi nơi được trả về như trước.

### Danh sách câu của `extract`

Câu được nhóm theo ngày, phiên và dự án, cũ trước, mỗi câu một dòng (xuống dòng trong câu thành dấu cách):

```text
## 2026-12-24 a1b2c3d4 du-an-mau
p00001 10:24 tổng hợp số liệu tuần này
```

`--to-file` ghi danh sách vào `prompts.txt` trong thư mục quét, stdout chỉ còn metadata và đường dẫn.
Không có cờ này thì danh sách là chuỗi trong trường `prompts`.

Loại khỏi danh sách và đếm theo lý do trong `health.excluded_records`: câu không do bạn gõ (meta, agent,
lệnh shell `<bash-…>`, ngữ cảnh chuyển giữa các phiên, `side-sessions-event`), câu lặp nguyên văn trong
cùng ngày (giữ câu đầu), và câu chỉ để xác nhận thuộc một danh sách đóng (`ok`, `làm đi`, `duyệt`,
`tiếp đi`, `handoff`…). `samples` vẫn giữ câu xác nhận vì đó là dấu hiệu bạn đã nhận kết quả.
Thẻ `<pasted_content>` được bỏ; trong danh sách, lời của bạn được đưa lên trước phần dán.

Khi danh sách vượt 200 KB, mỗi câu được cắt ngắn dần: 280, 200, 140, rồi 100 ký tự (`text_limit`).
Chỉ khi ở 100 vẫn vượt thì mới bỏ câu cũ nhất của ngày đông nhất, luôn chừa ít nhất một câu mỗi ngày;
số câu bị bỏ nằm ở `truncated`.

`--exclude` khớp đường dẫn thư mục dự án, không phân biệt hoa thường; có `*`, `?`, `[` thì hiểu là
wildcard. Mẫu không được lưu lại cho lần quét sau.

## File trạng thái

| Đường dẫn | Nội dung |
|---|---|
| `~/.ai-os/habit-to-skill/state.json` | Đồng ý và câu trả lời (tên đã chuẩn hóa, ngày); quyền 0600 |
| `~/.ai-os/user-skills/<tên>/` | Bản gốc skill của bạn; bộ kit và `setup.py sync` không quản lý |
| `~/.ai-os/user-skills/.installed/<tên>.json` | Agent đã cài và hash các file, để biết bạn có sửa sau đó không |
| `~/.ai-os/user-skills/.versions/<tên>/` | Bản cũ giữ lại khi `--replace` |
| `~/.claude/skills/<tên>/` | Bản Claude Code đang dùng |
| `~/.agents/skills/<tên>/` | Bản Codex đang dùng |
| `~/.gemini/config/skills/<tên>/` | Bản Antigravity đang dùng |
| `<thư mục tạm>/ba-habit-scan-<id>/` | Bảng ID tới vị trí, file nhóm, nháp; quyền 0700 |

## Riêng tư

- Đọc lịch sử chỉ sau `consent on`. `preview` đọc file trên máy nhưng chỉ trả số đếm.
- Nội dung `extract` và `samples` được gửi tới nhà cung cấp mô hình của agent đang chạy.
- Che private key, token, mật khẩu dạng `khóa: giá trị`, e-mail, số điện thoại, chuỗi dài, query string
  của URL và tên thư mục người dùng. Che theo mẫu nên có thể sót: tên người, tên khách hàng và bí mật
  viết thành câu không được che. Dùng `--exclude` cho dự án nhạy cảm.
- Thư mục tạm bị xóa bởi `cleanup`; phần còn sót quá một ngày bị xóa ở lần `extract` sau.
- Claude Code tự ghi phiên đang chạy vào lịch sử của nó, gồm cả nội dung agent vừa đọc. Gói này không
  xóa lịch sử đó.
- Trên Windows, quyền 0600 và 0700 không có tác dụng tương đương; file dựa vào quyền của thư mục người
  dùng.

## Kiểm thử

```sh
python3 -B -m unittest tests.test_habit_to_skill
```

Test dùng lịch sử giả lập trong thư mục tạm, không đọc lịch sử thật.

## Giới hạn

- Chỉ đọc lịch sử Claude Code và chỉ chạy trong Claude Code; skill tạo ra thì dùng được ở cả ba agent.
  Adapter Codex và Antigravity không khai công cụ nào.
- Định dạng lịch sử của Claude Code không có cam kết ổn định. Xem `health`: `readable`, `empty`,
  `unrecognised` theo từng dự án.
- Câu có chữ `task packet`, `AG_ROLE` hoặc `──── From` bị coi là câu do agent gửi, kể cả khi bạn tự gõ.
- Chủ đề của một mẫu kết thúc ở việc mới kế tiếp trong `count`, khoảng nghỉ trên 4 giờ hoặc 30 lượt.
  Đây là phỏng đoán; câu hỏi khác xen giữa có thể lọt vào mẫu.
- `files` chỉ gồm file ghi bằng `Write` và `Edit`; file tạo bằng lệnh shell không được liệt kê.
  `changed_since` dựa vào giờ sửa file, không so nội dung.
- Ở `text_limit` thấp, việc gom nhóm dựa trên ít chữ hơn nên kém chắc hơn.
- Gom nhóm do mô hình làm nên hai lần quét có thể đặt tên khác nhau cho cùng một việc; `never` và
  `later` khớp theo tên.
- `install` từ chối tên bắt đầu bằng `ba-`.

# habit-to-skill

License: MIT. Gói tùy chọn: khi bạn hỏi "tôi hay làm lặp lại việc gì?", agent đọc lịch sử
của đúng agent đang chạy (sau khi bạn đồng ý), tìm việc lặp lại đủ số ngày và đề nghị biến thành
skill. Skill được thử trên một ví dụ cũ trước khi cài. Gói chỉ chạy khi bạn yêu cầu: không hook,
không lịch chạy, không học văn phong.

## Bật gói

Gói có `default_enabled: false`. Cả ba agent cần bật gói và khai skill riêng một lần:

| Agent | Thư mục gói sau sync | Thư mục skill |
|---|---|---|
| Claude Code | `~/.claude/ba-ai-os/packs/habit-to-skill/` | `~/.claude/skills/` |
| Codex | `~/.codex/ba-ai-os/packs/habit-to-skill/` | `~/.agents/skills/` |
| Antigravity | `~/.gemini/ba-ai-os/packs/habit-to-skill/` | `~/.gemini/config/skills/` |

1. Chép `packs/tools/habit-to-skill/SKILL.md` thành `local/skills/ba-habit-to-skill/SKILL.md`.
2. Trong `local/profile.toml`, thêm `"habit-to-skill"` vào `enabled_packs` và `"ba-habit-to-skill"`
   vào `local_skills`.
3. Đặt `runtime` trong profile thành `claude-code`, `codex` hoặc `antigravity`, rồi chạy
   `python3 -B setup.py sync`. Với profile nhiều agent, làm cùng các bước cho từng agent.
4. Bản overlay skill giữ đường dẫn nguồn: khi chạy, chọn đường dẫn `H` của agent hiện tại
   theo bảng trên và danh sách đường dẫn riêng từng agent trong SKILL.md. Chỉ dùng đường dẫn
   của agent hiện tại; overlay được chép nguyên trạng, không tự viết lại đường dẫn.

Khi cập nhật bộ kit, chép lại `SKILL.md` rồi sync. Lúc sync, engine in cảnh báo hạ gói xuống chỉ đọc
vì gói khai `requires_write_guard` mà không có hook. CLI vẫn chỉ ghi khi bạn đồng ý trong phiên chat.

## Lệnh

`python3 -B packs/tools/habit-to-skill/habit_scan.py --agent codex LỆNH` (Python 3.11 trở lên, chỉ dùng stdlib).
Kết quả là JSON trên stdout, lỗi tiếng Việt trên stderr, mã thoát khác 0 khi lỗi. `--home` thay thư
mục home khi kiểm thử, bỏ qua biến thay thư mục lịch sử. Khi cài dưới
`.claude/ba-ai-os/packs/`, `.codex/ba-ai-os/packs/` hoặc `.gemini/ba-ai-os/packs/`, vị trí cài
quyết định agent; `--agent` trái vị trí cài bị từ chối. Chạy từ checkout cần `--agent` cho
mọi lệnh đọc lịch sử, đồng ý hoặc quyết định (kể cả `preview`, `count`, `samples`, `cleanup`).
Không có chế độ đọc nhiều lịch sử trong một lần.

| Agent | Lịch sử khi không có `--home` | Đồng ý và quyết định |
|---|---|---|
| Claude Code | `~/.claude/projects/*/*.jsonl`; `CLAUDE_CONFIG_DIR` thay `~/.claude` | `~/.ai-os/habit-to-skill/claude-code/state.json` |
| Codex | `~/.codex/sessions/**/*.jsonl` và `archived_sessions`; `CODEX_HOME` thay `~/.codex` | `~/.ai-os/habit-to-skill/codex/state.json` |
| Antigravity | `~/.gemini/{antigravity,antigravity-cli,antigravity-ide}/brain/*/.system_generated/logs/`; thêm `$GEMINI_HOME/brain/` và các phiên Orca | `~/.ai-os/habit-to-skill/antigravity/state.json` |

Các phiên Orca ở `~/.config/orca/agy-sessions/*/brain/`; khi không có `--home`, thêm
`$ORCA_USER_DATA_PATH/agy-sessions/*/brain/` và `$APPDATA/orca/agy-sessions/*/brain/` nếu có.
Không đọc `antigravity-backup`. Cùng ID hội thoại chỉ chọn một bản: ưu tiên
`transcript_full.jsonl`, rồi bản mới nhất; chỉ dùng `transcript.jsonl` nếu không có bản full.
Nếu bản dự phòng báo `truncated_fields`, prompt và mẫu được đánh dấu có thể không đầy đủ.

Kiểm tra chéo môi trường dùng `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT` (Claude Code),
`CODEX_THREAD_ID`, `CODEX_INTERNAL_ORIGINATOR_OVERRIDE` (Codex),
`ANTIGRAVITY_CONVERSATION_ID`, `GEMINI_HOME` (Antigravity, theo T-000/ctx_check.py).
Nếu có dấu hiệu agent mà thiếu dấu hiệu của agent đã chọn, lệnh từ chối. Khi có dấu hiệu của
agent khác, kể cả khi agent đã chọn cũng có dấu hiệu, lệnh từ chối vì có thể là phiên lồng nhau
và yêu cầu chạy trong phiên trực tiếp của agent. `GEMINI_HOME` có thể là cấu hình thường trực:
biến này hỗ trợ nhận diện Antigravity nhưng không tính là dấu hiệu agent khác để chặn phiên lồng nhau.
Không có dấu hiệu nào thì vị trí cài hoặc `--agent` quyết định như trên. Kiểm tra này chạy trước
khi mở lịch sử hay trạng thái cho mọi lệnh, gồm đồng ý và quyết định.

Trên Codex, sandbox cần cho phép đọc lịch sử Codex và ghi `~/.ai-os/` cùng thư mục tạm.
Lệnh `install` còn cần quyền ghi các thư mục skill đích được chọn; script không tự vượt sandbox.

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
| `~/.ai-os/habit-to-skill/<agent>/state.json` | Đồng ý và câu trả lời riêng theo agent; schema 2, quyền 0600 |
| `~/.ai-os/user-skills/<tên>/` | Bản gốc skill của bạn; bộ kit và `setup.py sync` không quản lý |
| `~/.ai-os/user-skills/.installed/<tên>.json` | Agent đã cài và hash các file, để biết bạn có sửa sau đó không |
| `~/.ai-os/user-skills/.versions/<tên>/` | Bản cũ giữ lại khi `--replace` |
| `~/.claude/skills/<tên>/` | Bản Claude Code đang dùng |
| `~/.agents/skills/<tên>/` | Bản Codex đang dùng |
| `~/.gemini/config/skills/<tên>/` | Bản Antigravity đang dùng |
| `<thư mục tạm>/ba-habit-scan-<id>/` | Bảng ID tới vị trí, file nhóm, nháp; quyền 0700 |

Schema 1 ở `~/.ai-os/habit-to-skill/state.json` chỉ thuộc Claude Code: lần đọc trạng thái Claude
đầu tiên chuyển sang schema 2 và giữ nguyên câu trả lời. Codex và Antigravity không đọc file này.
`consent off --purge` chỉ xóa trạng thái và scan của agent đang chọn; giữ dữ liệu agent khác.
Scan có dấu agent, `count` và `samples` từ chối scan của agent khác.

## Riêng tư

- Đọc lịch sử chỉ sau `consent on`. `preview` đọc file trên máy nhưng chỉ trả số đếm.
- Nội dung `extract` và `samples` chỉ được gửi tới nhà cung cấp mô hình của chính agent đang chạy.
  Mỗi agent mặc định tắt, cần đồng ý riêng. Không chuyển dữ liệu lịch sử giữa các nhà cung cấp.
- Che private key, token, mật khẩu dạng `khóa: giá trị`, e-mail, số điện thoại, chuỗi dài, query string
  của URL và tên thư mục người dùng. Che theo mẫu nên có thể sót: tên người, tên khách hàng và bí mật
  viết thành câu không được che. Dùng `--exclude` cho dự án nhạy cảm.
- Thư mục tạm bị xóa bởi `cleanup`; phần còn sót quá một ngày của cùng agent và home bị xóa ở lần `extract` sau.
- Agent có thể tự ghi phiên đang chạy vào lịch sử của nó, gồm cả nội dung agent vừa đọc. Gói này không
  xóa lịch sử đó.
- Trên Windows, quyền 0600 và 0700 không có tác dụng tương đương; file dựa vào quyền của thư mục người
  dùng.

## Kiểm thử

```sh
python3 -B -m unittest tests.test_habit_to_skill tests.test_habit_history
```

Test dùng lịch sử giả lập trong thư mục tạm, không đọc lịch sử thật.

## Giới hạn

- Codex ghép bản `response_item` với `event_msg.user_message` để không đếm hai lần; bỏ injected context,
  instructions, phiên `codex exec`, subagent và compaction, có đếm lý do loại.
  `response_item.additional_tools` và `configuration_update` là metadata đã biết, không phải prompt.
  `response_item.agent_message` có thể chép lời người dùng qua agent/tool: bỏ và đếm dưới
  `agent_message` vì không phải lượt gõ trực tiếp. `response_item.compaction` cũng bị bỏ và đếm
  dưới `compaction`; phần mã hóa không được giải mã hay khôi phục thành prompt.
- Antigravity lấy riêng nội dung `USER_REQUEST`, bỏ các khối bọc khác; câu không có wrapper vẫn qua
  bộ lọc chung. Transcript không có thư mục dự án, nên nhãn luôn là `unknown`.
- Antigravity không có trường phân biệt dispatcher với người gõ. Chỉ lọc văn bản theo dấu hiệu hiện có;
  `health.warnings` luôn nêu giới hạn này. Prompt dispatcher thiếu dấu hiệu vẫn có thể lọt vào.
- Với Antigravity, `--exclude` so mẫu với mọi đường dẫn trong đối số tool của cả hội thoại,
  đồng thời bỏ hội thoại không tìm thấy đường dẫn (`excluded_no_path`). `preview` nêu giới hạn này.
  Đường dẫn được nhận dạng từ chuỗi đối số; lệnh sinh đường dẫn động có thể không xác định được.
- Định dạng lịch sử của cả ba agent không có cam kết ổn định. Xem `health`: `readable`, `empty`,
  `unrecognised` theo từng dự án.
- Câu có chữ `task packet`, `AG_ROLE` hoặc `──── From` bị coi là câu do agent gửi, kể cả khi bạn tự gõ.
- Chủ đề của một mẫu kết thúc ở việc mới kế tiếp trong `count`, khoảng nghỉ trên 4 giờ hoặc 30 lượt.
  Đây là phỏng đoán; câu hỏi khác xen giữa có thể lọt vào mẫu.
- `files` gồm `Write`/`Edit` (Claude Code), `write_file`/`edit_file` và `apply_patch` (Codex),
  `write_file`/`edit_file` (Antigravity); file tạo bằng lệnh shell không được liệt kê.
  `changed_since` dựa vào giờ sửa file, không so nội dung.
- Ở `text_limit` thấp, việc gom nhóm dựa trên ít chữ hơn nên kém chắc hơn.
- Gom nhóm do mô hình làm nên hai lần quét có thể đặt tên khác nhau cho cùng một việc; `never` và
  `later` khớp theo tên.
- `install` từ chối tên bắt đầu bằng `ba-`.

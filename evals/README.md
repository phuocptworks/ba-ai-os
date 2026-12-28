# Routing và Spec-Lock evals

Hai harness dùng Python 3.11+ stdlib, không cần thư viện bên ngoài. Kiểm tra offline
không gọi Claude hoặc mạng; live routing chỉ chạy khi truyền `--live`.

### RC4 · Phạm vi đo

Từ v1.2.0-rc4, CLI thêm cùng một chỉ thị hệ thống cho mọi câu để chỉ đo bước
chọn skill. Model gọi Skill ngay khi khớp hoặc trả NONE nếu không khớp.
Không truyền nhãn, lý do hay ví dụ từ dataset. Đây là phép đo có hướng dẫn
routing, khác với việc quan sát tự chọn skill khi thực hiện công việc bình thường.
Đo lại cả hai tập bằng cùng phiên bản trước khi xét phát hành. Không gộp với RC3.

Nếu assistant yêu cầu bất kỳ công cụ nào khác trong lượt đang chấm, kể cả
cùng khối với Skill, parser trả INVALID với mã unexpected_tool ngay khi nhận
tool_use. Không chờ tool_result, không mở thêm quyền và không tính là negative.
Ngưỡng và điều kiện dừng giữ nguyên.

### Dataset và parser routing

`routing_prompts.json` có dev 82 (ít nhất 6 positive mỗi skill, 19 negative) và held_out 68
(ít nhất 5 positive mỗi skill, 16 negative). Giữ held_out độc lập khi chỉnh mô tả routing.
ID và prompt phải duy nhất giữa các split. Validator lấy skill từ CORE_SKILLS,
chấp nhận mở rộng dataset nếu vẫn đạt số positive tối thiểu và có negative.

`parse_stream` kiểm init với đủ core skills, cho phép các built-in skill trong
allowlist, yêu cầu model/apiKeySource và từ chối skill ngoài danh sách. Nó lấy
Skill tool_use đầu tiên qua skill/command; assistant có text mà không gọi tool
là negative. Auth/error/timeout/stream sai là INVALID. Live kiểm model init khớp
model ID yêu cầu; dùng ID đầy đủ, không dùng alias nếu CLI trả ID khác.

```sh
python3 -B evals/routing_eval.py --offline-check
python3 -B -m unittest tests.test_routing_eval -v
python3 -B evals/routing_eval.py --live --split dev --model MODEL_ID --repeats 2 --pilot 5 --isolation oauth-env --max-budget-usd 1 --workers 1 --out local/eval-reports/pilot.json
```

`--repeats` (alias `--runs`) hỗ trợ 2 hoặc 3 lần; gate yêu cầu ít nhất 2 và đủ
mọi ID theo số lần lặp. Gate tính từ split thực tế: overall ≥90%, từng skill ≥80%,
negative false-positive ≤10%, INVALID=0. Pilot hoặc batch thiếu không đạt gate;
runner dừng theo nhóm đầu có INVALID. Budget chia cho tổng trial dự kiến.

HOME/config/project được dựng tạm; không đọc/copy profile thật ở oauth-env và
project-sources. Preflight auth phải thành công trong chính môi trường trial.
`host-auth-project` dùng auth/settings của host, chỉ chọn khi đã cho phép rõ việc đó;
mode này không truyền cap CLI, nên budget là kế hoạch, không phải giới hạn cưỡng chế.
Runner chỉ mở tool Skill, terminate ở boundary đầu, không bật Read/Bash/MCP.
Report chỉ ghi metrics, IDs, labels và lỗi đã phân loại; không ghi prompt/transcript,
credential hay stderr. Offline/mock không đo độ chính xác routing model thật.

### Spec-Lock

`spec_lock.py` gom clause nhiều dòng theo REQ/AC ID ở đầu dòng (có thể dùng bullet
hoặc Markdown heading); heading khác kết thúc clause. So sánh multiset token trong từng ID: nghĩa vụ/cấm, toán
tử, số và đơn vị, ID tham chiếu, field/enum trong backtick. Nó phát hiện từ làm mềm
mới và thay đổi tập ID. Golden gồm polish hợp lệ và các mutation sai bắt buộc.

```sh
python3 evals/spec_lock.py --self-check
python3 evals/spec_lock.py --source source.md --polished polished.md
python3 -m unittest tests.test_spec_lock -v
```

Đây là kiểm token xác định, không chứng minh toàn bộ câu có cùng nghĩa. Thay đổi
ngữ nghĩa ngoài token bị khóa vẫn cần người đọc duyệt; văn bản không có ID hợp lệ
hoặc trùng ID bị từ chối thay vì tự ghép clause.

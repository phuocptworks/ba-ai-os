# Routing và Spec-Lock evals

Hai harness dùng Python 3.11+ stdlib, không cần thư viện bên ngoài. Kiểm tra offline
không gọi Claude hoặc mạng; live routing chỉ chạy khi truyền `--live`.

### Dataset và parser routing

`routing_prompts.json` có hai split riêng: dev 40 (6 positive mỗi skill và 10
negative), held_out 20 (3 positive mỗi skill và 5 negative). ID là duy nhất giữa
hai split. Chỉ dùng dev khi điều chỉnh mô tả; giữ held_out cho lần đánh giá độc lập.

`parse_stream` là hàm thuần đọc stream-json JSONL, yêu cầu system/init có đúng năm
core skill và model/apiKeySource. Nó lấy lần gọi Skill đầu tiên qua `skill` hoặc
`command`; assistant đầu tiên không gọi tool là nhãn negative. Lỗi auth, is_error,
stream sai, timeout, lỗi thực thi và exit lỗi không có result hợp lệ là INVALID, không phải Pass.
Metadata init chỉ tồn tại trong bộ nhớ; report không ghi metadata hay transcript.

```sh
python3 evals/routing_eval.py --offline-check
python3 -m unittest tests.test_routing_eval -v
python3 evals/routing_eval.py --live --split dev --model MODEL_ID --runs 3 --pilot 5 --isolation oauth-env --max-budget-usd 1 --workers 1 --out local/eval-reports/pilot.json
```

Live dựng HOME/config và sample-project trong thư mục tạm ngoài cwd repository;
`oauth-env` cài skill vào HOME tạm, còn `project-sources` cài vào project tạm và
chỉ bật project settings. Không đọc/copy profile thật. Cả hai cần credential đã
cấp qua biến môi trường (OAuth token hoặc API key); OAuth lưu riêng trong profile
thật không được mang vào. Preflight `claude auth status --json` trong đúng môi
trường phải trả loggedIn=true trước mỗi trial. Không ghi credential vào report.

Runner chỉ mở tool Skill, giới hạn một lượt, dùng subprocess timeout và terminate
ngay khi thấy Skill tool_use hoặc assistant không có tool. Nó không dùng plan mode.
Budget tổng được chia đều cho số trial dự kiến và truyền cap vào từng lời gọi CLI;
workers 1..4 chạy theo nhóm. Batch dừng khi tỷ lệ INVALID tích lũy lớn hơn 5%.
Report chỉ có metrics, ID, expected/predicted labels và INVALID counts; nhãn skill
lạ được rút về UNRECOGNIZED để không echo nội dung tùy ý từ CLI.

Gate dev yêu cầu 120 trial: tổng >=108 đúng, mỗi skill >=15/18, negative false
positive <=6/30 và mặc định INVALID=0. Helper cho phép tối đa 5% INVALID khi được
bật rõ `allow_invalid=True`, đồng thời ghi chính sách này trong metrics. Live mặc
định dùng chính sách 0; pilot hoặc batch thiếu số lượng không đạt gate dev 120.
Không coi kết quả mock/offline là bằng chứng về độ chính xác routing live. CLI
flags/auth schema cần được Coordinator xác minh với phiên bản Claude Code thực tế.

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

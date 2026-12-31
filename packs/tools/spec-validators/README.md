# Spec validators — JSON và prototype offline

Pack MIT/original `1.1.0`, chỉ Python 3.11+ stdlib. CLI kiểm OpenAPI JSON,
trích xuất Field Mapping, lint Mermaid, đối chiếu sơ đồ quy trình với yêu cầu
và dựng HTML prototype không có CDN.

### CLI

```sh
python3 -B packs/tools/spec-validators/spec_validators.py validate-openapi api.json
python3 -B packs/tools/spec-validators/spec_validators.py extract-field-map api.json --output field-map.json
python3 -B packs/tools/spec-validators/spec_validators.py validate-mermaid diagram.mmd
python3 -B packs/tools/spec-validators/spec_validators.py check-diagram --input flow.md --requirements flow.json --source approved.md
python3 -B packs/tools/spec-validators/spec_validators.py check-trace --index sample-project/spec-index.json
python3 -B packs/tools/spec-validators/spec_validators.py diagram-html --input design.md --output diagram.html
python3 -B packs/tools/spec-validators/spec_validators.py build-wireframe --input wireframe.json --output wireframe.html
```

Stdout là JSON UTF-8; exit `1` cho `findings`/`invalid`/`error`, `0` cho kết quả
thành công (`ok`/`valid`) hoặc `unsupported` có giải thích. HTML hỗ trợ `--force`; mặc định không ghi đè.
Field-map output cũng từ chối ghi đè và không có `--force`: dùng đường dẫn mới.
Ghi qua tempfile cùng filesystem rồi `os.replace`; không phát sinh bytecode khi
chạy entry point, kể cả không dùng `-B`.

### Bản gốc và truy vết (`check-trace`)

Lớp mỏng chạy offline, chỉ đọc, Python 3.11+ stdlib; không cần Spec Kit/OpenSpec.
Dùng đầy đủ cho SRS/BRD và CR; tính năng lớn dùng spec ngắn đã duyệt; bỏ qua cho
sửa nhỏ, tin nhắn, biên bản và báo cáo tuần. CR đã duyệt cập nhật tài liệu gốc
và chỉ mục trước API/UI/test. Trạng thái được duyệt gắn từng rule/AC.

Ba entry point cho cùng checker:

```sh
python3 -B setup.py check-trace --index sample-project/spec-index.json
python3 -B packs/tools/spec-validators/spec_validators.py check-trace --index spec-index.json --trace trace.json
python3 -B packs/tools/spec-validators/trace_checker.py --index spec-index.json
```

Chỉ mục JSON UTF-8 (chấp nhận BOM), `schema_version: 1`, `documents` không rỗng.
Mỗi tài liệu có `id`, `path` tương đối với thư mục index (dấu `/`), `version`
dạng chuỗi, `sha256` tùy chọn, `sections` tùy chọn và `rules`.
Giữ file Word/Excel/Markdown/HTML đang dùng làm bản gốc theo từng tài liệu;
checker không chuyển đổi hoặc đọc nội dung Office/HTML, chỉ hash byte khi khai báo.
Mỗi rule/AC có `id` duy nhất toàn chỉ mục, `status` bắt buộc là `approved`,
`draft`, `open` hoặc `deprecated`, `section` tùy chọn dẫn một mục trong `sections`.
Thiếu status không được suy ra là approved. Ví dụ tổng hợp:

```json
{
  "schema_version": 1,
  "documents": [{
    "id": "SRS", "path": "spec.docx", "version": "2.0", "sections": ["3.1"],
    "rules": [{"id": "BR-01", "status": "approved", "section": "3.1"}]
  }],
  "testcases": [{
    "id": "TC-01", "content": "Chọn khung giờ hợp lệ", "rule_ids": ["BR-01"],
    "spec_refs": [{"document_id": "SRS", "version": "2.0", "section": "3.1"}]
  }],
  "artifacts": [{"id": "UI-01", "kind": "ui", "rule_ids": ["BR-01"]}],
  "observations": [{
    "rule_id": "BR-01", "environment": "local-demo", "date": "2026-12-01",
    "observed_result": "Từ chối giờ hợp lệ", "matches_spec": false,
    "decision": "undecided"
  }]
}
```

`testcases`, `artifacts`, `observations` là danh sách tùy chọn. `--trace` nhận
JSON chứa ba danh sách đó và nối với bản ghi trong index, không ghi đè theo ID
để vẫn phát hiện testcase dùng lại. Testcase cần `id`, `content` dạng chuỗi
(gộp preconditions/steps/data/expected vào đây khi xuất từ bảng). `rule_ids`
là danh sách mã; thiếu hoặc rỗng báo `missing_rule_id` (**chưa ghi mã**), độc lập
với `missing_coverage` trên các rule approved chưa có testcase dẫn chiếu.
Liên kết không chứng minh testcase đã chạy hoặc đã Pass.

Artifact có `id`, `kind` (`api`/`ui`/`other`), `rule_ids` và `spec_refs` tùy chọn.
Cả testcase/artifact/observation nhận `spec_refs`: `document_id`, `version`,
`section` tùy chọn. Mã rule, tài liệu hoặc mục spec/HLS không tồn tại báo
`unknown_ref`. `sections` là danh mục do người dùng khai báo, không phải kết quả
checker tự phân tích mục trong tài liệu. Chỉ mục cần cập nhật cùng tài liệu gốc.

| Finding | Ý nghĩa |
| --- | --- |
| `duplicate_id` | ID testcase lặp, kể cả nội dung giống nhau. |
| `reused_id_changed_content` | Cùng ID nhưng `content` khác bản đầu sau `strip()` hai đầu; vẫn phân biệt khoảng trắng nội bộ và không so mờ. |
| `stale_version` | Phiên bản dẫn chiếu khác bản gốc; đối chiếu chính xác nhãn, không đoán thứ tự phiên bản tùy ý. |
| `hash_drift` | Byte tài liệu khác SHA-256 đã ghi. |
| `observed_divergence` | Kết quả quan sát lệch spec; giữ bằng chứng và quyết định. |

Observation cần `rule_id`, `environment`, ngày ISO `YYYY-MM-DD`,
`observed_result`, `matches_spec` boolean; `id` và `decision` tùy chọn.
Khi lệch, `decision` mặc định `undecided`, `requires_decision: true`; người có
thẩm quyền phân loại `system_bug` hoặc `spec_stale` sau khi xem bằng chứng.
Finding vẫn hiện sau khi phân loại, với `requires_decision: false`.
Không tự coi spec đúng tuyệt đối, không gọi API, không dùng observation thay testcase.

Receipt có `findings`, `rules_by_status`, `summary`, `not_checked`. Rule draft,
open, deprecated được liệt kê riêng, không bắt đủ coverage. Thiếu hash ghi rõ
trong `not_checked`. Exit `0` chỉ cho `ok`; `1` cho `findings`, `invalid`, `error`;
lỗi cú pháp tham số dùng exit `2` của argparse. JSON sai schema/khóa trùng bị từ chối.
JSON tối đa 1 MiB; hash đọc từng khối 64 KiB, tối đa 50 MiB/tài liệu.
Đường dẫn tuyệt đối, `..`, backslash/drive Windows và symlink thoát thư mục index
bị từ chối. Đặt index tại gốc dự án để các tài liệu nằm trong cùng phạm vi.
Không kiểm chứng nội dung quy tắc, tính đầy đủ index, ngày quan sát hay kết quả chạy thật.

File triển khai: `trace_checker.py`; CLI chung: `spec_validators.py`;
CLI checkout và bốn skill bindings: `core/engine.py`. Sync pack theo workflow
`setup.py sync` hiện có; không thêm dependency hoặc cài công cụ bên ngoài.

```sh
PYTHONPATH=. python3 -P -m unittest tests.test_trace_checker tests.test_diagram_checker
PYTHONPATH=. python3 -P -m unittest discover -s tests -p 'test_*.py'
```

### OpenAPI và Field Mapping

Chỉ nhận JSON. File `.yaml`/`.yml` hoặc nội dung không phải JSON trả `unsupported`
và yêu cầu convert YAML sang JSON trước. Hỗ trợ phiên bản `3.0.x`/`3.1.x`,
`info.title`, `info.version`, `paths` hoặc `webhooks` ở 3.1. Validator kiểm HTTP
methods, responses, path placeholders, `required=true` trên path parameter và
JSON Pointer nội bộ; chặn cycle và ref sâu hơn 16 bước. External `$ref` không
được tải, trả warning cùng trạng thái `unsupported`. Thiếu summary hoặc response
4xx/5xx chỉ cảnh báo. Đây là kiểm cấu trúc giới hạn, không phải toàn bộ OpenAPI
meta-schema hay kiểm hợp đồng HTTP runtime.

Field Mapping chỉ xuất khi validation hợp lệ. Mỗi dòng chứa `Endpoint`, `Method`,
`Direction`, `Status`, `Field`, `Type`, `Required`, `Constraints`, `UI Field`,
`DB Column`; hai cột cuối luôn `TBD`. Hỗ trợ parameters, requestBody, responses,
object properties, arrays và composition. Type không có dữ kiện là `unknown`;
không tự điền tên UI/DB. Output có `sheets`, `headers`, `rows`, dùng trực tiếp với
`office_docs.py write-xlsx`; tối đa 20.000 dòng field và schema sâu 16 cấp.

### Mermaid và Offline Diagram Preview

File Markdown được lấy tất cả fenced block `mermaid`; `.mmd` là một diagram.
Lint kiểm header hỗ trợ, block rỗng, dấu ngoặc/quote cân bằng và nhãn có ký tự đặc
biệt cần quote. Đây là lint tĩnh giới hạn, không phải Mermaid parser đầy đủ.

`diagram-html` luôn có nhãn **Offline Diagram Preview**, source đã escape,
kết quả lint và nút Copy. SVG native chỉ dành cho `flowchart TD/LR` hoặc `graph
TD/LR`, node ID đơn giản với nhãn `[]`, cạnh `-->`, tối đa 30 node/100 cạnh và
không có cycle/subgraph. Sequence, ER, state, diagram lớn hoặc cú pháp ngoài tập
hỗ trợ chỉ hiện source; không vẽ layout giả. Khi có SVG, nút Download SVG tạo file
ngay trong trình duyệt. Không dùng thư viện Mermaid hoặc script ngoài.

### Kiểm tra sơ đồ quy trình với yêu cầu (`check-diagram`)

Lệnh chỉ đọc, không ghi file. Hỗ trợ `flowchart`/`graph`,
`stateDiagram`/`stateDiagram-v2` và `sequenceDiagram` trong `.md`, `.mmd`,
`.docx`, `.html` và `.htm`; sơ đồ có dòng không hiểu hoặc loại khác bị đánh dấu
`unsupported` kèm vị trí gốc (không sinh findings cho sơ đồ đó).

Đầu vào văn bản (kể cả HTML), `--requirements` và `--source` giữ giới hạn 1 MiB,
mã hóa UTF-8 (chấp nhận BOM). DOCX có giới hạn riêng: tệp tối đa 50 MiB,
2.000 ZIP entry, `word/document.xml` giải nén tối đa 8 MiB; số byte XML được
kiểm tra từng khối 64 KiB trong khi đọc, độ sâu XML tối đa 64. Ảnh không được
giải nén. Từ chối ZIP hỏng, mã hóa, đường dẫn/symlink không an toàn, tên entry
trùng (kể cả NFC/khác hoa thường), DTD/ENTITY, XML sai mã hóa và `.doc` cũ.
Không tải mạng, thực thi script, theo relationship hoặc giải nén ra đĩa.

HTML lấy phần tử có token class `mermaid`, `language-mermaid`, `lang-mermaid`,
fence `mermaid` trong `pre` thường, và `pre.source` do `diagram-html` xuất.
`pre.source` ở trang khác chỉ được nhận trực tiếp khi dòng không trắng đầu tiên
là header Mermaid mà pack nhận diện; fence bên trong vẫn được nhận như `pre` thường.
Preview của pack được nhận diện bằng cả `title`, `h1` mang nội dung
`Offline Diagram Preview` và CSP đặc trưng do `diagram-html` xuất, nên vẫn giữ
nguồn sai header để báo `unsupported` và giữ số thứ tự.
`pre` bọc `code` chỉ tính một lần. Entity HTML được giải mã; thẻ `<br>` giữ
nguyên nghĩa ngắt nhãn Mermaid. Bỏ qua comment, `template`, script, style và
vùng đã chứa SVG render. `<!doctype html>` thông thường được chấp nhận.

DOCX đọc đoạn trong `word/document.xml` theo thứ tự tài liệu, kể cả trong bảng;
ghép text qua các run, giữ ngắt dòng, tab và non-breaking hyphen. Bỏ tracked
deletion/`moveFrom`, giữ insertion; `mc:AlternateContent` lấy nhánh đầu tiên
(`Choice` hoặc `Fallback`) để tránh đếm lặp. Tìm fence `mermaid` và nguồn không
fence có header Mermaid hoàn chỉnh ở đầu dòng; câu như “graph databases …”
không phải header. Riêng `graph`/`flowchart` không hướng và không có thân sơ đồ
(chỉ còn dòng trắng hoặc comment) không được tính là nguồn không fence; header
có hướng, header có thân và nguồn trong fence vẫn được giữ. Nếu sau header trống
là văn xuôi rồi lại có dòng giống Mermaid, sơ đồ vẫn được báo `unsupported` vì ranh giới mơ hồ.
Nguồn không fence kết thúc trước header mới, fence mới,
hoặc dòng văn xuôi không có cạnh/mũi tên Mermaid, khai báo node (ID liền
ngoặc mở) hay từ khóa của đúng loại sơ đồ. Dấu `:`, ngoặc, `;` và quote
trong văn xuôi không tự biến dòng đó thành Mermaid. ID đơn, nhóm node và
node gắn class hợp lệ của flowchart vẫn thuộc nguồn; mô tả `ID: …` thuộc
stateDiagram. Dòng có cạnh hoặc khai báo node hỏng vẫn được giữ để parser
trả `unsupported`. Văn bản trong quote nhiều dòng, note nhiều dòng hoặc `accDescr`
đang mở tiếp tục thuộc nguồn. Chỉ sequence/state có khối note nhiều dòng theo
cú pháp parser; ID `note` của flowchart không mở khối note. Dấu kết thúc
`end note` chấp nhận nhiều khoảng trắng hoặc tab và không phân biệt hoa thường;
dòng mở note của state có thể kèm một dấu `;` cuối hoặc comment `%%`.
Đoạn/dòng trắng không đóng nguồn. Nếu sau dòng
văn xuôi, trước header hoặc fence kế tiếp, còn dòng có cạnh, message, khai báo
`ID[…]`/`ID{…}`, từ khóa mở khối, hoặc một ID đã có trong sơ đồ kèm cú pháp
ngay sau nó, sơ đồ trả `unsupported` kèm số đoạn và cảnh báo ranh giới mơ hồ; không
sinh findings trên nguồn có khả năng bị cắt. Ô bảng một từ, số thứ tự,
`tenHam(x)` và `Menu → Báo cáo` ở phần sau tài liệu không bị tính. Khai báo rời
`ID(…)` với ID chưa từng xuất hiện cũng không được tính. Dùng fence để xác định chính xác phạm vi.

Dấu en/em dash, curly quote và glyph mũi tên ở mọi vị trí văn bản tự do được giữ
như văn bản: nhãn node/cạnh, tiêu đề subgraph, alias participant/actor, title,
nhãn khối sequence, message, note một/nhiều dòng, mô tả state và
`accTitle`/`accDescr`. Các biên này dùng cùng mẫu lệnh với parser của từng
loại sơ đồ. Bộ quét nhãn cạnh nội tuyến không vượt qua ngắt dòng ngoài quote.
Cặp `“…”` bao trọn vị trí delimiter nhãn được phục hồi thành
`"…"`; cặp ở khai báo `subgraph`/`state` rõ nghĩa cũng được phục hồi.
Inline comment `%%` sau khai báo không cản phục hồi và vẫn được giữ trong nguồn.
Nhãn chữ nhật bắt đầu bằng `/` hoặc `\` dùng cùng quy tắc nhận delimiter với parser,
kể cả khi một nhãn khác trong sơ đồ cần phục hồi curly quote.
`–>`/`—>` ở vị trí mũi tên flowchart/state được phục hồi thành `-->`;
sequence không tự phục hồi vì `->` và `-->` có nghĩa khác nhau.
Output `restorations` liệt kê từng lần sửa với `diagram`, `paragraph`,
`original`, `replacement`. Trường hợp mơ hồ trả `unsupported` kèm ký tự, mã
Unicode và số đoạn. Ký hiệu OOXML `w:sym` được giữ trong nguồn dưới dạng
`⟦w:sym font=… char=…⟧` và trả `unsupported` nêu font/mã ký hiệu, kể cả trong
nhãn; không suy đoán glyph từ font hoặc để ký hiệu biến mất.

Sơ đồ giữ thứ tự và đánh số từ 1, dùng được với trường `diagram` của yêu cầu.
HTML/DOCX thêm `position_unit` (`line`/`paragraph`) và `position_note`: các trường
`line` là dòng nguồn HTML hoặc số đoạn DOCX nhìn thấy (kể cả trong bảng);
thông báo DOCX dùng “Đoạn”. Không tìm thấy nguồn Mermaid trả `invalid`, exit 1,
và nhắc ảnh sơ đồ phải được đối chiếu bằng cách đọc. Hành vi `.md` giữ nguyên.

File `--requirements` (JSON) khai báo `scope` tùy chọn (`step`, `role`, `branch`)
và danh sách `requirements` (`id` duy nhất, `kind`, `quote`, `name` hoặc `condition`,
tùy chọn `aliases`, `terminal`, `status` là `approved`/`open`, `diagram`, `from`/`to`).
Ghi `status: "approved"` rõ ràng cho yêu cầu đã duyệt; thiếu status là `unknown`
và hiện trong `questions` cùng một mục `not_checked` theo từng ID, không sinh lỗi thiếu yêu cầu hay trích dẫn theo nguồn đã duyệt.
Khi có `--source`, trích dẫn của yêu cầu `approved` được đối chiếu chính xác sau
chuẩn hóa NFC và gom khoảng trắng, có phân biệt hoa/thường (case-sensitive).
Hai đầu mút `from`/`to` của nhánh dùng `name` chính của bước; `aliases` dùng để
khớp tên trên sơ đồ với bước đó. Sai khác sinh `missing_*`, `extra_*`, `dead_end`
(flowchart/state) hoặc `quote_not_found`; mục `open` đưa vào `questions`; phần
không kiểm tra được đưa vào `not_checked`.

`terminal: true` miễn cảnh báo ngõ cụt cho cả yêu cầu `approved` và `open`.
Thông báo nhánh thiếu hoặc thừa ghi rõ hai đầu mút khi có dữ liệu; `text` vẫn
là điều kiện nhánh để các trình đọc JSON hiện có dùng được.

Parser nhận ID Unicode NFC/NFD, tên participant có khoảng trắng, nhãn quote
nhiều dòng và mã entity Mermaid như `#quot;`, `#38;`. Có thể viết statement
ngay sau header (`graph TD;A-->B`), gắn class sát mũi tên (`A[N]:::hot-->B`)
và để trống tiêu đề subgraph (`subgraph S [ ]`). Các dòng `accTitle:`,
`accDescr:` và khối `accDescr { ... }` dùng được ở cả ba loại sơ đồ. Sequence
nhận `title`, `link`, `links`, `autonumber 10`, `autonumber 10 5`, `autonumber off`
và `end %% ghi chú`; sequence nhận dấu `;` phân cách các statement.
State chỉ nhận một dấu `;` ở cuối câu lệnh, ngoại trừ
dấu `;` trong entity như `#59;`. Văn bản tự do của sequence/state kết thúc ở
newline dù có dấu `"` lẻ; chuỗi quote trong khai báo state vẫn có thể nhiều dòng.
Tiêu đề dạng `subgraph "Phòng #38; Ban"` được giải mã như nhãn node; dạng
`subgraph Phòng #38; Ban` là `unsupported`. Metadata không trở thành bước hoặc
vai trò nghiệp vụ.

Trong `diagram_checker.py`, `check_diagram` điều phối đọc/kiểm tra đầu vào,
kiểm trích dẫn, so khớp và tổng hợp kết quả. Các hàm `_flow_graph`,
`_state_graph` dựng cạnh; `_closed_groups` duyệt ngược từ lối ra rồi dùng hai
lượt DFS lặp để tìm nhóm kín còn lại. Cạnh thoát composite có một đích được
nối trực tiếp; hop nhiều đầu mút hoặc nhiều đích thoát dùng chung connector
để tránh nhân số cạnh. Biên vào/ra subgraph tách riêng để giữ đúng chiều.
Thành viên subgraph được chốt bởi nhóm đóng đầu tiên có khai báo hoặc tham
chiếu node đó. Composite state chưa có đường vào không tự làm con có đường vào.
Không dùng đệ quy theo độ sâu nhóm. Hàm `read_text_checked` trong
`mermaid_parser.py` là nơi duy nhất đọc UTF-8 và chặn quá 1 MiB.

### Wireframe schema

Root chỉ nhận `title` tùy chọn và `screens` bắt buộc. Mỗi screen cần `id`, `title`,
`components`; ID duy nhất theo `[A-Za-z][A-Za-z0-9_-]{0,63}`. Tối đa 8 screen,
30 component/screen, 50 dòng/table, 20 cột/table và output 200 KiB.

| Component `type` | Các thuộc tính |
| --- | --- |
| `nav` | `title?`, `items: [{label, screen}]`; screen phải tồn tại. |
| `kpi` | `title?`, `items: [{label, value}]`; value là chuỗi. |
| `filter` | `title?`, `fields`; lọc các hàng table trên screen bằng text. |
| `table` | `title?`, `headers: [str]`, `rows: [[scalar]]`; số cột khớp. |
| `form` | `title?`, `fields`, `submit_label?`; kiểm required/type tại client. |
| `modal` | `title?`, `body?`, `button_label?`; mở/đóng dialog native. |
| `badge` | `label?`, `status?`: `neutral`, `success`, `warning`, `danger`. |

Field chỉ nhận `name`, `label`, `type?`, `required?`, `placeholder?`, `options?`,
`value?`. Tên field cùng quy tắc ID và không trùng trong component. Type gồm
`text`, `email`, `number`, `date`, `select`, `textarea`; options tối đa 50 chuỗi,
required phải là boolean. Các chuỗi tối đa 8.000 ký tự; key ngoài schema bị từ chối.

```json
{"title":"Theo dõi yêu cầu","screens":[{"id":"requirements","title":"Yêu cầu","components":[{"type":"kpi","items":[{"label":"Tổng","value":"12"}]},{"type":"filter","fields":[{"name":"search","label":"Tìm kiếm"}]},{"type":"table","headers":["ID","Status"],"rows":[["REQ-01","TBD"]]},{"type":"form","fields":[{"name":"title","label":"Tiêu đề","required":true}]},{"type":"modal","title":"Chi tiết","body":"Dữ liệu mẫu"},{"type":"badge","label":"Mẫu","status":"neutral"}]}]}
```

Prototype luôn hiển thị **Interactive Wireframe Prototype — Sample Data**; form
chỉ kiểm tra trong trình duyệt, không gửi hoặc lưu dữ liệu. Màu nền `#F8FAFC`,
panel `#FFFFFF`, chữ `#0F172A`, nút `#1D4ED8`; đây là bộ component cố định.

### XSS boundary và bảo trì

Text/attributes trên HTML tĩnh đi qua `html.escape(..., quote=True)`. Spec nằm
trong script `application/json` với script terminator và ký tự nhạy cảm được
escape; client chỉ dùng `document.createElement` và `.textContent`. Không có
`innerHTML`, HTML/SVG người dùng nhúng, URL input hoặc network request.
Mọi chuỗi chứa scheme `javascript:`, `data:`, `vbscript:` bị từ chối, kể cả viết
hoa/thường hoặc chèn control whitespace. CSP là:

```text
default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';
```

| Module | Trách nhiệm |
| --- | --- |
| `spec_validators.py` | CLI, stream UTF-8, atomic write và overwrite guard. |
| `openapi_tools.py` | JSON loading, reference graph, validation và Field Mapping. |
| `mermaid_tools.py` | Fenced blocks, lint, DAG SVG renderer và preview HTML. |
| `mermaid_sources.py` | Trích nguồn HTML/DOCX, vị trí gốc và biên bảo mật ZIP/XML. |
| `mermaid_parser.py` | Tách và phân tích tuyến tính Mermaid (`flowchart`, `state`, `sequence`). |
| `diagram_checker.py` | Kiểm tra lược đồ yêu cầu, đối chiếu, trích dẫn và phát hiện `dead_end`. |
| `wireframe.py` | Schema/caps/XSS checks, stylesheet và DOM builder cố định. |

```sh
python3 -B -m unittest tests.test_diagram_sources tests.test_diagram_checker tests.test_spec_validators tests.test_pack_contract -v
python3 packs/tools/spec-validators/spec_validators.py --help
```

Hồi quy trích nguồn Word (C05/C07/C10/C12/C16) dùng XML/ZIP tổng hợp trong thư mục
tạm, không cần Word hoặc tài liệu thật. Chạy riêng với chế độ Python safe path:

```sh
PYTHONPATH=. python3 -P -B -m unittest tests.test_diagram_sources -k test_c -v
```

Test phân tích HTML, kiểm roundtrip JSON độc hại, CSP và cấm API injection. Chưa
chạy tương tác trên trình duyệt trong bộ test stdlib; cần kiểm tra modal, filter,
form và Copy/Download trên trình duyệt đích trước khi chia sẻ prototype.

### Biên dữ liệu truy vết

`check-trace` chỉ cấm khoảng trắng đầu/cuối ở ID, mã và version. Nội dung
`content`/`observed_result` có thể có khoảng trắng hoặc newline ngoài, nhưng phải
còn chữ sau `strip()`. Khi kiểm tra `reused_id_changed_content`, `content` được
lưu và đối chiếu chính xác sau `strip()` hai đầu nên không báo lệch chỉ vì
khoảng trắng/newline đầu cuối, trong khi vẫn giữ `duplicate_id` và vẫn báo lệch
nếu thay đổi nội dung hoặc khoảng trắng bên trong. Lỗi schema ghi chỉ số mảng
(từ 0) và ID bản ghi nếu có; Unicode surrogate đơn lẻ và vòng lặp symlink trả
JSON lỗi, không có traceback. Khi không có rule `approved`, `not_checked` ghi rõ
chưa kiểm coverage. `.gitattributes` áp `* text=auto eol=lf` cho toàn repo và
gắn `-text` bảo vệ các tệp nhị phân (`.png`, `.ico`, `.bin`) để hash SHA-256 của
`allowlist.toml` và `sample-project/spec-index.json` ổn định khi checkout trên
Windows cũng như ở linked worktree.

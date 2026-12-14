# Spec validators — JSON và prototype offline

Pack MIT/original `1.1.0`, chỉ Python 3.11+ stdlib. CLI kiểm OpenAPI JSON,
trích xuất Field Mapping, lint Mermaid và dựng HTML prototype không có CDN.

### CLI

```sh
python3 -B packs/tools/spec-validators/spec_validators.py validate-openapi api.json
python3 -B packs/tools/spec-validators/spec_validators.py extract-field-map api.json --output field-map.json
python3 -B packs/tools/spec-validators/spec_validators.py validate-mermaid diagram.mmd
python3 -B packs/tools/spec-validators/spec_validators.py diagram-html --input design.md --output diagram.html
python3 -B packs/tools/spec-validators/spec_validators.py build-wireframe --input wireframe.json --output wireframe.html
```

Stdout là JSON UTF-8; exit `1` cho `invalid`/`error`, `0` cho kết quả thành công
hoặc `unsupported` có giải thích. HTML hỗ trợ `--force`; mặc định không ghi đè.
Field-map output cũng từ chối ghi đè và không có `--force`: dùng đường dẫn mới.
Ghi qua tempfile cùng filesystem rồi `os.replace`; không phát sinh bytecode khi
chạy entry point, kể cả không dùng `-B`.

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
| `wireframe.py` | Schema/caps/XSS checks, stylesheet và DOM builder cố định. |

```sh
python3 -B -m unittest tests.test_spec_validators tests.test_pack_contract -v
python3 packs/tools/spec-validators/spec_validators.py --help
```

Test phân tích HTML, kiểm roundtrip JSON độc hại, CSP và cấm API injection. Chưa
chạy tương tác trên trình duyệt trong bộ test stdlib; cần kiểm tra modal, filter,
form và Copy/Download trên trình duyệt đích trước khi chia sẻ prototype.

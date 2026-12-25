# Office documents: OOXML stdlib và Markdown cache

Pack MIT/original phiên bản `1.1.0`, chạy bằng Python 3.11+ stdlib, không cần cài
package, Office, trình duyệt hoặc binary ngoài. Writer/reader stdlib đọc/ghi `.docx`, `.xlsx`, `.pptx`; bridge `to-md` đọc thêm
định dạng mở rộng khi có converter tùy chọn. Không chỉnh sửa legacy CFB hoặc file mã hóa.

### CLI và receipt

Chạy từ thư mục repository hoặc dùng đường dẫn script đã được sync:

```sh
python3 -B packs/tools/office-docs/office_docs.py --help
python3 -B packs/tools/office-docs/office_docs.py read input.docx --format json
python3 -B packs/tools/office-docs/office_docs.py read input.docx --format markdown
python3 -B packs/tools/office-docs/office_docs.py read-table input.xlsx --sheet Summary --to-csv output.csv
python3 -B packs/tools/office-docs/office_docs.py write-docx --input spec.json --output output.docx
python3 -B packs/tools/office-docs/office_docs.py write-docx --from-markdown spec.md --title "Đặc tả" --output output.docx
python3 -B packs/tools/office-docs/office_docs.py write-xlsx --input spec.json --output output.xlsx
python3 -B packs/tools/office-docs/office_docs.py write-pptx --input spec.json --output output.pptx
python3 -B packs/tools/office-docs/office_docs.py audit-to-xlsx --input audit.json --output audit.xlsx
python3 -B packs/tools/office-docs/office_docs.py verify output.docx --spec-lock-source spec.md
```

Các lệnh trả JSON UTF-8 trên stdout, exit `0` khi thành công và `1` khi thất bại.
`read --format markdown` đặt nội dung văn bản trong trường JSON `markdown`.
`--sheet` nhận tên chính xác hoặc chỉ số bắt đầu từ `1`; tên được ưu tiên nếu
trùng chuỗi số. CSV xuất UTF-8 BOM và trung hòa công thức bằng dấu nháy đơn.
`--force` cho phép thay file hiện có; mặc định từ chối ghi đè. CLI dựng file trong
bộ nhớ, verify bản tạm rồi ghi bằng tempfile cùng filesystem và `os.replace`.

### JSON schemas

DOCX nhận `title`, `subtitle`, `metadata` dạng object, `sections` dạng list. Mỗi
section nhận `heading`, `level` trong `1..4`, `paragraphs`, `bullets`, `numbered`,
`table` và `callout`. Table có `headers`, `rows`, tùy chọn `col_widths_pct` có tổng
100; mỗi hàng cùng số cột. Markdown hỗ trợ heading cấp 1–4, pipe table, list,
fenced code và blockquote. Text được giữ như văn bản; không render HTML nhúng.

```json
{"title":"Đặc tả","metadata":{"Mã":"REQ-01"},"sections":[{"heading":"Yêu cầu","level":1,"paragraphs":["Hệ thống phải giữ REQ-01."],"bullets":["Kiểm tra đầu vào"],"table":{"headers":["ID","Nội dung"],"rows":[["REQ-01","Giữ dữ liệu"]],"col_widths_pct":[25,75]},"callout":"Cần xác minh với người dùng."}]}
```

XLSX nhận `title`, `sheets`; mỗi sheet có `name`, `headers`, `rows`, `merges`
(tùy chọn, ví dụ `A2:B2`). Scalar là inline string, trừ `int`/`float` hữu hạn là
numeric cell. `bool` là chuỗi `True`/`False`; `null` thành chuỗi rỗng. Cell object
chỉ có dạng `{"formula":"SUM(A2:A5)"}` và phải qua parser allowlist. Không có
thao tác thêm dấu nháy đơn vào XLSX inline strings, kể cả chuỗi bắt đầu bằng `=`.

```json
{"sheets":[{"name":"Theo dõi","headers":["ID","Status","Count"],"rows":[["REQ-01","DONE",2],["=văn bản","OPEN",{"formula":"COUNT(C2)"}]]}]}
```

PPTX nhận `title`, `slides` với `layout` là `title`, `kpi_summary`, `bullets` hoặc
`table`. Title slide có `title`/`subtitle`; KPI có tối đa bốn `kpis` dạng
`{"label":"Tổng","value":"12"}` cùng `key_points`. Bullets dùng `bullets`;
table dùng `table: {headers, rows}` hoặc `headers`/`rows` trực tiếp. Bullets và
table được phân trang theo ước lượng số dòng, kể cả một bullet/hàng rất dài;
slide tiếp theo có hậu tố `(tiếp)`. Title/subtitle/KPI quá dài bị từ chối thay vì
âm thầm bỏ nội dung; table tối đa tám cột, tối đa 500 slide sau phân trang.

```json
{"slides":[{"layout":"title","title":"Đặc tả","subtitle":"Dữ liệu mẫu"},{"layout":"kpi_summary","title":"Chỉ số","kpis":[{"label":"Tổng","value":"12"}],"key_points":["Cần xác minh"]},{"layout":"bullets","title":"Yêu cầu","bullets":["Giữ REQ-01"]},{"layout":"table","title":"Phạm vi","table":{"headers":["ID","Trạng thái"],"rows":[["REQ-01","TBD"]]}}]}
```

`audit-to-xlsx` nhận object có `findings` dạng list object, `partial`, `audit_ready`,
`coverage_note`, `available_fields`, `missing_fields`, `unassessable_fields`.
Khi không có `findings`, builder dựng finding từ `field_assessments`,
`placeholder_values`, `duplicate_ids` và `stale_check` của envelope audit. Mỗi ô
thiếu là một dòng có `id`, `field`, `message`; không suy diễn severity nên không
có cột severity hay dòng HIGH. Item không có lỗi chỉ nằm ở sheet `Items`, không
được đếm là finding. Envelope chưa qua lệnh `audit` có 0 finding và dòng `Đánh giá`
nêu rõ chưa có kết quả audit. Chỉ item `in_progress` lâu chưa cập nhật mới là
finding; item ở trạng thái khác được liệt kê trong `Coverage_and_Limits`.
`--fields-only` bỏ phần lâu chưa cập nhật khi yêu cầu chỉ hỏi các trường.
`audit_ready` chỉ được giữ true khi đầu vào ghi rõ và coverage đầy đủ.
Builder tạo `Summary`, `Findings`, `Coverage_and_Limits` và `Items` nếu có item;
dùng `COUNTA`/`COUNTIF` allowlist. Khi partial hoặc có trường chưa đánh giá được, `audit_ready=False` và
ghi rõ coverage ngay đầu Summary. Không tự suy diễn finding hoặc mapping còn thiếu.

### Kiến trúc và invariant

| Module | Trách nhiệm |
| --- | --- |
| `ooxml_security.py` | Kiểm ZIP, DTD/entity/depth, NFC, công thức và CSV boundary. |
| `ooxml_common.py` | Namespace, relationships, ZIP xác định và atomic output. |
| `reader.py` | Readback theo relationship/order, sparse cells, shared strings, date styles và notes. |
| `docx_writer.py` | Word styles, numbering, table grid, header/footer PAGE/NUMPAGES. |
| `xlsx_writer.py` | Excel styles, status fills, freeze pane, widths, merge và audit builder. |
| `pptx_writer.py` | Slide master/layout/theme, shape ID, native text/table và phân trang. |
| `verifier.py` | Required parts, XML, relationships, Content Types, cấu trúc và spec-lock. |
| `office_docs.py` | CLI UTF-8, overwrite guard và receipt. |

ZIP dùng sorted entry order, `ZIP_DEFLATED`, thời gian cố định 1980. Core metadata
mặc định `2000-01-01T00:00:00Z`, có thể đổi bằng `timestamp` trong spec. Word dùng
bốn thuộc tính font Calibri, thứ tự property OOXML, table grid/cell width và
paragraph rỗng; `sectPr` luôn ở cuối body với relationship header/footer đúng.
Excel có `none`/`gray125` trước các fill, count chính xác, `calcPr` yêu cầu tính
lại khi mở, thứ tự worksheet đúng và không cho merge chồng lấn/mất giá trị.
PowerPoint có layout/master/theme chain, ID hợp lệ, shape ID riêng và `normAutofit`;
không phát sinh notes một phần thiếu notesMaster.

### Bảo mật và giới hạn xác minh

ZIP được kiểm tên/absolute/traversal/backslash/symlink/collision không phân biệt
hoa thường trước khi stream. Giới hạn 2.000 entry, tổng thực giải nén 50 MiB,
ratio trên 100 khi entry lớn hơn 1 MiB; không extract. XML qua Expat trước
ElementTree, chặn DTD/entity cả UTF-16/UTF-32, depth tối đa 64. Workbook tối đa
200.000 cell; CSV dạng ma trận quá sparse bị từ chối để tránh cấp phát lớn.
External relationships được liệt kê, không tải; verifier đánh fail để yêu cầu review.

Công thức chỉ hỗ trợ `SUM`, `COUNTIF`, `COUNTA`, `COUNT`, `AVERAGE`, `MIN`, `MAX`,
`IF`, `ROUND`, A1/range nội bộ, sheet refs an toàn, số, chuỗi đơn giản và comma.
Không hỗ trợ macro, external workbook refs, DDE hoặc hàm gọi mạng/hệ thống.
Reader giữ `has_formula`, `formula`, `cached_value`, `cache_verified=False` riêng;
CSV xuất biểu thức đã trung hòa thay vì giả định cache là dữ liệu đã xác minh.
Engine không tính công thức: cần mở Excel Windows để recalculate và xác minh
kết quả trước khi dùng tổng hợp cho quyết định nghiệp vụ.

Spec-lock kiểm 100% token bắt buộc/numbers/units/IDs/backtick identifiers trong
text readback đã NFC; không chứng minh tính đúng nghĩa hoặc việc giữ toàn bộ định
dạng. Reader không đánh giá chart, ảnh, tracked changes, animation hoặc layout
render. Kiểm cấu trúc được thực hiện trên fixture tạo trong thư mục tạm. Cần mở
bản phát hành bằng Word, Excel và PowerPoint trên Windows để xác nhận không có
repair dialog, text không tràn và số trang/slide/formula đáp ứng nội dung thực tế;
unit test không thay thế bước kiểm tra thủ công đó.

### Bảo trì

```sh
python3 -B -m unittest tests.test_office_docs tests.test_pack_contract -v
python3 packs/tools/office-docs/office_docs.py --help
```

Entry point đặt `sys.dont_write_bytecode=True` trước import sibling, nên chạy
không có `-B` vẫn không tạo `__pycache__` trong pack. Khi thay invariant, thêm cả
positive/negative fixture bằng `TemporaryDirectory`; không lưu Office binary vào Git.

### Convert-Before-Read: cache Markdown

`to_markdown.py` thêm bridge hai tầng; các writer/readback OOXML ở trên vẫn giữ
hợp đồng cũ. Định dạng legacy chỉ được đọc thông qua converter tùy chọn, không
được các writer stdlib chỉnh sửa.

```sh
python3 -B packs/tools/office-docs/office_docs.py to-md input.docx
python3 -B packs/tools/office-docs/office_docs.py to-md backlog.xlsx --max-rows 200 --stdlib-only
python3 -B packs/tools/office-docs/to_markdown.py input.html --out-dir local/converted --force
```

CLI trả receipt JSON với status, converter, cached, source, output, source_bytes,
output_bytes và warnings. `--out-dir` mặc định là `$PWD/.ba-os/converted`;
`--force` chuyển lại dù có cache, `--max-rows` nhận 1..10000, mặc định 200.
Đọc đường dẫn output trong receipt bằng Read; không đưa nguyên binary vào context.

Tên cache có dạng `<stem>-<sha8>.md`, header chứa full source SHA-256 và converter.
Cùng nội dung và tùy chọn dùng lại cache trước khi phát hiện converter. Đổi nội
dung tạo tên mới; đổi giới hạn preview hoặc stdlib-only chuyển lại cùng đường dẫn.
Metadata cảnh báo được giữ cả ở cache hit. Output phải nằm trong cache_dir,
không ghi qua output symlink; ghi nguyên tử. Cache không phải cơ chế xác thực dữ
liệu và không thay thế nguồn gốc audit.

Tầng đầu tự phát hiện CLI `markitdown` hoặc module `markitdown`, chạy subprocess
với UTF-8, env hiện có và timeout 60 giây. Cwd của converter là thư mục tạm
được dọn sau lệnh để file phụ không rơi vào dự án; không dùng shell hoặc bật plugin/cloud
converter tùy chọn. Không cài thêm gì tự động. Cài riêng khi cần:

```sh
pip install --user "markitdown[pdf,docx,xlsx,pptx]"
```

[Microsoft MarkItDown](https://github.com/microsoft/markitdown) dùng MIT, không
được vendored trong repo. Khả năng đọc từng định dạng phụ thuộc extras/converter
có trong bản cài. Receipt không đưa stderr của converter vào context.

Tầng stdlib hỗ trợ `.docx`, `.xlsx`, `.pptx` qua reader.py, `.html`/`.htm` qua
HTMLParser và `.csv`/`.tsv`/`.json`. Có headings, pipe tables, sheet/slide sections;
script/style HTML bị bỏ, liên kết không được truy cập. Bảng preview tối đa max-rows
hàng dữ liệu và 64 cột, kèm tổng hàng; XLSX giữ biểu thức formula thay cho cache
chưa xác minh. Dùng read-table rồi tracker.py khi audit toàn bộ bảng.

Các định dạng mở rộng là `.pdf`, `.doc`, `.xls`, `.xlsb`, `.ppt`, `.epub`, `.rtf`,
`.odt`, `.msg`. Nếu PDF chưa chuyển được bằng MarkItDown, bridge thử `pdftotext`
đã có trên PATH và ghi rõ fallback trong warnings; converter receipt là stdlib
vì bridge điều phối fallback đó. Thiếu converter trả exit 1, status missing_converter
và lệnh cài ở trên. PDF scan cần OCR riêng; không suy ra tài liệu rỗng là đọc thành công.
`--stdlib-only` bỏ cả MarkItDown lẫn pdftotext để chạy đúng runtime stdlib.

### Agent Office Toolkit tùy chọn

[Agent Office Toolkit](https://github.com/phuocptworks/agent-office-toolkit) dùng MIT, cài riêng và không
được vendored trong repo. Dùng khi cần sửa file Office có sẵn, đọc comment hoặc
tracked changes, so sánh hai bản, hoặc xuất PDF/PNG. Pack này không gọi toolkit;
agent dùng toolkit qua skill của chính nó.

1. Cài theo [README của toolkit](https://github.com/phuocptworks/agent-office-toolkit#install). Cần Python
   3.11+, Rust và Node.js. Toolkit mới được thử trên Linux.
2. Link skill `agent-office-toolkit` vào thư mục skill của runtime.
   `check_env.py` báo OK khi thấy skill ở `~/.claude/skills/` hoặc
   `~/.gemini/config/skills/`.
3. Thêm một dòng vào `CLAUDE.md` hoặc `GEMINI.md` của người dùng hay dự án:

```text
Create, edit and check Office files with the agent-office-toolkit skill.
```

Chín skill BA dùng công cụ Office mà chỉ dẫn nêu tên và giữ nguyên bố cục, cột và
bước kiểm dữ liệu của mình. Xóa dòng trên để quay lại `office_docs.py`.
File do toolkit tạo thì kiểm bằng `office.py verify` của toolkit, vì `verify` của
pack này áp quy ước định dạng riêng.

### Hook Read opt-in

`pre_read_guard.py` đọc hook JSON từ stdin. Với Read tài liệu Office/PDF/HTML và
các extension mở rộng, script trả hookSpecificOutput/PreToolUse, deny và hướng dẫn
to-md trước; Markdown, text, code, JSON, ảnh và tool khác được cho qua ngay.
Hook chỉ xét tool/extension, không chạy converter và không đọc nội dung tài liệu.
Input JSON lỗi trả exit 1 cùng thông báo stderr; allow/deny hợp lệ đều exit 0.

Metadata nằm trong `adapters/claude-code.json` dưới hooks. Sync lưu nó trong
`ba_ai_os_managed.bindings`; Claude Code không tự thực thi metadata này. Muốn bật,
gộp riêng đoạn dưới vào top-level `hooks` của settings.json đã sao lưu, giữ các
hook hiện có. Đây là lựa chọn cài đặt, không phải bước sync bắt buộc.

```json
{"hooks":{"PreToolUse":[{"matcher":"Read","hooks":[{"type":"command","command":"python3 -B ~/.claude/ba-ai-os/packs/office-docs/pre_read_guard.py"}]}]}}
```

Trên Windows cần command phù hợp Python và shell của máy, dùng đường dẫn script
đã sync. Nếu người dùng yêu cầu rõ raw binary/HTML source hoặc cần xem chính xác
cell/formula/tracked changes, chỉ dùng ngoại lệ được người dùng cho phép: tạm bỏ
riêng guard này qua cấu hình hook rồi khôi phục; script không tự suy ra ngoại lệ.
Tham khảo [hợp đồng PreToolUse chính thức](https://code.claude.com/docs/en/hooks#pretooluse-decision-control).

Kiểm tra bridge và guard bằng
`python3 -B -m unittest tests.test_to_markdown tests.test_office_docs tests.test_pack_contract -v`.
Chạy entrypoint không có -B vẫn phải giữ packs/ không có __pycache__.

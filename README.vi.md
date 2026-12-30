[English](README.md) | **Tiếng Việt**

![ba-ai-os: bộ skill cho BA, PO và PM, dùng trong Claude Code, Codex và Antigravity. Trên tờ yêu cầu đặt lịch, chữ nhanh được khoanh đỏ kèm ghi chú: bao lâu?](docs/assets/hero-vi.png)

<h1 align="center">ba-ai-os</h1>

<p align="center"><b>Đưa AI một mớ ghi chép, nhận về tài liệu bàn giao được.</b><br>Biên bản, đặc tả, wireframe, test case, báo cáo tuần: xuất thẳng ra Word, Excel, PowerPoint và HTML.</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-d9580b" alt="License: MIT">
  <img src="https://img.shields.io/badge/python-3.11%2B-2456b8" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Claude_Code-172033" alt="Claude Code">
  <img src="https://img.shields.io/badge/Codex-172033" alt="Codex">
  <img src="https://img.shields.io/badge/Antigravity-172033" alt="Antigravity">
</p>

<p align="center"><a href="#ai-không-được-tự-điền">Xem ví dụ</a> · <a href="#bạn-đang-có-gì-trong-tay">Chọn việc</a> · <a href="#cài-đặt-một-lần">Cài đặt</a> · <a href="sample-project/README.md">Dự án mẫu</a></p>

## AI không được tự điền

Khách nói một câu: *"Mong hệ thống xác nhận nhanh và có cách xử lý khách hủy sát giờ."*

| AI dễ viết | `ba-ai-os` yêu cầu AI viết |
|---|---|
| Hệ thống xác nhận trong 30 phút | **Câu hỏi mở:** Xác nhận trong bao lâu là được? Chưa ai duyệt con số nào |
| Phí hủy muộn là 100.000 VND | **Câu hỏi mở:** Có thu phí hủy muộn không, tính thế nào? |
| Backlog không có lỗi | File thiếu cột người phụ trách nên **không đánh giá được** việc nào chưa có người làm |

Con số nghe hợp lý mà không ai chốt là thứ nguy hiểm nhất trong một bản đặc tả. Cả 10 skill dùng chung một bộ quy tắc để AI dừng lại hỏi. Xem đủ [10 cạm bẫy AI của IT BA](docs/ba-ai-pitfalls.md).

## Bạn đang có gì trong tay?

Bạn không cần biết viết prompt. Cứ nói việc cần làm bằng tiếng Việt, AI sẽ tự chọn **skill** phù hợp. Skill là bản hướng dẫn dạy AI làm một việc đúng quy trình.

| Bạn đang có | Bạn nhận được | Skill |
|---|---|---|
| Ghi chép hoặc bản gỡ băng cuộc họp | Biên bản, điều đã chốt, ai làm gì, câu còn bỏ ngỏ (Word) | `ba-meeting-to-action` |
| Bài toán chưa biết chọn hướng nào | So sánh phương án A/B/C, được mất từng cái, khuyến nghị kèm lý do | `ba-discovery-and-options` |
| Hướng đi đã chốt | Đặc tả yêu cầu, user story, điều kiện nghiệm thu, tình huống dễ sót (Word) | `ba-requirement-spec` |
| Khách đổi yêu cầu giữa chừng | Những chỗ bị ảnh hưởng, nên làm, không làm hay tách ra (Word, Excel) | `ba-change-impact` |
| Đặc tả cần giao cho Dev | Màn hình bấm thử được, mô tả API, bảng nối màn hình với dữ liệu (Excel) | `ba-api-ui-blueprint` |
| Một lỗi hoặc một ý tưởng | Một ticket nháp đủ thông tin, đã dò trùng, chờ bạn duyệt | `ba-work-item-intake` |
| Backlog lâu chưa dọn | Danh sách việc thiếu người, thiếu điều kiện nghiệm thu, bị bỏ quên (Excel) | `ba-backlog-audit` |
| Điều kiện nghiệm thu đã duyệt | Test case, bảng đối chiếu với yêu cầu, dữ liệu demo (Excel) | `ba-verify-and-demo` |
| Backlog và ghi chú trong tuần | Báo cáo tuần (Word hoặc PowerPoint) | `ba-weekly-status` |
| Quyết định cũ trong `.ba-os/` | Tìm fact cục bộ có ID, nguồn và lịch sử | `ba-memory` |

![Bảng Excel liệt kê ticket thiếu người phụ trách, thiếu điều kiện nghiệm thu, lâu chưa cập nhật và wireframe HTML đặt lịch](docs/assets/sample-output.png)

*Đầu ra thật từ dự án mẫu, dữ liệu giả lập: file Excel soát backlog và màn hình bấm thử.*

<details>
<summary><b>Gặp từ lạ? Xem nhanh ở đây</b></summary>

| Từ | Nghĩa là |
|---|---|
| AC | Điều kiện nghiệm thu: thế nào thì được coi là làm xong |
| ADR | Bản ghi một quyết định: đã chọn gì, vì sao, đã bỏ phương án nào |
| Backlog, ticket | Danh sách việc cần làm, và từng việc trong đó |
| RTM | Bảng đối chiếu xem yêu cầu nào đã có test case |
| SLA | Thời hạn cam kết, ví dụ phản hồi trong 2 giờ |
| SRS, BRD | Tài liệu đặc tả yêu cầu phần mềm và yêu cầu nghiệp vụ |
| Token | Đơn vị tính lượng chữ AI đọc và viết. Càng nhiều càng tốn hạn mức |
| Wireframe | Bản phác màn hình, dùng để thống nhất trước khi code |

</details>

## Cài đặt một lần

Một lần cài dùng được cho cả **Claude Code**, **Codex** và **Antigravity**. Máy cần có Python 3.11 trở lên, không cần quyền Admin.

**1. Tải về:** bấm **Code → Download ZIP** rồi giải nén, hoặc dùng `git clone https://github.com/phuocptworks/ba-ai-os.git`.

**2. Mở terminal tại thư mục vừa tải và chạy:**

```sh
python3 -B setup.py init --runtime all
python3 -B setup.py sync
python3 -B setup.py doctor
```

Trên Windows, thay `python3` bằng `py -3`. Ba lệnh lần lượt tạo cấu hình, cài đặt và kiểm tra lại.

**Ngại terminal?** Mở thư mục đó bằng Claude Code, Codex hoặc Antigravity rồi nhắn: *"Đọc README.vi.md và cài bộ này giúp tôi, cho tôi xem trước những file sẽ thêm."*

Skill và cấu hình riêng của bạn được giữ nguyên. Không ưng thì chạy `python3 -B setup.py rollback --runtime all` để quay lại trước lần cài gần nhất. Muốn cài cho một agent hoặc thêm skill riêng, xem [trang cấu hình](docs/configuration.md).

## Thử ngay câu đầu tiên

Mở Claude Code, Codex hoặc Antigravity tại thư mục `ba-ai-os` rồi dán câu này:

```text
Đọc sample-project/raw-request.md và sample-project/.ba-os/decisions/ADR-001.md,
viết đặc tả có user story, điều kiện nghiệm thu và tình huống dễ sót,
rồi xuất Word vào thư mục local/.
```

File đầu là lời khách, file sau là quyết định đã chốt. Lời khách cố ý bỏ trống thời hạn xác nhận, phí hủy và quyền của kỹ thuật viên. Bản đặc tả đúng phải đưa cả ba vào mục câu hỏi mở.

Chưa muốn tốn hạn mức AI? Lệnh dưới đây chỉ chạy trên máy, soát 12 việc mẫu và liệt kê việc thiếu người phụ trách, thiếu điều kiện nghiệm thu hoặc lâu chưa cập nhật:

```sh
python3 -B packs/tools/csv-json-tracker/tracker.py audit sample-project/backlog.csv --require owner,acceptance_criteria --as-of 2026-12-14
```

[Dự án mẫu HomeCare](sample-project/README.md) có dữ liệu và câu lệnh gợi ý cho cả 10 skill.

## Quy tắc an toàn dùng chung

- **Không bịa.** Thời hạn, người phụ trách và nguyên nhân chưa xác nhận thì ghi là chưa rõ hoặc để câu hỏi mở.
- **Duyệt rồi mới ghi.** AI phải cho xem trước và chờ bạn đồng ý trước khi ghi ra hệ thống bên ngoài.
- **Giữ nguyên yêu cầu khi sửa câu chữ.** "Phải" không biến thành "nên", `<= 30 phút` không biến thành "khoảng 30 phút".
- **Không báo sạch khi thiếu dữ liệu.** Thiếu cột hoặc bị cắt trang thì nói rõ là chưa đánh giá được.
- **Tách sự thật, giả định và đề xuất** để người đọc biết phần nào cần xác nhận.

Đây là hướng dẫn cho AI kèm công cụ kiểm tra, nên bạn vẫn cần đọc lại trước khi gửi đi.

## Công cụ đi kèm

Sáu công cụ dưới đây được cài sẵn. Nên giữ, nhưng tắt đi thì skill vẫn chạy và trả kết quả dạng văn bản.

| Bạn từng gặp cảnh này? | Công cụ lo giúp |
|---|---|
| AI viết hay mà phải copy sang Word, kẻ lại từng cái bảng | [`office-docs`](packs/tools/office-docs/README.md) xuất thẳng Word có số trang, Excel có bộ lọc và màu trạng thái, slide 16:9. Khi đọc tài liệu, nó rút gọn trước để đỡ tốn hạn mức AI |
| Dò tay cả trăm dòng backlog, hoặc AI đọc sót rồi bảo "ổn hết" | [`csv-json-tracker`](packs/tools/csv-json-tracker/README.md) soát từng dòng, chỉ đúng mã việc bị thiếu. File thiếu cột thì nó nói thẳng là chưa đánh giá được |
| Khách đọc đặc tả gật đầu, thấy màn hình lại bảo "không phải vậy" | [`spec-validators`](packs/tools/spec-validators/README.md) dựng màn hình bấm thử, mở bằng trình duyệt, không cần mạng. Nó cũng bắt lỗi file mô tả API trước khi giao Dev |
| Demo với "test1", "abc", hoặc nạp dữ liệu thì báo lỗi liên kết bảng | [`test-data-factory`](packs/tools/test-data-factory/README.md) xuất dữ liệu demo tiếng Việt sang SQL, CSV, JSON sau khi đã kiểm tra liên kết giữa các bảng |
| Mở phiên chat mới là phải kể lại dự án từ đầu | [`local-memory`](packs/tools/local-memory/README.md) ghi tình trạng, sự thật và quyết định vào thư mục dự án để lần sau AI đọc lại |
| Không nhớ có skill nào, file nằm đâu, mở bộ nhớ bằng lệnh gì | [`control-panel`](packs/tools/control-panel/README.md) là bảng điều khiển trên trình duyệt. Nhắn agent "Mở bảng điều khiển", rồi bấm **Tạo biểu tượng** để lần sau mở thẳng |

### Nên cài thêm

Không có cũng không sao, có thì đỡ việc hơn:

- **Khách gửi PDF hoặc file Word, Excel đời cũ?** [Microsoft MarkItDown](https://github.com/microsoft/markitdown) giúp AI đọc được `.pdf`, `.doc`, `.xls`.
- **Phải sửa ngay trên file của khách, hoặc tìm xem bản mới khác bản cũ chỗ nào?** [Agent Office Toolkit](https://github.com/phuocptworks/agent-office-toolkit) sửa trực tiếp file Office có sẵn, đọc comment và phần sửa đổi (tracked changes), so sánh hai bản. Công cụ này cần Rust và Node.js, xem [cách bật](packs/tools/office-docs/README.md#agent-office-toolkit-tùy-chọn).

## Dữ liệu của bạn đi đâu?

Các công cụ Python xử lý file ngay trên máy. Còn nội dung bạn đưa cho Claude Code, Codex hoặc Antigravity có thể được gửi lên dịch vụ cloud của họ, nên chỉ đưa dữ liệu mà công ty cho phép.

## Tài liệu và giấy phép

[Cấu hình](docs/configuration.md) · [Bảo trì](docs/maintenance/README.md) · [Bộ đánh giá skill](evals/README.md) · [Thành phần tùy chọn](THIRD_PARTY_NOTICES.md)

Mã nguồn và cả 10 skill dùng [MIT License](LICENSE).

Bộ nhớ cục bộ đóng gói một model MIT 3,16 MB và hai thư viện đồ thị cho giao diện; mã runtime chỉ dùng Python stdlib. Xem [notices](THIRD_PARTY_NOTICES.md).

Mở từ bảng điều khiển hoặc chạy `local_memory.py <dự án> ui` để xem và quản trị bộ nhớ trong trình duyệt: đồ thị 2D và 3D, danh sách, tìm kiếm; chỉ phục vụ trên máy này trong lúc lệnh đang chạy.

Local-memory 2.0 tìm theo nghĩa và lịch sử. Bộ chỉnh BA đạt 18/24; XQuAD ở
ngưỡng mặc định đạt 95,75% / 76,75% / 94,25% (vi/en/không dấu). Tỉ lệ câu vô đáp
án trả rỗng là 15/42 (35,71%), dưới mục tiêu 70%: cần kiểm nội dung và nguồn của
ứng viên. Xem [số đo và giới hạn](docs/maintenance/README.md#bảo-trì-local-memory-20).


Đo lại T-010: nhãn khớp yếu ở kết quả đầu xuất hiện trên **6/24 câu có đáp án** và **9/42 câu không có đáp án**; kết quả rỗng không tính là khớp yếu. Nhãn dùng điểm <0,43 đồng thời trùng <60% từ có nghĩa, không đổi ngưỡng 0,25. `--json` là định dạng máy đọc: search/list/add giữ mảng, context trả object `notice` và `items`; dữ liệu bên trong vẫn cần kiểm nguồn.

## Tài liệu gốc và truy vết

Khai báo từng tài liệu Word, Excel, Markdown hoặc HTML trong `spec-index.json`,
kèm mã rule/AC ổn định, trạng thái duyệt từng quy tắc, phiên bản và SHA-256 tùy chọn.
CR đã duyệt cập nhật spec gốc trước API/UI/test. SRS/BRD và CR dùng truy vết đầy đủ;
tính năng lớn dùng spec ngắn đã duyệt; bỏ qua cho sửa nhỏ, tin nhắn, biên bản và báo cáo tuần.

`python3 -B setup.py check-trace --index sample-project/spec-index.json` kiểm
liên kết, mã, phiên bản/hash và quan sát đã ghi, hoàn toàn offline. Testcase chưa
ghi mã được báo riêng với quy tắc thiếu coverage; có liên kết chưa chứng minh
đã chạy test. Khi hệ thống lệch spec, cần quyết định theo bằng chứng:
`system_bug`, `spec_stale` hoặc `undecided`. Xem [schema, giới hạn và CLI](packs/tools/spec-validators/README.md).

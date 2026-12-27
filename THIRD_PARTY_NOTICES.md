# Thông báo thành phần bên ngoài

License: MIT. Runtime mặc định có **0 third-party skills** và **1 bundled model dependency** và **2 gói
JavaScript** cho giao diện local-memory.
Mã chạy chỉ cần Python 3.11+ standard library. Faker là tùy chọn được cài riêng,
không được phân phối kèm repository. MarkItDown cũng chỉ được tích hợp lúc
runtime khi người dùng cài riêng, không vendored mã, dependency hoặc skill.
Agent Office Toolkit cũng cài riêng và không được phân phối kèm.

Mọi bổ sung trong `third_party/` phải có bản ghi dưới đây, giấy phép tương thích
và được phê duyệt trước khi bổ sung vào allowlist. Mặc định từ chối nguồn chưa rõ.

| Component | Upstream URL | Pinned Commit SHA | License | Notice / Modifications |
| --- | --- | --- | --- | --- |
| microsoft/markitdown (optional runtime) | https://github.com/microsoft/markitdown | Not pinned; separately installed | MIT | CLI/module auto-detection; no upstream source or license text bundled, no modifications. |
| phuocptworks/agent-office-toolkit (optional, used through its own skill) | https://github.com/phuocptworks/agent-office-toolkit | Not pinned; separately installed | MIT | Presence check only; no upstream source or license text bundled, no modifications. |

`allowlist.toml` kiểm kê từng file. Riêng hash của manifest được tính khi giá trị
hash của chính nó là 64 số 0, để tránh vòng lặp tự tham chiếu. Khi chưa có Git,
helper kiểm kê working tree; khi có Git, helper chỉ dùng danh sách tracked files.


### Model ngữ nghĩa của local-memory 2.0

| Component | Upstream URL | Pinned Commit SHA | License | Notice / Modifications |
| --- | --- | --- | --- | --- |
| minishlab/potion-multilingual-128M | https://huggingface.co/minishlab/potion-multilingual-128M/tree/73908c3438cf03b6a01bcb9611d62b23d0726f08 | 73908c3438cf03b6a01bcb9611d62b23d0726f08 | MIT; model2vec copyright notice below | Chọn 30.000 token theo tần suất, thêm ký tự đơn/token bỏ dấu, lượng tử hóa trực tiếp 256 chiều/4 bit và nén zlib; không PCA. Không kèm tokenizer/runtime code của upstream. |

Upstream model card ghi tác giả: Minish Lab (Stephan Tulkens, Thomas van Dongen).
Coordinator verified the model2vec MIT notice at
https://raw.githubusercontent.com/MinishLab/model2vec/main/LICENSE on 2026-12-27.
The Hugging Face model card declares MIT and has no separate LICENSE file.

```text
MIT License

Copyright (c) 2024 Thomas van Dongen

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Wikipedia tiếng Việt và Simple English **chỉ dùng để đếm tần suất token** khi
chọn từ vựng, không phân phối bài viết hay dùng chúng để huấn luyện lại vector.
`memory_model.bin` là model duy nhất đóng gói, SHA-256:
`7f15753c4a309f2077fbeb15801cb26d6aa6d6ba9773d90269aa256e8b9818d0`.
Các file mã/skill của gói vẫn original/MIT. Chỉ đường dẫn model và ba file
`ui/vendor/` ghi ở mục dưới được allowlist cho provenance third-party; file thứ
ba khác bị từ chối.


### Thư viện đồ thị của giao diện local-memory

Hai tệp trong `packs/tools/local-memory/ui/vendor/` là bản tác giả đã đóng gói,
không sửa đổi, chỉ chạy trong trình duyệt khi mở lệnh `ui`.

| Component | Upstream URL | Pinned Commit SHA | License | Notice / Modifications |
| --- | --- | --- | --- | --- |
| force-graph 1.52.1 (`force-graph.min.js`) | https://github.com/vasturiano/force-graph | Commit chưa rõ; SHA-256 file `dd7ed6871d5d715c1bf3d06281a652c9c77e613f445f31a48778e6ec07f46173` | MIT, gộp thư viện MIT, ISC, BSD-3-Clause, Apache-2.0 | Không sửa đổi. |
| 3d-force-graph 1.81.9 (`3d-force-graph.min.js`) | https://github.com/vasturiano/3d-force-graph | Commit chưa rõ; SHA-256 file `f54d75f722e45f7b43c14987ec7024d44b4e64a5aa58c410c97e047b50953729` | MIT, gộp thư viện MIT, ISC, BSD-3-Clause, Apache-2.0 | Không sửa đổi; gồm three.js. |

Trong hai gói có dompurify 3.5.2 cấp phép "MPL-2.0 OR Apache-2.0"; dự án này
dùng theo **Apache-2.0**. Các thư viện còn lại là MIT, ISC hoặc BSD-3-Clause.
Phiên bản từng thư viện, thông báo bản quyền và toàn văn giấy phép nằm trong
[`ui/vendor/NOTICES.txt`](packs/tools/local-memory/ui/vendor/NOTICES.txt), được
chép cùng gói khi cài.

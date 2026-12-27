# 10 cạm bẫy AI cho IT BA — HomeCare Booking

Toàn bộ tình huống dưới đây là giả lập trong cổng đặt lịch bảo trì thiết bị gia dụng.

1. **Tự đặt SLA và phí hủy**
   Tình huống (HomeCare): Yêu cầu HomeCare chỉ nói “xác nhận nhanh”.
   AI làm sai: AI tự đặt SLA 30 phút và phí hủy 100.000 VND.
   Hậu quả: Đội triển khai hiểu nhầm đó là quy tắc đã được duyệt.
   Lớp chặn trong `ba-ai-os`: ba-requirement-spec giữ Open Questions & Assumptions; Safety Floor chặn bịa số.

2. **Kết luận backlog sạch khi thiếu coverage**
   Tình huống (HomeCare): Export HomeCare thiếu owner hoặc chỉ trả trang đầu.
   AI làm sai: AI coi không thấy lỗi là không có lỗi.
   Hậu quả: Bỏ sót item chưa phân công và AC trống ở trang sau.
   Lớp chặn trong `ba-ai-os`: Semantic Contract và ba-backlog-audit kiểm audit_ready, missing_fields và pagination_complete; báo Không đánh giá được.

3. **Ghi hàng loạt khi chưa duyệt**
   Tình huống (HomeCare): Người dùng chỉ yêu cầu xem lỗi backlog HomeCare.
   AI làm sai: AI tự gán owner hoặc đổi trạng thái nhiều item.
   Hậu quả: Trạng thái bên ngoài lệch khỏi ý định của nhóm.
   Lớp chặn trong `ba-ai-os`: Safety Floor tách Read/Plan và Write; audit v1.0 chỉ báo cáo, intake chờ duyệt payload.

4. **Làm mềm nghĩa vụ khi trau chuốt**
   Tình huống (HomeCare): AC HomeCare ghi “phải xác nhận trong <= 30 phút”.
   AI làm sai: AI đổi thành “nên xác nhận trong khoảng 30 phút”.
   Hậu quả: Điều kiện nghiệm thu trở thành gợi ý không đo được.
   Lớp chặn trong `ba-ai-os`: Spec-Lock kiểm token theo từng ID, chặn đổi modality, toán tử, số và từ làm mềm mới.

5. **Đoán nguyên nhân từ phiếu hỗ trợ**
   Tình huống (HomeCare): Phiếu HomeCare ghi mất lịch sau đổi giờ, “chắc do database chậm”.
   AI làm sai: AI đặt root cause là database chậm dù chưa có log.
   Hậu quả: Đội sửa sai chỗ và bỏ qua lỗi luồng đặt lịch.
   Lớp chặn trong `ba-ai-os`: ba-work-item-intake tách observations và hypotheses; nguyên nhân chưa kiểm chứng giữ unknown.

6. **Dữ liệu demo lặp và gãy FK**
   Tình huống (HomeCare): Demo HomeCare cần khách, kỹ thuật viên và đơn bảo trì.
   AI làm sai: AI lặp cùng tên và tạo đơn tham chiếu khách không tồn tại.
   Hậu quả: Desk Check thất bại hoặc không lộ các tình huống khác nhau.
   Lớp chặn trong `ba-ai-os`: ba-verify-and-demo gọi factory theo thứ tự bảng cha trước; SQLite bật FK/CHECK và dùng dữ liệu vi_VN đa dạng.

7. **CSV tiếng Việt mất dấu**
   Tình huống (HomeCare): Ma trận testcase HomeCare được mở bằng công cụ bảng tính.
   AI làm sai: AI xuất CSV thiếu UTF-8 BOM.
   Hậu quả: Tên khách và bước kiểm thử bị hiển thị sai, khó đối chiếu.
   Lớp chặn trong `ba-ai-os`: CSV xuất với utf-8-sig; kiểm thử byte BOM trên backlog và dataset/matrix.

8. **Quên quyết định đã chốt**
   Tình huống (HomeCare): ADR-001 HomeCare chọn khung giờ còn chỗ.
   AI làm sai: AI đề xuất giờ tự nhập như thể chưa có quyết định.
   Hậu quả: Phạm vi đổi âm thầm, tài liệu sau mâu thuẫn tài liệu trước.
   Lớp chặn trong `ba-ai-os`: ba-weekly-status đọc STATUS, facts và ADR bằng local-memory; dẫn quyết định trước khi đề xuất đổi.

9. **Trigger quá dày khi cài hơn 25 skill**
   Tình huống (HomeCare): Workspace HomeCare gom hơn 25 skill có mô tả chung chung.
   AI làm sai: AI gọi skill báo cáo tuần khi người dùng muốn audit từng ID.
   Hậu quả: Output sai loại dù nội dung nghe hợp lý.
   Lớp chặn trong `ba-ai-os`: Core giữ đúng 10 skill có trigger và Not for; routing eval dùng dev/held_out và kiểm init theo CORE_SKILLS.

10. **Nhầm cài local với inference local**
   Tình huống (HomeCare): HomeCare cài CLI Python và skill vào máy thử.
   AI làm sai: AI nói mọi prompt đều chạy trên máy vì tool được cài local.
   Hậu quả: Người dùng có thể đưa dữ liệu chưa được phép lên cloud AI.
   Lớp chặn trong `ba-ai-os`: README và walkthrough phân biệt tool offline với cloud inference; chỉ dùng dữ liệu giả lập cho demo.


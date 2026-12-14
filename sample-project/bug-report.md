# Phiếu hỗ trợ giả lập — Mất lịch sau khi đổi khung giờ

Khách thử nghiệm Nguyễn An đặt bảo trì máy giặt, chọn khung 09:00–11:00 ngày
2026-12-01. Khi vào Chi tiết lịch, chọn Đổi lịch sang 13:00–15:00 và bấm Lưu,
giao diện báo “Đã cập nhật” nhưng danh sách Lịch của tôi không còn đơn HC-DEMO-01.
Tải lại trang hai lần vẫn không thấy; chưa có log phía dịch vụ hoặc ảnh database.

Môi trường quan sát: trình duyệt thử nghiệm trên máy tính; phiên bản ứng dụng
chưa ghi nhận. Mới quan sát một phiên; tần suất và phạm vi khách bị ảnh hưởng chưa rõ.
Kỳ vọng của người báo: đơn vẫn hiển thị với khung mới hoặc có thông báo lỗi rõ ràng.

Nhân viên hỗ trợ đoán “chắc do database chậm”. Đây là giả thuyết chưa kiểm chứng,
chưa được ghi làm root cause. Cần đối chiếu log và kiểm tra trùng trong backlog.csv.
Chưa chỉ định owner, severity hoặc deadline. Yêu cầu hiện tại chỉ là nháp một ticket.

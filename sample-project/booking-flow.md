# Sơ đồ quy trình đặt lịch HomeCare (dữ liệu giả lập)

```mermaid
flowchart TD
  start([Bắt đầu]) --> create[Tạo yêu cầu đặt lịch]
  subgraph KH[Khách hàng]
    create
  end
  subgraph DP[Điều phối viên]
    assign[Phân công kỹ thuật viên]
  end
  create -->|Còn kỹ thuật viên| assign
  create -->|Khách hủy trước giờ hẹn| cancelled[Đã hủy lịch]
  assign --> confirm[Gửi xác nhận lịch hẹn]
  confirm --> done([Kết thúc])
  cancelled --> done
```

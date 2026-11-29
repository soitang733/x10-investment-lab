# Rà soát thiết kế và motion — 24/11/2026

## Vấn đề đã sửa

Khoảng trắng dưới biểu đồ tổng quan xuất hiện vì cột biểu đồ bị khóa 340 px trong khi cột Sổ lệnh + Độ rộng cao hơn. Grid dùng `align-items: start`, vì vậy phần nền trang bị lộ ra ở đáy cột trái.

Bản sửa dùng grid stretch và biến panel biểu đồ thành flex column. Vùng chart có cơ sở 340 px nhưng được phép giãn tới đúng chiều cao cột phải; `ResizeObserver` của chart tự cập nhật canvas. Kết quả kiểm tra tại viewport 1076 px:

- Panel biểu đồ: 624,31 px.
- Cột Sổ lệnh + Độ rộng: 624,31 px.
- Chênh lệch đáy hai cột: 0 px.
- Vùng chart sau co giãn: 397,14 px.

## Motion được bổ sung

- Phản hồi hover/nhấn cho nút và thành phần thực sự có thể bấm.
- Ripple nhẹ cho hành động chính; không áp dụng cho segmented control.
- Reveal ngắn khi đổi workspace và khi danh sách nhận phần tử mới.
- Shimmer cho trạng thái đang tải.
- Flash nền ngắn khi giá/chỉ số thay đổi; không count-up số tài chính và không animate nến.
- Trạng thái focus-visible rõ ràng cho bàn phím.
- Disclosure, notice và hàng bảng có chuyển trạng thái nhẹ.
- Toàn bộ motion được vô hiệu gần như tức thời với `prefers-reduced-motion: reduce`.

Thiết kế tham khảo cách tiếp cận của Motion và AutoAnimate, nhưng triển khai bằng Web Animations API/CSS tại chỗ để không thêm dependency runtime cho ứng dụng Python thuần.

## Xác minh

- `handoff/checks/motion-design5-20261124/receipt.json`: đạt kiểm tra baseline hai cột, ripple, reduced motion và mobile 390 px.
- `handoff/checks/live-motion-final-20261124/receipt.json`: các màn SSI thật render sạch.
- `handoff/checks/browser-motion-final-20261124/receipt.json`: luồng trình duyệt 18 bước đạt, không có lỗi trang.

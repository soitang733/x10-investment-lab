# Rà soát tên và phạm vi chức năng X10

Ngày rà soát: 23/11/2026. Đối chiếu các hướng gợi ý tại mục 3 của đề Word với nội dung đang có. Tên gọi mô tả chức năng thực tế; không phải tuyên bố đã xây đủ 14 sản phẩm gợi ý.

| Mục điều hướng sau sửa | Tiêu đề trang | Nội dung thực tế và liên hệ đề |
| --- | --- | --- |
| Nhịp thị trường | Nhịp thị trường | Chỉ số, biểu đồ, độ rộng, thanh khoản; hướng 1, làm bối cảnh cho quy trình nghiên cứu |
| Phân tích cổ phiếu | Phân tích cổ phiếu | Điểm FA/TA, điều kiện tín hiệu, nến, dữ liệu SSI, tài chính; thẩm định mã sau bộ lọc của hướng 2 |
| Bộ lọc cổ phiếu | Bộ lọc cổ phiếu | Lọc, sắp xếp, so sánh, theo dõi mã; hướng 2. Dòng tiền nước ngoài và phát hiện bất thường nằm trong phần phân tích mở rộng, liên hệ hướng 5 và 6 |
| Thanh khoản & sổ lệnh | Thanh khoản và sổ lệnh | Spread, spread tương đối, độ sâu ba mức, OBI và hấp thụ giả định; hướng 3 và 4. Không gọi OBI là dòng giao dịch đã khớp |
| Sức khỏe danh mục | Sức khỏe danh mục | Vị thế mô phỏng, phân bổ, tập trung, VaR/CVaR, tương quan và kịch bản; hướng 8, có phần cá nhân hóa của hướng 9 |
| Giao dịch mô phỏng | Giao dịch mô phỏng | Kiểm tra vốn/khối lượng/thanh khoản, ghi lệnh mô phỏng, lịch sử; hướng 12. Không ngụ ý đặt lệnh thật |
| Xếp hạng & kiểm thử | Xếp hạng và kiểm thử chiến lược | Xếp hạng X10, quy tắc gốc, kết quả theo giai đoạn và chất lượng dữ liệu; chiều sâu phân tích của hướng 2, không phải trình tạo chiến lược tùy ý |
| Chênh lệch phái sinh | Chênh lệch phái sinh – cơ sở | So hợp đồng tương lai chỉ số (VN30, VN100) với chỉ số cơ sở trên cặp giá phù hợp; hướng 10. Loại trừ HĐTL trái phiếu, hiển thị Premium/Discount và Hội tụ/Phân kỳ |
| Cảnh báo thông minh | Cảnh báo thông minh | Ngưỡng người dùng, sự kiện, lọc, trạng thái đã đọc và giới hạn tần suất; hướng 7. Không tự nhận dùng học máy |
| Trợ lý thị trường | Trợ lý giải thích thị trường | Gemini/Tavily giải thích tín hiệu và tin có nguồn khi được yêu cầu; hướng 14, không thay mô hình tài chính |
| Phương pháp & kiểm chứng | Phương pháp & kiểm chứng | Công thức, độ phủ/nguồn, đối chiếu số học và báo cáo theo giai đoạn; yêu cầu xuyên suốt về khả năng giải thích và kiểm chứng |

## Các điểm đã sửa đồng bộ

- Tên trang và tên menu tập trung ở danh sách `views` trong `web/platform.js`; cho phép tên menu ngắn hơn tiêu đề trang. Bỏ các chỗ trong `product.js` và `research-workspace.js` ghi đè tên trang về tên cũ.
- Cập nhật menu mobile và tên sau khi thay đổi kích thước, không chỉ sidebar desktop.
- Đổi các tiêu đề tiếng Anh còn sót trong HTML như Market Pulse, Radar, Pre-Trade, Watchlist Alert và AI Research sang tên tiếng Việt sát chức năng. Giữ viết tắt tài chính có giải thích như FA/TA, OBI, HHI, VaR và CAGR.
- Sửa các nhãn liên quan trong từ điển tiếng Việt để nội dung được sinh động không quay về tên cũ.
- Trang chênh lệch hiển thị thêm VN30 cơ sở và giá hợp đồng tương lai từ cặp giá hiện có, bên cạnh chênh lệch và thời điểm. Mô tả dấu âm/dương và giới hạn số quy đổi năm. Không thay công thức, điều kiện độ mới, sai lệch thời gian hoặc xử lý ngày đáo hạn.
- Lọc mốc thời gian lặp trong phần vẽ lịch sử chênh lệch. Một mốc duy nhất được trình bày là một quan sát và ẩn đồ thị diễn biến; không nối các bản ghi cùng thời điểm thành lịch sử giả. Đây là xử lý hiển thị, không sửa dữ liệu lưu trữ.
- Giữ các route và ID hiện có như `#derivatives`, `#market`, `#strategy`; liên kết cũ và handler vẫn hoạt động.

## Các giới hạn không che giấu bằng đổi tên

Không tạo thêm menu “Bộ công cụ Python cho NEO API” khi dự án đang dùng SSI theo ngoại lệ người dùng đã xác nhận. Bộ thu và lưu dữ liệu là hạ tầng hiện có; lần rà này không công bố nó như một sản phẩm ghi dữ liệu độc lập đạt đầy đủ hướng 11 hay một SDK hoàn chỉnh theo hướng 13. Các trang danh mục, mô phỏng và cảnh báo vẫn có yêu cầu đăng nhập; kiểm tra tên không bỏ qua điều kiện bảo vệ dữ liệu.

## Bằng chứng kiểm tra

`handoff/checks/navigation-names-v1/receipt.json` ghi tên menu, tiêu đề, tiêu đề con và yêu cầu đăng nhập của đủ 11 trang. Kiểm tra thêm tên trong menu mobile, chuyển về desktop, tiêu đề Bộ lọc không bị ghi đè, cặp giá và chênh lệch giữ đúng giá trị API. Có ảnh desktop/mobile của trang chênh lệch.

`handoff/checks/operator-names-v1/receipt.json` xác nhận các luồng khám phá, so sánh, biểu đồ, tài chính và menu mobile vẫn chạy, không lỗi JavaScript/API trong luồng thử. `handoff/checks/research-v1/receipt.json` xác nhận trang phương pháp và các trường hợp đối chiếu sai/thiếu/lỗi API vẫn đạt sau đổi tên. `test_vi.js` đạt kiểm tra ổn định bản dịch và loại dữ liệu bí mật khỏi phần trình bày.

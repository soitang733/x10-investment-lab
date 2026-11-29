# Đối chiếu thiết kế X10 với đề đồ án cuối kỳ

Ngày đối chiếu: 23/11/2026. Nguồn yêu cầu: tài liệu Word `261BFF401101_261BFF401102_GPMUD1_DETHICUOIKY_DOAN.docx` do người dùng cung cấp. Đây là đối chiếu phạm vi sản phẩm và bằng chứng, không phải tự chấm điểm.

## Phạm vi đã xác nhận

Bài toán chính là giúp nhà đầu tư cá nhân sàng lọc cổ phiếu và kiểm soát rủi ro trước giao dịch mô phỏng. Quy trình sản phẩm gồm sàng lọc, thẩm định tín hiệu, đánh giá thanh khoản và mô phỏng. Bảng điện đóng vai trò bối cảnh thị trường; AI giải thích là tính năng bổ trợ.

Đề gốc yêu cầu NEO API là cốt lõi và nêu trần 50/100 nếu thiếu điều kiện này. Ngày 23/11/2026, người dùng xác nhận: “Giữ SSI — tôi có chấp thuận của giảng viên”. Vì vậy thiết kế tiếp tục dùng SSI, giữ Gemini/Tavily theo lựa chọn trước đó, không thêm NEO hoặc nhầm sang DNSE. Đây là xác nhận của chủ đồ án; phiên làm việc này không kiểm tra độc lập văn bản chấp thuận. Hồ sơ nộp cần thể hiện ngoại lệ này một cách trung thực.

## Các yêu cầu giao diện tại mục 6

| Yêu cầu của đề | Thiết kế và vị trí kiểm tra |
| --- | --- |
| Tên, mục tiêu, người dùng | X10 trên sidebar; khối “Sàng lọc cổ phiếu và kiểm soát rủi ro” nêu nhà đầu tư cá nhân trên Tổng quan |
| Cập nhật và kết nối | Thanh nguồn thể hiện trạng thái bộ thu, thời gian giao dịch gần nhất, ngày tín hiệu; trang Phương pháp tách độ mới khỏi trạng thái kết nối |
| Ít nhất 3 kết quả tổng hợp | Số mã đạt bộ lọc MUA, số mã TA sẵn sàng, số mã cần rà soát; đều lấy từ `/v1/summary` |
| Ít nhất 2 dạng trực quan hóa | Biểu đồ nến/khối lượng, bản đồ nhiệt, bảng xếp hạng, đồ thị/phân bổ danh mục theo dữ liệu tương ứng |
| Bộ lọc/lựa chọn | Bộ khám phá 704 mã, sàn/ngành/trạng thái FA, sắp xếp, so sánh; bộ lọc VN30/VN100 & chọn hợp đồng phái sinh; lựa chọn mã, chỉ số, khung nến |
| Giá trị phân tích | FA/TA và các cổng MUA, thanh khoản ba mức, OBI, mô phỏng, rủi ro danh mục; quy trình bốn bước có thể bấm thực hiện |
| Phương pháp và giới hạn | Trang `#method`, phần giải thích điểm X10 ở cổ phiếu, giả định/phí/giới hạn trong các công cụ hiện có |
| Dữ liệu thiếu và lỗi | Giá trị chưa biết giữ dấu trống, thiếu sổ lệnh không xuất kết quả kiểm chứng, lỗi đọc API có thể thử lại, không gọi sổ lệnh lưu trữ là giá mới |

## Logic tài chính và bằng chứng

Trang Phương pháp trình bày điểm tổng hợp 20% FA hiệu dụng và 80% TA cùng sáu cổng MUA của bộ máy gốc; không sửa các ngưỡng để tạo thêm tín hiệu. Không có mã đạt MUA vẫn là đầu ra có ý nghĩa.

Phép đối chiếu mới chỉ đọc `/v1/web/liquidity` và tính lại trên đúng ảnh chụp đó:

- Spread = giá bán tốt nhất − giá mua tốt nhất.
- Spread tương đối = spread / trung bình giá mua và bán tốt nhất.
- OBI = (tổng khối lượng mua − tổng khối lượng bán) / tổng khối lượng hai phía, theo ba mức lưu trữ.

Sai số tuyệt đối ≤ 1e-8 được coi là khớp số học. Thiếu dữ liệu trả về trạng thái chưa đủ, không được đánh dấu khớp. Biên bản JSON chứa mã, nguồn, thời gian, độ mới, mức giá và kết quả tính lại; không chứa tài khoản hay khóa. Đây là đối chiếu nhất quán công thức, không phải bảo đảm chất lượng giá hiện tại, kiểm thử độc lập thuật toán toàn diện hoặc chứng minh hiệu quả đầu tư.

Các giai đoạn 2019–2024, 2025 và 2026 được đọc từ báo cáo kiểm thử quá khứ hiện có, hiển thị cả kết quả bất lợi. Giữ lưu ý độ trễ thông tin, không nhìn trước, sai lệch sống sót và quá khớp. Không tự nhận đã có kiểm chứng ngoài mẫu hoàn hảo chỉ từ tên các giai đoạn.

## Đối chiếu khung chấm điểm

| Nhóm tiêu chí | Phạm vi thiết kế và triển khai |
| --- | --- |
| Vấn đề và giá trị 15 điểm | Mục tiêu rõ, người dùng cụ thể, luồng nghiên cứu thay vì chỉ bảng giá |
| API và dữ liệu 20 điểm | SSI theo ngoại lệ người dùng xác nhận; nguồn, thời điểm, độ phủ minh bạch. Thiết kế không thay thế bằng chứng thu thập/lưu trữ của backend |
| Phương pháp 20 điểm | Công thức, cổng tín hiệu, rủi ro, giả định và kiểm thử theo giai đoạn |
| Kỹ thuật 20 điểm | Mô-đun frontend riêng, API hiện có, không lộ khóa, xử lý lỗi, giữ bộ máy Python gốc |
| Trải nghiệm 10 điểm | Mục tiêu và kết quả tài chính được ưu tiên; bộ lọc/tab/mobile và các bước có hành động thật |
| Kiểm chứng 10 điểm | Đối chiếu công thức và xuất biên bản; kiểm thử dữ liệu sai, thiếu, điều hướng và hồi quy sản phẩm |
| Tài liệu và trình bày 5 điểm | Bản đối chiếu này hỗ trợ thuyết trình. Không thay báo cáo 8–12 trang, video hoặc hồ sơ chấp thuận nguồn |

## Kiểm tra thực tế

- `handoff/checks/research-v1/receipt.json`: mục tiêu và ba kết quả từ API, quy trình khám phá tới thẩm định, ba giai đoạn báo cáo, đối chiếu ba công thức và xuất JSON, cố ý sửa sai OBI, sổ lệnh thiếu, 390px sáng/tối và menu mobile.
- `handoff/checks/research-v1/public-formula-evidence.json`: biên bản công thức trên ảnh chụp SSI thật tại lúc chạy kiểm tra.
- `handoff/checks/operator-research-v1/receipt.json`: hồi quy khám phá, so sánh, biểu đồ phút/ngày, tài chính, menu mobile và không có lỗi JS/API trong luồng thử.

Tệp mới: `web/research-workspace.js`, `web/research-workspace.css`. Tệp tích hợp: `web/index.html`, `web/platform.js`, `web/product.js`, `web_platform.py`. Không thay chiến lược, sổ giao dịch, dữ liệu nguồn hoặc cấu hình provider. Không gửi lệnh tiền thật. Không tự khai có đủ số phiên WebSocket tối thiểu nếu chưa có bằng chứng thu thập tương ứng.

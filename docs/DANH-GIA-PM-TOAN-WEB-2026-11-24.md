# Đánh giá sản phẩm X10 Investment Lab — 24/11/2026

## Kết luận PM

X10 đã có một quy trình nghiên cứu có giá trị: tìm mã → thẩm định → kiểm tra thanh khoản → mô phỏng → theo dõi rủi ro. Nền trắng, thanh điều hướng xanh đậm, màu ngọc, biểu đồ nến và thanh tab cổ phiếu nên được giữ và hoàn thiện. Sản phẩm hiện phù hợp làm nguyên mẫu đồ án có chức năng; trải nghiệm chưa đạt mức một ứng dụng tài chính hoàn chỉnh để sử dụng hằng ngày.

Điểm yếu chính là cách chọn và trình bày thông tin. Nhiều vùng còn giống bảng xuất dữ liệu của bộ máy Python: số liệu có nhưng thiếu thứ bậc, đơn vị, ngữ cảnh và hành động tiếp theo. Thêm nhiều tính năng lúc này sẽ tăng độ rối nếu chưa xử lý nền giao diện và luồng cốt lõi.

Đây là đánh giá theo vai trò PM của Codex, không phải kết quả gọi một chuyên gia Claude bên ngoài hay nghiên cứu người dùng đã được thực hiện.

## Cơ sở đánh giá và giới hạn

- Đi trực tiếp 11 màn hình bản SSI tại localhost, đủ bốn tab cổ phiếu; chụp desktop 1440px và bốn trang mobile 390px. Không có lỗi JavaScript được ghi nhận trong lượt đi này.
- Các trang riêng tư được xem bằng tài khoản và dữ liệu tổng hợp ở server demo tách biệt: có vị thế, lệnh, watchlist và cảnh báo. Không lấy số demo để đánh giá chất lượng dữ liệu SSI hoặc hiệu quả đầu tư.
- Bộ đi thử demo đạt 18 bước, gồm mua mô phỏng, chuẩn bị bán, thông báo, phân tách tài khoản, chế độ sáng/tối và mobile. Đây là bằng chứng luồng hoạt động, không đồng nghĩa trải nghiệm đã tốt.
- Trợ lý AI: đánh giá giao diện nhập câu hỏi và cấu trúc luồng; chưa gửi câu hỏi tới Gemini/Tavily trong lượt này. Chưa đánh giá độ chính xác hoặc chất lượng trích dẫn của câu trả lời mới.
- Chưa có phỏng vấn người dùng, đo chuyển đổi, đo thời gian tải có kiểm soát hoặc kiểm tra accessibility toàn diện. Các nhận xét trực quan là nhận định chuyên môn dựa trên giao diện đã quan sát.
- Không sửa mã sản phẩm trong lượt đánh giá.

Thao tác đọc bổ sung: tìm FPT trả 3 kết quả liên quan; bật đủ dữ liệu FA còn 19 mã; chọn FPT/HDB mở được so sánh 253 phiên chung; mở được dòng tiền và bất thường; đối chiếu công thức spread/OBI trên snapshot lưu trữ khớp API, sai số bằng 0. Những kiểm tra này không chứng minh dữ liệu thị trường đang mới.

Bằng chứng: `handoff/checks/pm-review-20261124/receipt.json`, ảnh từng trang và `actions.json`; ảnh sau đăng nhập tại `handoff/checks/pm-private-20261124/pm-private-*.png`, biên nhận cùng thư mục. Không chứa danh mục người dùng thật.

## Đánh giá từng nhóm tính năng

| Tính năng | Phần ổn, nên giữ | Điểm cần làm tốt hơn | Quyết định PM |
|---|---|---|---|
| Nhịp thị trường | Có chỉ số, đồ thị, độ rộng, sổ lệnh, heatmap và mã nổi bật | Giới thiệu và hướng dẫn chiếm phần đầu; mobile phải cuộn qua hơn một màn hình mới tới chỉ số. Sáu chỉ số xếp 5+1 trên desktop gây khoảng trống. Nhiều khối trống tiếp tục kéo dài trang | Giữ dữ liệu; bố trí lại, giảm chiều cao phần đầu |
| Tìm kiếm mã toàn cục | Luôn nhìn thấy mã đang chọn và nút Phân tích | Chưa tạo cảm giác tìm kiếm nhanh; trang chuyên sâu thiếu cụm tên doanh nghiệp–sàn–giá–biến động rõ ràng. Cần bảo đảm mã đang chọn xuyên suốt mọi hành động | Dùng một cụm nhận diện mã thống nhất; gợi ý tìm kiếm và truy cập gần đây |
| Biểu đồ cổ phiếu | Nến thật, nhiều khung thời gian, công cụ/chỉ báo, link TradingView; thanh tab và nút AI đã có phân biệt | Phía trên có nhiều tầng banner/thẻ/ghi chú; thiếu giá và % thay đổi nổi bật cạnh tên mã. Đồ thị ngày mặc định hiển thị lịch sử dài khiến nến dày. Bảng tín hiệu đang dùng biểu tượng trạng thái trống lớn dù đã có kết quả | Giữ bộ biểu đồ; ưu tiên bố cục giao dịch và mặc định khoảng thời gian hữu ích |
| Điểm FA/TA và tín hiệu | Giải thích được các điều kiện không đạt; không tự biến WATCH thành BUY | FA 67,82 được trình bày nổi bật nhưng độ phủ chỉ 26,25% nằm sâu hơn. Điểm gốc, điểm hiệu dụng và điểm tổng hợp chưa dễ đối chiếu; thiếu thang /100 và ngày chốt ngay cạnh | Đặt độ phủ bên cạnh điểm; giải thích trọng số bằng thao tác ngắn, giữ nguyên bộ quy tắc |
| Tab Giao dịch SSI | Có tham chiếu/trần/sàn, giao dịch ngày, nước ngoài và sự kiện quyền | Nhiều ô số rời rạc; khó nhìn nhanh mua/bán ròng và sự kiện sắp tới; trộn sự kiện đã qua và sắp đến trong bảng | Nhóm giá–thanh khoản–khối ngoại; timeline sự kiện; các trường thiếu có lời giải thích tại chỗ |
| Tab Tài chính | Có ROE, ROA, biên lợi nhuận, tăng trưởng, định giá, BCTC năm/quý | Dãy thẻ 6+2 chưa cân; bảng dài một chỉ tiêu/một dòng không thuận tiện so sánh nhiều năm. Chưa thấy xu hướng doanh thu/LNST/dòng tiền bằng hình | Giữ chỉ tiêu; thêm đồ thị xu hướng và bảng nhiều kỳ theo cột, nêu rõ kỳ/nguồn |
| Báo cáo X10 | Có báo cáo định lượng và giải thích điều kiện | Vẫn mang phong cách tin nhắn dài, emoji và danh sách chữ; một số số dùng dấu phân cách kiểu Anh. Có dòng trống chung chung sau nội dung hoàn chỉnh | Chuyển thành kết luận ngắn, luận điểm, rủi ro và dữ kiện; chi tiết mở rộng; thống nhất định dạng số |
| Bộ lọc cổ phiếu | Có 704 mã, tìm kiếm, sàn/ngành, FA, sắp xếp, phân trang, chọn so sánh và theo dõi | Danh mục ngành quá dài và khác mức phân loại. Bộ lọc chưa thành các điều kiện đầu tư dễ hiểu. Mobile mở bảng chỉ thấy checkbox, thứ tự, tên mã; giá nằm ngoài vùng nhìn ban đầu | Ưu tiên cải tổ mobile và bộ lọc; bổ sung lưu cấu hình sau khi cấu trúc ổn |
| So sánh cổ phiếu | Có so sánh 2–4 mã theo các phiên chung, không bù giá thiếu | Cần khoảng thời gian nhanh, VN-Index làm chuẩn, bảng hiệu suất/rủi ro/độ phủ đi kèm. Chỉ một đường giá tương đối chưa đủ quyết định chọn mã nghiên cứu | Phát triển thành công cụ đối chiếu, không chỉ một biểu đồ |
| Dòng tiền, thống kê, bất thường | Đã có khu vực riêng; không phải toàn bộ dữ liệu đều thiếu | Đang ẩn trong một khối mở rộng rất rộng, khó biết bên trong có gì. Cần tách dòng tiền khối ngoại, thanh khoản và bất thường theo ý nghĩa | Hiện tóm tắt ngắn bên ngoài; mở chi tiết đúng nhóm khi người dùng chọn |
| Danh sách theo dõi | Lưu riêng theo tài khoản, có thể thêm mã từ phân tích/bảng lọc | Nằm sâu trên trang tổng quan; khi chưa đăng nhập vẫn dành diện tích lớn cho khung nhập và trạng thái trống. Chưa tạo được góc làm việc cá nhân nổi bật | Đưa vào ngăn bên hoặc vùng riêng gọn; hiển thị giá, thay đổi, tín hiệu và sự kiện liên quan |
| Thanh khoản và sổ lệnh | Có spread, OBI, ba mức và phép ước tính hấp thụ; có dấu thời gian | Sổ lệnh xếp sáu dòng MUA/BÁN khó quét hơn hai nửa đối xứng. Khối áp lực trống lớn; đầu vào vốn chưa định dạng tiền. Nhãn THIẾU/CŨ gộp hai tình trạng khác nhau | Dùng độ sâu hai phía và thanh OBI trung tính; giữ trạng thái/ngày rõ ràng, không tô dữ liệu cũ như cập nhật mới |
| Sức khỏe danh mục | Có tài sản, tiền, vị thế, VaR/CVaR, tập trung, stress và tương quan | Quan sát demo: phân bổ đang in object JSON vào ô bảng; tỷ trọng tiền mặt có thể hiện “1” thiếu %. Nhiều số rủi ro và ma trận thiếu diễn giải trực quan | Ưu tiên cao: biểu đồ phân bổ, thanh tỷ trọng, thẻ rủi ro có đơn vị và stress bằng tiền |
| Giao dịch mô phỏng | Có kiểm tra trước lệnh, ràng buộc và lịch sử; thay chiều giao dịch làm mất quyền xác nhận cũ | Kết quả pre-trade còn JSON, bảng rất dài. Trong demo sau chuẩn bị BÁN, bảng kết quả MUA cũ vẫn hiện; nút bị khóa đúng nhưng ngữ cảnh dễ hiểu sai. Ước tính theo sổ lệnh và giá khớp ledger cần phân biệt trực quan | Thiết kế luồng ba bước: nhập → kiểm tra → xác nhận; ẩn/đánh dấu kết quả hết hiệu lực ngay khi đổi đầu vào |
| Xếp hạng và kiểm thử | Đã có tăng trưởng tài sản, benchmark, drawdown và giới hạn mô hình; không cần thêm lại biểu đồ đã có | Nhiều thông tin kỹ thuật còn nằm trong bảng chung. Cần chú thích khoảng thời gian, ngày dữ liệu, CAGR vs lợi nhuận tích lũy, số lệnh và phí ngay tại thẻ | Hoàn thiện cách đọc, drill-down từng năm/giai đoạn và giao dịch; giữ kết quả xấu đúng thực tế |
| Chênh lệch phái sinh | Có VN30/VN100, chọn hợp đồng, xu hướng; giá ngày đã tách trạng thái với cặp khớp thời gian | Bảng khoảng 16 cột; mobile chỉ thấy mã/cơ sở/tên, không thấy chính chênh lệch. Thẻ kỳ gần chưa đặt ngày/loại dữ liệu rõ như bảng. Mô tả đầu trang vẫn dễ khiến người đọc áp điều kiện 5 giây cho cả giá đóng cửa | Biểu đồ và thẻ hợp đồng là chính, bảng chi tiết là phụ; cùng một quy ước dữ liệu tại thẻ, bảng, đồ thị |
| Cảnh báo | Lưu theo tài khoản, tạo ngưỡng, lọc, đánh dấu đọc, nhận thông báo | Quan sát demo: cột thao tác mang tên `_del`; ngưỡng phải nhập tỷ lệ thập phân, ví dụ 0.01. Quy tắc giá chỉ có tác dụng khi mã thuộc watchlist nhưng lời nhắc nằm sau khi lưu. Chưa có thao tác tạm dừng/chỉnh sửa rõ ràng | Sửa lộ tên kỹ thuật; nhập % trực tiếp; kiểm tra điều kiện trước lưu; thêm bật/tắt, sửa và thời hạn |
| Trợ lý thị trường | Có câu hỏi gợi ý và tách AI khỏi kết quả định lượng | Trang giống một form hơn trợ lý nghiên cứu; thiếu mã/ngữ cảnh đang hỏi nổi bật, lịch sử, câu hỏi tiếp và cấu trúc nguồn dễ kiểm tra. Một khung trách nhiệm lớn làm mất diện tích chính | Hội thoại có ngữ cảnh và câu trả lời có kết luận–dữ kiện–nguồn–giới hạn; chưa đánh giá chất lượng mô hình trong lượt này |
| Phương pháp & kiểm chứng | Có công thức, nguồn/độ phủ, đối chiếu API với phép tính và kết quả theo giai đoạn | Hữu ích cho đồ án nhưng quá nhiều nội dung nếu coi như phần bắt buộc trước mỗi thao tác. Nên hiện trợ giúp đúng chỗ và để trang này làm nơi tra cứu | Giữ; tổ chức mục lục, giải thích ngắn và tải biên bản cho người cần kiểm chứng |

## Các vấn đề phải xử lý trước

P0 ở đây là ưu tiên trải nghiệm của đợt hoàn thiện, không phải khẳng định sự cố bảo mật hay sai công thức mới.

1. **Dữ liệu chính trên mobile:** người xem bảng lọc phải thấy mã, giá, % thay đổi ngay; người xem phái sinh phải thấy hợp đồng, chênh lệch và mốc dữ liệu. Không bắt cuộn ngang mới thấy toàn bộ giá trị của tính năng. Vẫn có thể giữ bảng đầy đủ trong chế độ chi tiết.
2. **Dữ liệu dạng lập trình lộ trên giao diện:** bỏ `_del`, object JSON, số tỷ trọng thiếu %, số tiền không phân cách. Phân bổ, tác động lệnh và độ sâu phải thành thành phần trình bày riêng.
3. **Kết quả giao dịch không còn hiệu lực:** thay mã/chiều/vốn/số lượng thì phải xóa hoặc đánh dấu rõ kết quả cũ, khóa xác nhận và chỉ dẫn kiểm tra lại. Luồng bảo vệ hiện có cần được giữ.
4. **Ngữ cảnh nguồn/ngày và mẫu quan sát:** bản live quan sát có giá ngày 23/11 và snapshot sổ lệnh 20/11. Khu dòng tiền mở rộng có độ rộng 4 tăng/10 giảm/1 đứng, trong khi tổng quan có 515 mã cùng phiên. Cần ghi rõ mẫu và ngày thay vì để người đọc hiểu đều là toàn thị trường cùng thời điểm. Điều đó không tự chứng minh API hỏng, nhưng các bộ dữ liệu phải được nhận diện ngay tại nơi đọc. Với basis, thẻ tóm tắt phải phân biệt “đóng cửa ngày…” và “cặp giá lúc…”. Không che ngày dữ liệu để giao diện trông sạch.

## Hướng thiết kế thống nhất

- Giữ bảng điện nền sáng với thanh bên xanh đậm. Màu ngọc dành cho thao tác chính/trạng thái chọn, đỏ/xanh giá dành cho biến động; không dùng cùng một màu cho mọi ý nghĩa.
- Header trang tác nghiệp chỉ cần tên trang, mô tả một dòng và hành động. Đồ họa trang trí nên nằm ở trang giới thiệu hoặc rất gọn. Hiện banner lặp ở cả 11 trang; khu AI/cảnh báo còn có mảng xanh khác tông.
- Nội dung chính 14–16px; metadata nhỏ hơn nhưng phải dễ đọc. Số liệu dùng chữ số có độ rộng đồng đều; thống nhất VND/đồng/triệu/tỷ và dấu phẩy thập phân Việt Nam.
- Chốt một bộ quy tắc về khoảng cách, chiều cao ô, bán kính và trạng thái hover/focus/disabled cho cả app. Không tiếp tục vá từng trang bằng nhiều lớp CSS chồng nhau.
- Một thẻ chỉ số cần tên, giá trị, đơn vị, kỳ/ngày và ý nghĩa ngắn khi cần. FA thiếu phủ không được trông như điểm đầy đủ; số 0 thật phải khác chưa có dữ liệu.
- Dùng biểu đồ khi giúp hiểu nhanh: phân bổ danh mục, độ sâu sổ lệnh, doanh thu/LNST/dòng tiền, kỳ hạn phái sinh. Không thêm chart trang trí vào những nơi một con số và một hành động đã đủ.
- Trạng thái trống phải nói rõ: chưa đăng nhập, chưa tạo dữ liệu, thiếu lịch sử, không có kết quả theo điều kiện hay lỗi tải. Chỉ một câu cùng một CTA phù hợp; hạn chế khung rỗng vài trăm pixel.

## Bố cục đích cho ba màn hình quan trọng

**Tổng quan:** chỉ số → đồ thị và độ rộng/sổ lệnh → nhóm ngành/khối ngoại/mã nổi bật → watchlist cá nhân. Quy trình hướng dẫn thu gọn và có thể mở lại; không đứng trước toàn bộ dữ liệu mỗi lần truy cập.

**Cổ phiếu:** mã + tên/sàn + giá/% + mốc dữ liệu → điểm và độ phủ → thanh bốn tab → đồ thị + kết luận tín hiệu. Hành động tiếp: theo dõi, kiểm tra thanh khoản, hỏi AI theo mã, mô phỏng. Không mở lại mọi phần giới thiệu khi đổi tab.

**Danh mục:** NAV/lãi lỗ/tiền mặt → biểu đồ phân bổ + cảnh báo tập trung → bảng vị thế → stress/VaR/CVaR → tương quan/chi tiết phương pháp. Các con số phải giải thích được tác động bằng tiền, không chỉ đưa định nghĩa.

## Thứ tự thực hiện và tiêu chí nghiệm thu

| Đợt | Phạm vi | Điều kiện hoàn tất |
|---|---|---|
| 1 — Khả năng sử dụng và tin cậy | Bốn vấn đề P0, đơn vị, trạng thái trống và đăng nhập | 390px nhìn thấy giá/%/basis thiết yếu; không còn JSON hoặc tên trường kỹ thuật; thay đầu vào không thấy kết quả cũ như còn hiệu lực; mỗi giá/phép so sánh có đúng mốc dữ liệu |
| 2 — Thiết kế màn hình chính | Tổng quan, cổ phiếu, bộ lọc, hệ thống thẻ/bảng/form | Tổng quan desktop thấy chỉ số và phần đồ thị ngay vùng đầu; mobile thấy chỉ số trong màn hình đầu hoặc sát đó; cổ phiếu có khối giá rõ; không lặp banner chiếm chỗ |
| 3 — Trực quan hóa nghiệp vụ | Danh mục, thanh khoản, tài chính, phái sinh và báo cáo | Phân bổ và độ sâu đọc được bằng hình; bảng BCTC so được nhiều kỳ; basis phân biệt loại mẫu; người dùng tìm được kết luận mà không đọc hết bảng |
| 4 — Sử dụng hằng ngày | Bộ lọc lưu, watchlist cá nhân, so sánh có benchmark/rủi ro, cảnh báo sửa/tạm dừng, AI có lịch sử | Chạy trọn hai kịch bản dưới đây; kiểm tra riêng tư, phím bấm, lỗi API và mobile; có kiểm thử AI với câu hỏi thiếu dữ liệu trước khi chấm chất lượng |

Hai kịch bản nghiệm thu: (1) tìm FPT → đọc giá/ngày và tín hiệu/độ phủ → so với hai mã khác → lưu theo dõi → lập cảnh báo; (2) nhập lệnh giả định → xem tiền/phí/nguồn giá/rủi ro → xác nhận mô phỏng → thấy vị thế và stress danh mục. Mục tiêu đề xuất: người mới hoàn thành kịch bản 1 trong 3 phút và hiểu kết quả mô phỏng trước khi xác nhận; cần kiểm tra với người dùng, chưa phải thành tích đã đo.

Không nới cổng BUY, không tạo dữ liệu để làm đầy biểu đồ, không dùng số demo trang trí cho SSI, không bỏ cảnh báo chất lượng cần thiết và không đổi nguồn API đã chốt. Giữ SSI, Gemini và Tavily theo đúng vai trò hiện có.

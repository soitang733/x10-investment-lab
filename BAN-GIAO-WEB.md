# Bản hoàn thiện X10 Web

## Sửa sau phản hồi giao diện chưa đạt — mới nhất

Người dùng tiếp tục bác bỏ giao diện bằng ảnh màn cổ phiếu. Operator đã sửa trực tiếp, không gọi thêm provider và không gán các thay đổi này cho Claude: tăng cỡ chữ; bỏ nền lưới xám; khôi phục khoảng cách/viền khối; làm canvas lấp đúng khung; nhóm công cụ vẽ trong disclosure. Sửa `loadSSI()` không ghi đè trạng thái ẩn/hiện tab khi dữ liệu trả về muộn. Bản này là `layout-v2`, thay thế bản giao diện `claude-v1` đang dùng. Các hash Claude trước đó chỉ mô tả bản bàn giao lịch sử; không còn là hash mã đang phục vụ.

Kiểm tra trình duyệt thật: `handoff/checks/layout-v2/receipt.json` và ảnh 390/1280/1440px, sáng/tối; kiểm tra race tab SSI và mở/bật/tắt chỉ báo đều đạt. `handoff/checks/operator-layout-v2-product/receipt.json` đạt luồng khám phá/so sánh, biểu đồ phút/ngày, tab BCTC/SSI, menu di động. Không lỗi JS/API trong luồng đó. Không chứng nhận chất lượng thẩm mỹ thay người dùng. Web: http://127.0.0.1:8870/?v=layout-v2 .

## Bản hiện tại — Claude trực tiếp viết giao diện

Theo yêu cầu mới, đã cài skill chính thức `frontend-design` và `webapp-testing` từ `anthropics/skills` vào `.claude/skills`, giữ LICENSE của từng skill. Claude qua FableAI đã được nạp nội dung skill thật trong lượt này; các file được giữ trong dự án cho các lượt tiếp theo. Không có Claude Code CLI trong PATH; đây là luồng author qua API trong Paperclip, không giả nhận là một phiên Claude Code.

BAO-44 chạm giới hạn đầu ra, chưa có bộ file hoàn chỉnh. BAO-45 trả hai file CSS/JS; BAO-46 trả 16 patch sửa sau khi dựng thử. Một OLD-context của patch7 dùng `margin` thay vì `margin-bottom`; operator sửa phần khớp context duy nhất, giữ nguyên toàn bộ NEW code của Claude. Giao diện đang chạy dùng `web/claude-design.css` và `web/claude-design.js`, khớp SHA-256 nguồn do Claude trả. Operator chỉ nối asset/route và dịch nhãn sẵn có trước bước chuẩn hóa chữ; không tự sửa phần thiết kế trong hai file này.

Bằng chứng: `handoff/claude-author/27d3bcaf-845a-49d6-832b-91883ba2031e/` có submission, raw text, nguồn trước/sau, giải trình context, preview, application và served-authorship. `operator-claude-design-v2` dùng SSI thật đạt, không JS/API error, mobile390px không tràn, ô heatmap tối thiểu44×60px; `operator-browser-v20-claude-design` đạt18bước hồi quy tài khoản/watchlist/cảnh báo/mô phỏng. Giữ nguyên74fileZIPgốc.

Mở bản mới: `http://127.0.0.1:8870/?v=claude-v1`. Skills đã sẵn cho các lượt tác giả tiếp theo. BAO-46 đã ghi nhận hoàn tất giao mã/tích hợp sau khôi phục patch; không đồng nghĩa user đã duyệt thẩm mỹ hoặc sản phẩm đã phát hành công khai.

## Thiết kế sản phẩm v2 theo yêu cầu PO/PM

Đã nghiên cứu CMC, CoinGecko, TradingView và MiQuant theo link/ảnh người dùng cung cấp. Tham khảo cách tổ chức thông tin; không dùng mã nguồn, nhận diện, ảnh hoặc nội dung của họ trong X10. Bản riêng X10 dùng màu chàm, trang đầu có biểu đồ thật, chỉ số, sổ lệnh và bản đồ nhiệt; có bộ khám phá 704 mã, bộ lọc, phân trang, biểu đồ 21 phiên và so sánh 2–4 mã trên ngày giao dịch chung. Trang mã được chia tab và có nến phút/ngày. Màn hình nhỏ có menu công cụ riêng; đổi theme giữ nguyên tab đang xem.

Bản thiết kế PO/PM, hành trình người dùng, phạm vi triển khai và cổng phát hành: `handoff/X10-PRODUCT-V2.html`. Source mới: `web/product.js`, `web/product.css`, `x10web/discovery.py`; không thay bộ máy tín hiệu hoặc 74 file ZIP gốc.

Kiểm chứng: `operator-v17-product-final` đạt 96 Python tests và các kiểm tra JS; sau tối ưu truy vấn, bốn test read model được chạy lại và đạt. `operator-browser-v19-product-regression` đạt 18 bước tài khoản/watchlist/paper/cảnh báo và cách ly dữ liệu. Các lượt `operator-product-v4`, `v5-final`, `v6-indexed`, `v7-mobile-polish` dùng SSI thật đạt biểu đồ, bảng khám phá, so sánh, tab và mobile. V6 ngay sau khởi động lại: 1671ms trên máy này; truy vấn 704 mã/14.784 điểm sparkline được đo 0,094 giây, không quét lại 1,2 triệu hàng. Không dùng số đo localhost làm cam kết SLA công khai.

Claude trong Paperclip: BAO-41 (PO) và BAO-42 (UX) có phản hồi và canary xác nhận nhận đủ brief. Đã nhận góp ý ưu tiên mã khớp chính xác; bác nhận định FA-ready thấp nghĩa là không có báo cáo: kho có báo cáo năm 704 mã, quý 689 mã, trong khi FA-ready là tiêu chí đầy đủ để chấm điểm. BAO-43 đã gọi provider nhưng không có văn bản trả về, được ghi `blocked`; không coi là đã nghiệm thu, không gọi lặp có phí. Ba lượt sản phẩm đã dùng theo yêu cầu mới; trần tổng 90 USD/120 lượt giữ nguyên, allowance chạy điều phối đã trả về mức cũ.

Đây là bản sản phẩm chạy và kiểm thử cục bộ. Phát hành công khai còn phải qua các cổng dữ liệu, vận hành, tải và phục hồi được ghi trong tài liệu thiết kế; không tự nhận đã triển khai production công khai.

Theo yêu cầu mới nhất, đã bỏ banner ngoài giờ trên bản SSI. Giao diện hiển thị tiếng Việt, giữ giờ ghi nhận giá; các kiểm tra độ mới của giá và sổ lệnh trước giao dịch mô phỏng vẫn hoạt động.

Bổ sung hồ sơ SSI, tham chiếu/trần/sàn, tổng hợp giao dịch và khối ngoại theo ngày, sự kiện quyền, nến phút và tải CSV giá SSI. Phái sinh hiển thị cặp VN30–hợp đồng gần nhất cùng thời điểm khi không có cặp mới, không biến lịch sử thành tín hiệu đang hiệu lực. Biểu đồ gốc có màu sáng/tối và ngày tiếng Việt; tab TradingView mở rộng đã được kiểm tra tải iframe và canvas thật.

Gemini và Tavily được giữ lại. Ngữ cảnh AI dùng ảnh chụp SSI và kho phân tích X10; không gọi lại luồng giá DNSE của dự án cũ. Dữ liệu BCTC vẫn từ kho lịch sử đã nhập, được ghi rõ trên màn hình; không gắn nhãn SSI cho kho đó.

Bằng chứng mới: `operator-v15-ssi-final` đạt 92 kiểm thử Python và kiểm tra JavaScript; `operator-browser-v16-chart-polish` đạt 18 bước tài khoản, watchlist, mô phỏng, cảnh báo, cách ly dữ liệu và màn hình 390px. `operator-live-v11-ssi-ai` có câu trả lời Gemini thật trong 7184ms, ba nguồn Tavily, tài khoản thử đã dọn. Lượt live UI cuối được lưu trong `handoff/checks/`; giữ nguyên các receipt thất bại để đối chiếu.

Lượt SSI cuối: `operator-live-v14-ssi-release` đạt sáu màn hình thật, bảng bốn hợp đồng có basis và giờ cặp giá, TradingView bảy canvas, không lỗi JS, không tràn ngang ở 390px. `ssi-export-release.json` xác minh tải CSV FPT HTTP 200, 380 phiên tới 20/11/2026. API tệp Parquet tùy chọn hiện trả HTTP 400, nên CSV lấy từ nến ngày và tổng hợp ngày SSI đã lưu, không trộn dữ liệu seed vào tệp.

Đồng bộ phiên 20/11/2026 hoàn tất 704/704 mã trong 523,41 giây, không lỗi tải mã, 17 mã tải sâu lại, không seed lại. Kho có 1.238.607 dòng giá và 2.043 phiên chỉ số; tín hiệu 704 mã, FA sẵn sàng 19, TA sẵn sàng 696; backtest không cũ so với kho. Các mã chưa giao dịch đủ lịch sử không được bịa dữ liệu để nâng độ phủ.

Thẩm định Claude chưa được coi là hoàn tất: đã tìm và sửa lỗi bộ gửi dùng mô tả task bị Paperclip cắt còn 1200 ký tự. Cần lượt review mới sau sửa; hạn mức hiện có là tám lượt có phí/ngày và đã dùng hết ngày 20/11. Xem `handoff/CLAUDE_REVIEW.md`.

Mở `MO-X10.cmd` trong thư mục dự án hoặc truy cập **http://127.0.0.1:8870** khi server đang chạy. Tạo tài khoản web để lưu watchlist, danh mục và cảnh báo; không cần Telegram. Dữ liệu SSI và cấu hình AI hiện có đã được nối phía server.

## Các luồng đã có

| Màn hình | Sử dụng |
|---|---|
| Overview | Nhịp thị trường, tình trạng kho 704 mã, tín hiệu và watchlist |
| Stock Analysis | Tìm mã, biểu đồ và chỉ báo, FA/TA, tín hiệu, BCTC, sự kiện và báo cáo gốc |
| Market Intelligence | Độ rộng, chỉ số, khối ngoại, VN-Index và bất thường |
| Liquidity | Ba mức giá, spread, OBI và mô phỏng hấp thụ thanh khoản |
| Portfolio | Vị thế riêng, giá vốn, P&L, tỷ trọng, VaR/CVaR và stress |
| Trading Lab | Pre-Trade Check rồi xác nhận giao dịch mô phỏng; phiếu có hạn và dùng một lần |
| Strategy Lab | Xếp hạng, bộ máy gốc, danh mục mô hình và báo cáo backtest |
| Derivatives | VN30, hợp đồng còn hạn, ngày đáo hạn, basis và lịch sử |
| Alerts | Lọc, đánh dấu đã đọc, quản lý điều kiện và nhận cảnh báo qua WebSocket |
| AI Research | Gemini giải thích dữ liệu và Tavily cung cấp nguồn tham khảo khi gửi câu hỏi |

Chu trình thực hành: tìm FPT → xem Stock Analysis → thêm watchlist → xem Liquidity → nhập vốn và số lượng bội số 100 ở Trading Lab → kiểm tra → xác nhận mô phỏng → xem Portfolio → tạo cảnh báo. `Chuẩn bị bán` chỉ điền lệnh và buộc kiểm tra lại, không tự thực hiện lệnh.

## Bản sửa cuối

- Giữ nguyên 74 file nguồn ZIP, thuật toán tín hiệu và sổ paper gốc.
- Kiểm thử báo cáo dùng fixture cố định có nhãn mô phỏng; tái sử dụng nguyên các assertion gốc. File `test_stock_report.py` đọc kho thay đổi hàng ngày vẫn là kiểm thử snapshot lịch sử; hai giá trị P/E cũ không được sửa để giả tạo kết quả đạt.
- Giá thiếu, điều kiện TA chưa có và FA chưa đủ dữ liệu hiện rõ; phản hồi BCTC đến chậm không được ghi đè mã vừa chọn.
- Lỗi AI timeout/kết nối/giới hạn tần suất có thông báo riêng, không lộ chẩn đoán nội bộ.
- Chuẩn bị lệnh bán xóa phiếu kiểm tra cũ; số lượng sai lô hoặc vượt mức đã kiểm tra có hướng dẫn sửa.
- Chế độ DEMO có schema phù hợp các API đọc gốc. Kiểm tra trình duyệt bắt cả HTTP 5xx, không chỉ lỗi JavaScript.
- Hàng đợi HTTP đáp ứng các bảng tải đồng thời; 32/32 yêu cầu đọc đồng thời đạt.
- Pipeline từ chối ghép lịch sử không có overlap hoặc hệ số không nhất quán; tái tỷ lệ cần ít nhất ba quan sát, thử tải sâu lại trước khi công bố.

## Bằng chứng

- `handoff/checks/operator-v12-web-release`: 81 kiểm thử Python đạt, JS syntax và chart tests đạt.
- `handoff/checks/operator-v13-http-release`: 23 kiểm thử web đạt sau bản sửa HTTP.
- `handoff/checks/operator-browser-v8-web-release`: 17 bước Edge DEMO đạt; không JS/network/HTTP5xx, cleanup xác minh.
- `handoff/checks/operator-browser-v9-web-complete`: 18 bước đạt, gồm chuẩn bị bán, số lượng lô, dữ liệu thiếu và chuyển mã; không JS/network/HTTP5xx, cleanup xác minh.
- `handoff/checks/operator-live-v8-web-diagnostic`: API và sáu màn hình SSI live đạt sau bản sửa, backtest đồng bộ; bản thử trước có lỗi transport được giữ nguyên.
- `handoff/checks/operator-live-v6-ai-real`: câu trả lời AI thật HTTP 200, 1744 ký tự, hai nguồn; không gọi lại AI có phí chỉ để lặp bằng chứng.
- `handoff/source-audit.json` và `handoff/CLAUDE_REVIEW.md`: audit nguồn gốc và đối chiếu review Claude BAO-33 đến BAO-37.

## Phạm vi dữ liệu

Kho EOD có 704 mã; stream realtime có rổ VN30 và hợp đồng đã khám phá, không phải 704 mã đồng thời. FA đủ dữ liệu hiện 19 mã, các mã còn lại vẫn giữ trạng thái thiếu dữ liệu thay vì bịa số. Nguồn lịch sử gồm SSI và dữ liệu seed đã ghi provenance. Không dùng trạng thái kết nối để thay độ mới từng mã; sau giờ giao dịch, giá/basis cũ vẫn được gắn nhãn cũ.

Đây là công cụ phân tích và mô phỏng. Backtest không chứng minh lợi nhuận tương lai; không có lệnh tiền thật. NEO chưa được triển khai vì người dùng đã chọn SSI. Phạm vi này phải được mô tả đúng khi trình bày sản phẩm.

## Vận hành

```powershell
.\start-x10.ps1 -Live -Background
.\stop-x10.ps1
.\configure-ai.ps1 -Status
```

Credential SSI/AI lưu mã hóa Windows DPAPI cho user hiện tại, không đưa vào frontend hoặc tài liệu. Không chia sẻ `.local-run`, database tài khoản `web_platform.sqlite`, ledger trong `web_accounts`, hoặc credential mã hóa khi chuyển mã cho người khác. Xem `RUN_X10_LOCAL.md` cho pipeline và cấu hình chi tiết. Bản live trên máy dùng kho vận hành; `START-DEMO.cmd` dùng dữ liệu mô phỏng riêng.

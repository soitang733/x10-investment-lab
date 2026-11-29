# Thẩm định sản phẩm X10 Investment Lab ngày 23 tháng 11 năm 2026

## Kết luận

X10 đã có nguyên mẫu chạy được với nhiều chức năng tài chính thực: sàng lọc, tín hiệu có điều kiện, độ sâu và OBI, rủi ro danh mục, mô phỏng, cảnh báo, kiểm thử quá khứ và giải thích có nguồn. Phần thiếu quan trọng nhất hiện nằm ở tính nhất quán dữ liệu và vận hành, không phải số lượng menu.

Chưa nên coi bản hiện tại là sản phẩm production hoàn chỉnh hoặc tuyên bố đã tận dụng tối đa SSI. Cần sửa các lỗi dữ liệu/hiển thị xác định được, hoàn thiện cơ sở VN30/VN100, rồi mới mở rộng trải nghiệm và tính năng. Đợt này là nghiên cứu và thẩm định; không sửa mã chức năng, đổi cấu hình provider, gọi AI trả phí hay gửi lệnh giao dịch.

## Phạm vi và bằng chứng

- Đọc đề Word và các bản đối chiếu trong `docs/`; giữ SSI theo xác nhận của người dùng rằng giảng viên chấp thuận ngoại lệ NEO, giữ Gemini/Tavily.
- Đọc mã frontend, adapter SSI, bộ thu/lưu, công thức, cảnh báo, pipeline và cấu hình chạy/triển khai.
- Gọi API công khai của ứng dụng, kiểm tra mẫu 12 mã/chỉ số, không đọc tài khoản cá nhân.
- Truy vấn SQLite bằng chế độ chỉ đọc, chỉ lấy thống kê dữ liệu thị trường và tín hiệu.
- Tái hiện lỗi thứ tự nến trên một fixture tách biệt, không thay giá hay schema production.
- Chạy lại `python -m unittest test_ssi_v3 test_ssi_catalog test_discovery test_ai_bridge`: **24 kiểm thử đạt**. Các kiểm thử hiện có không bao phủ hết những khoảng trống mới phát hiện.
- Đối chiếu tài liệu Market Data/SDK/WebSocket SSI và danh mục hợp đồng hiện hành của VSDC. Không mở một phiên xác thực SSI mới để tránh ảnh hưởng phiên đang chạy.

Hai tệp bằng chứng chính: `handoff/checks/product-audit-2026-11-23/public-api.json` và `local-metadata.json`. Lần chụp API bắt đầu lúc 22:49 ngày 23/11/2026, UTC+7; đây là ngoài giờ giao dịch. Giá cũ không tự chứng minh mạng đang hỏng, nhưng việc REST đã có phiên mới trong khi kho phân tích chưa cập nhật là khoảng trống có thể quan sát được.

## Những phát hiện cần xử lý trước

### P0 Đồng bộ phiên phân tích với nguồn hiện có

**Bằng chứng:** năm chỉ số tổng hợp SSI có ngày 23/11/2026; tổng hợp FPT cùng ngày có giá đóng cửa 46.850 VND. Biểu đồ ngày, tín hiệu và backtest vẫn tới 20/11, giá FPT trong kho là 45.000 VND. Có 34 mã được lưu trong snapshot luồng; 0 giá nằm trong ngưỡng mới tại thời điểm chụp ngoài giờ. Trong 704 mã bộ lọc, chỉ 522 có quan sát biến động cùng ngày mới nhất của kho; 146 tín hiệu có lý do `STALE_PRICE`.

**Ý nghĩa:** người dùng có thể nhìn nhiều con số khác ngày trên cùng sản phẩm. Các nhãn thời điểm hiện có giúp tránh hiểu nhầm, nhưng không thay thế cập nhật dữ liệu đúng phiên.

**Việc cần làm:** lập lịch cập nhật EOD và tái tính tín hiệu/backtest sau khi phiên SSI hoàn tất; bù phiên bị bỏ lỡ sau lúc tắt máy; xác định phiên mới nhất từ dữ liệu nhà cung cấp thay vì suy theo ngày lịch; công bố trạng thái hoàn tất/thất bại của từng bước. Không ghi nến đang chạy thành EOD đã chốt.

**Nghiệm thu:** sau một phiên hoàn tất, biểu đồ, bộ lọc, tín hiệu và báo cáo cùng trỏ tới phiên đã xử lý; lỗi một phần có danh sách mã và lý do; không dùng dấu thời gian nhận tin để làm mới giá cũ.

### P0 Sửa trạng thái kết nối và kiểm tra khả năng phục hồi

**Bằng chứng mã:** `x10web/ssi_v3.py` chỉ coi `connected/open` là trạng thái kết nối, còn mọi giá trị khác thành `RECONNECTING`. SDK 3.3.2 trong `.runtime/ssi-v3-python/ssi_sdk/transport/reconnect.py` định nghĩa cả `reconnected` là kết nối lại thành công và `failed` là lỗi không tiếp tục tự nối. Nhãn hiện tại có thể sai ngay cả khi socket đã nối lại.

**Việc cần làm:** ánh xạ riêng connected/reconnected/disconnected/failed; tách trạng thái transport, thời điểm bản tin hợp lệ cuối và độ mới giá/sổ lệnh. SDK đã có cơ chế reconnect và khôi phục subscription, không cần viết lại toàn bộ; cần kiểm chứng tích hợp và quản lý vòng đời catalog dùng chung Auth khi xảy ra lỗi.

**Nghiệm thu:** giả lập đủ bốn sự kiện SDK, mất kết nối, token/phiên lỗi và phục hồi. Không kẹt nhãn “đang kết nối lại” khi SDK đã thành công hoặc đã thất bại hẳn.

### P0 Mở rộng phái sinh bằng mô hình cơ sở đúng

**Bằng chứng:** bộ thu mặc định lọc hợp đồng tiền tố `41I1`, chỉ subscribe chỉ số VNINDEX/VN30. `Handler.derivative_basis()` ghép mọi hợp đồng thuộc DER với VN30 và sinh tên hợp đồng VN30. API hiện trả bốn hợp đồng VN30. Trong cache master SSI đã có bốn mã `41I2` cùng bốn mã `41I1`; phần chỉ số chưa thu VN100. Danh mục VSDC hiệu lực 20/11/2026 liệt kê cả VN30 và VN100.

**Rủi ro:** chỉ thêm hợp đồng VN100 vào danh sách mà không sửa cách ghép sẽ tạo chênh lệch sai cơ sở. Đây là thay đổi dữ liệu và logic ghép, không chỉ đổi nhãn.

**Việc cần làm:** metadata `underlying_index`, ngày đáo hạn và loại hợp đồng; subscribe/lấy VN100; chọn VN30/VN100 trên giao diện; ghép đúng chỉ số, đơn vị và dấu thời gian. Menu chung có thể là “Chênh lệch phái sinh”, phần nội dung nêu rõ phạm vi hợp đồng tương lai chỉ số. Không đưa hợp đồng trái phiếu vào công thức F − VN30.

**Nghiệm thu:** test VN30 và VN100, chống ghép chéo, thiếu giá cơ sở, lệch giờ, hết hạn, cuộn kỳ hạn và ngày đáo hạn từ metadata xác thực; không tự suy ngày đáo hạn từ mã.

### P0 Sửa thứ tự nến trong nhánh dự phòng

**Bằng chứng tái hiện:** `history_rows()` trả các nến tăng dần theo ngày. Khi bảng giá chính không có mã, `chart_data()` lấy kết quả này rồi đảo ngược thêm lần nữa. Fixture hai phiên 19/11 và 20/11 trả thành 20/11 rồi 19/11; trường `ascending` trong bằng chứng là `false`.

**Ý nghĩa:** nhánh dự phòng có thể làm thư viện biểu đồ từ chối dữ liệu. Mã phổ biến có sẵn bảng chính không đi qua nhánh này nên các smoke test vẫn có thể đạt.

**Nghiệm thu:** mọi nhánh nguồn trả nến tăng dần, thời điểm duy nhất và giá hữu hạn; thêm test mã chỉ có cache, không có bảng chính, cache trống và chuyển mã khi đang tải.

### P0 Làm rõ yêu cầu chỉ dùng SSI đối với lịch sử

**Bằng chứng:** kho có 1.238.607 dòng giá: 100.326 mang nguồn SSI, 1.011.412 DNSE, 123.615 DNSE_SSI_ADJUSTED, 3.254 vnstock KBS. Luồng API mới dùng SSI; các dòng còn lại là lịch sử kế thừa, không phải bằng chứng ứng dụng đang gọi API DNSE.

**Điểm phải phân biệt:** “API thị trường đang dùng SSI” và “toàn bộ dữ liệu lịch sử đều lấy từ SSI” là hai tuyên bố khác nhau. Bản hiện tại chỉ đáp ứng tuyên bố thứ nhất. Tài liệu chạy đã nêu nguồn hỗn hợp; cần giữ cách diễn đạt nhất quán trong biểu đồ, AI và báo cáo.

**Việc cần làm:** nếu mục tiêu là toàn bộ lịch sử SSI, xây kho SSI riêng và chạy lại đánh giá, không ghi đè kho gốc để làm mất khả năng tái lập. Nếu chấp nhận archive, ghi rõ nguồn theo chuỗi/giai đoạn và phép tái tỷ lệ. Tài liệu OHLC SSI không tự chứng minh mọi chuỗi đã điều chỉnh; có probe trước đây cho FPT/SSI/VCB, nhưng cần đối chiếu rộng hơn quanh sự kiện quyền.

## Các phần chưa đủ sâu cho người dùng

| Ưu tiên | Phát hiện | Bổ sung hợp lý và tiêu chí kiểm tra |
| --- | --- | --- |
| P1 | FA READY chỉ 19/704, 685 mã thiếu độ phủ | Từ điển chỉ tiêu và báo cáo nguyên nhân thiếu theo mã/ngành/kỳ. Không đổi thiếu thành 0 hoặc hạ chuẩn để tăng READY. Độ phủ đúng quan trọng hơn đạt 100% |
| P1 | Danh sách dữ liệu SSI và kho nghiên cứu chưa cùng phạm vi | VGI có giá tổng hợp SSI 70.500 ngày 23/11 nhưng không có trong 704 mã và không có nến ngày ở cả hai endpoint thử; MSR cũng chưa có nến. Cần danh mục mã thống nhất và tải lịch sử theo yêu cầu; tách khả năng xem giá khỏi khả năng chạy FA/TA |
| P1 | Lịch sử sổ lệnh còn ngắn | Có 37.199 sự kiện trên một phiên 20/11 và 36 mã/chỉ số; nến REST có 6 phiên nhưng không thay lịch sử độ sâu. Thu đủ nhiều phiên phù hợp bài toán và lưu lịch/ngắt quãng/độ phủ; không nói chưa có 5 phiên dữ liệu nói chung |
| P1 | Chênh lệch lịch sử có mốc lặp | Frontend đã ẩn đồ thị khi chỉ có một thời điểm. API vẫn có trường hợp 200 bản ghi nhưng một mốc; cần lọc theo thời điểm giá trước giới hạn 200 và trước thống kê bất thường để tránh sai trọng số/cắt mất lịch sử thật |
| P1 | Bộ lọc mới có sàn/ngành/FA-ready và sắp xếp | Thêm ngưỡng thanh khoản, hiệu suất, điểm, độ phủ và lưu bộ tiêu chí theo tài khoản. Để riêng bộ lọc tùy chọn với các cổng tín hiệu gốc, không biến tùy chọn người dùng thành thay đổi mô hình không công bố |
| P1 | So sánh hiện thiên về đường lợi suất | Thêm bảng so sánh rủi ro/độ phủ/thanh khoản và benchmark cùng phiên; tiếp tục chỉ dùng ngày chung, không giữ giá điền chỗ trống |
| P1 | Backtest có chỉ số và bảng nhưng trải nghiệm phân tích còn hạn chế | Đường tài sản, drawdown, theo năm/giai đoạn, độ nhạy phí và trượt giá, số giao dịch. Công bố quy trình chọn tham số và kiểm tra ngoài mẫu phù hợp |
| P1 | Kết quả bất lợi cần được trình bày đầy đủ | Báo cáo hiện có CAGR giai đoạn 2026 của chiến lược khoảng −11,43%, benchmark −6,15%; đây là CAGR, không phải khẳng định mức lỗ đã thực hiện. Không chọn chỉ giai đoạn đẹp hay đổi mô hình để trang trí |
| P1 | Chưa có bản tổng hợp kiểm chứng toàn bộ lớp sản phẩm | JSON đối chiếu spread/OBI là kiểm tra nhất quán hữu ích, không thay kiểm chứng dữ liệu và chiến lược. Cần ma trận formula/API/provider, ca lỗi, nhiều mã/ngành/cơ sở và bộ dữ liệu tái lập |
| P2 | Dòng tiền/room mới chủ yếu ở bảng | Chuỗi mua/bán ròng theo phiên, bộ lọc nhóm mã và ngành, diễn giải room riêng với dòng tiền; tận dụng dữ liệu room và summary đã thu |
| P2 | Có thu giao dịch thỏa thuận/lô lẻ nhưng khai thác sản phẩm còn ít | Hiển thị tách riêng khi người dùng cần, kèm thời điểm và đơn vị; không cộng vào khối lượng khớp thông thường hoặc suy động cơ nhà đầu tư |
| P2 | Một danh sách theo dõi phẳng | Danh sách có tên, lưu bộ lọc, nhập/xuất mã và khôi phục lựa chọn; tăng tiện lợi trước khi thêm nhiều tab mới |
| P2 | Cảnh báo đã có nhưng trải nghiệm chưa hoàn thiện | Cho sửa/tạm dừng/hết hạn quy tắc, giải thích lần kích hoạt, giảm rung ngưỡng. Nếu cần nhận khi đóng web thì phải xây Web Push; Notification hiện gắn với phiên web đang hoạt động |
| P2 | Danh mục chủ yếu hình thành từ sổ mô phỏng | Cho nhập danh mục giả định bằng CSV hoặc thao tác tay; giữ nguồn và giả định giá vốn. Chưa cần gọi API tài khoản/giao dịch SSI thật |
| P2 | AI đã cấu hình, chưa kiểm định lại provider trong đợt này | Có guard và dẫn nguồn; cần bộ câu hỏi chuẩn về số liệu cũ/thiếu/xung đột, quota/timeout, trích dẫn sai, câu trả lời vượt dữ liệu. Trạng thái CONFIGURED không chứng minh mọi câu hỏi sẽ trả đúng |
| P2 | Đầu trang dày nội dung hướng dẫn | Có thể thu gọn mục giới thiệu/quy trình sau lần đầu, để biểu đồ và kết quả nghiên cứu xuất hiện sớm; giữ phương pháp và bằng chứng ở trang riêng |

## Khai thác SSI nên theo chiều sâu

Không cần gọi thêm mọi endpoint chỉ để tăng số lượng API. Hiện đã có nhiều nhóm Market Data và các kênh trade/quote/room/put/oddlot/market/index; giá trị còn thiếu là biến chúng thành lịch sử đáng tin và hành động có thể giải thích.

- **OHLC:** SSI công bố các khung 1m, 3m, 5m, 15m, 30m, 1h, 1d và phân trang; UI hiện chưa thể hiện hết. Ưu tiên dữ liệu liên tục, tải theo mã và xử lý phiên/gián đoạn trước khi thêm chỉ báo.
- **Sự kiện quyền:** lịch doanh nghiệp, cảnh báo trước ngày không hưởng quyền và dấu sự kiện trên biểu đồ; kiểm chứng cách giá điều chỉnh phản ánh từng sự kiện. Không coi endpoint sự kiện quyền là bộ báo cáo tài chính đầy đủ.
- **Danh mục chỉ số/chứng khoán:** thống nhất universe, thông tin hợp đồng, nhóm VN30/VN100 và tính đủ dữ liệu theo từng tính năng.
- **Market file và REST lịch sử:** dùng để bù thiếu và tái lập dữ liệu, giữ token/link tải ở backend. Không tạo lại giá mới bằng cách tải một tệp cũ.
- **WebSocket:** quản lý subscription theo phạm vi nghiên cứu, lưu đúng đồng hồ từng kênh và đo lỗ hổng phiên. Giới hạn 100 mã trong adapter hiện là giới hạn ứng dụng đang đặt, không phải kết luận rằng tài liệu SSI chỉ cho 100 mã.

## Triển khai và bộ nộp

1. **Bản hiện tại là local prototype.** Backend bind loopback, frontend dùng `ws://`, cookie phù hợp HTTP local. Muốn public cần cấu hình domain/HTTPS/WSS, cookie Secure trong profile production, tiến trình collector/job độc lập, kiểm soát tải, backup và khôi phục. Các biện pháp password hash/session/CSRF/Origin và cách ly tài khoản đã có; đây không phải kết luận ứng dụng đang không có bảo mật.
2. **Cấu hình deploy còn trỏ bản cũ.** `.vercelignore` cho `webapp.html` và không cho bộ `web/` hiện tại; rewrite `/` vẫn tới `/webapp`. `CLOUD_DEPLOYMENT.md` còn kiến trúc Telegram/DNSE của bản trước. Chỉ deploy frontend theo các tệp này sẽ không đưa sản phẩm hiện tại lên đầy đủ.
3. **ZIP frontend đã gửi đã cũ.** Archive 32 tệp không có `research-workspace.js` và index không còn trùng bản đang chạy. Cần công cụ đóng gói có manifest/hash và phiên bản, giữ riêng ZIP frontend và bộ source chạy đầy đủ.
4. **Cài đặt có pin phiên bản nhưng cần tái lập sạch.** Có requirements riêng web/SSI; runtime đang dùng các thư mục hỗ trợ riêng do môi trường Python/Parquet. Cần thử cài/chạy ở môi trường sạch theo đúng hướng dẫn, không khẳng định chưa pin dependency.
5. **Bộ nộp chưa được xác nhận đầy đủ trong đợt này.** Đã có mã, hướng dẫn và nhiều chứng cứ kỹ thuật. Chưa tìm thấy trong phạm vi tệp được rà một báo cáo cuối kỳ hoàn chỉnh và video demo gắn với bản mới. Bản đối chiếu không thay báo cáo; ngoại lệ SSI do người dùng xác nhận cần được thể hiện trong hồ sơ.

## Phân loại theo 14 ý tưởng của đề

| Hướng gợi ý | Đánh giá phạm vi hiện tại |
| --- | --- |
| 1 Nhịp thị trường | Đã có; ưu tiên đồng bộ phiên và phạm vi quan sát |
| 2 Bộ lọc thông minh | Đã có quy tắc/xếp hạng; cần bộ tiêu chí lưu và độ phủ rõ |
| 3 Bộ đo thanh khoản | Đã có spread, độ sâu và hấp thụ; cần thêm lịch sử và bằng chứng nhiều phiên |
| 4 Mất cân bằng sổ lệnh | Có OBI; chưa nên gọi là dự báo hoặc dòng lệnh đã khớp |
| 5 Dòng tiền nước ngoài | Có dữ liệu/bảng; nên thêm chuỗi thời gian và nhóm ngành |
| 6 Phát hiện bất thường | Có quy tắc thống kê; cần đánh giá chất lượng cảnh báo và baseline đủ lịch sử |
| 7 Cảnh báo thông minh | Đã có; nên hoàn thiện quản lý quy tắc và giải thích sự kiện |
| 8 Sức khỏe danh mục | Đã có trên danh mục mô phỏng; cân nhắc nhập danh mục giả định |
| 9 Dashboard cá nhân | Có tài khoản/danh sách/danh mục; chưa phải bảng tài sản SSI thật, điều này không bắt buộc cho phạm vi hiện tại |
| 10 Chênh lệch phái sinh | Mới VN30; cần VN100 và metadata cơ sở đúng trước khi nhận là tổng quát |
| 11 Bộ ghi dữ liệu | Có hạ tầng; còn thiếu kiểm chứng dài phiên, vận hành và báo cáo khoảng trống nếu muốn coi là sản phẩm riêng |
| 12 Mô phỏng | Đã có sổ/kiểm tra/phí; cần phân tích kết quả và bộ nộp tái lập |
| 13 SDK NEO | Không phải mục tiêu đang triển khai; dùng SDK SSI chính thức, không giả gọi là SDK NEO |
| 14 Trợ lý giải thích | Đã có; cần kiểm định chất lượng câu trả lời thay vì chỉ trạng thái cấu hình |

Đề cho phép lựa chọn ý tưởng; không cần biến tất cả các dòng trên thành 14 menu hoặc 14 dự án.

## Thứ tự thực hiện đề xuất

**Đợt 1: sửa nền dữ liệu.** Đồng bộ EOD/tín hiệu, sửa trạng thái reconnect và nến fallback, quản lý provenance. Nghiệm thu bằng dữ liệu phiên thật và fixture lỗi.

**Đợt 2: hoàn thiện phái sinh chỉ số.** Mô hình cơ sở VN30/VN100, xác thực metadata, đăng ký dữ liệu, bộ chọn, lịch đáo hạn và kiểm chứng ghép cặp. Chỉ đổi tên menu sau khi phạm vi hiển thị được làm rõ.

**Đợt 3: tăng giá trị nghiên cứu.** Bộ lọc lưu, so sánh với benchmark, đường tài sản/drawdown, dòng tiền theo thời gian và báo cáo lý do thiếu FA. Không điều chỉnh ngưỡng chỉ để có nhiều tín hiệu MUA.

**Đợt 4: hoàn thiện khả năng bàn giao.** Kiểm thử sạch, bộ dữ liệu mẫu có nguồn, README hiện hành, ZIP đầy đủ đúng phiên bản, báo cáo và kịch bản demo. Nếu mục tiêu tiếp theo là public, thêm hạng mục triển khai production riêng.

## Nguồn chính thức đối chiếu

- [SSI API Overview](https://developers.ssi.com.vn/docs/api-reference): phạm vi các nhóm dịch vụ; thị trường và giao dịch là hai phạm vi khác nhau.
- [SSI OHLC](https://developers.ssi.com.vn/docs/api-reference/data-ohlc): các khung thời gian, lịch sử và phân trang.
- [SSI corporateActions](https://developers.ssi.com.vn/docs/api-reference/data-corporateActions): sự kiện quyền và các giá trị có thể trống.
- [SSI market WebSocket](https://developers.ssi.com.vn/docs/api-reference/subscribeUnsubscribeMarketData): các topic dữ liệu thị trường.
- [SSI SDK Overview](https://developers.ssi.com.vn/docs/sdk/overview): client Auth/Data/Trading/Stream và runtime.
- [VSDC danh mục VN30/VN100 hiệu lực 20/11/2026](https://vsdc.vn/vi/ad/202883): phạm vi hợp đồng hiện hành; dùng metadata khi triển khai, không suy mã theo thói quen.
- [TradingView FAQ dữ liệu widget](https://en.tradingview.com/widget-docs/faq/data/): mã xem được trên TradingView có thể không được cấp trong widget; không quay lại nhúng FPT lỗi hoặc dùng mã Mỹ thay thế.

# Rà soát bản code cập nhật ngày 24/11/2026

## Cập nhật sau yêu cầu sửa

Đã sửa các phát hiện bên dưới. Các mục P1/P2 tiếp theo là bằng chứng của bản trước khi sửa, không mô tả trạng thái hiện tại.

- Giá đóng cửa nay mang trạng thái riêng `EOD_COMPARISON`, giữ ngày nguồn, không tạo giờ 14:45, không giả định đã kiểm tra lệch 5 giây và không đưa vào lịch sử/xu hướng cặp giá khớp thời gian. Giao diện có cột ngày đóng cửa.
- Chênh lệch kỳ hạn yêu cầu cùng nguồn/phương pháp và mốc có thể so sánh: hai giá ngày cùng ngày, hoặc hai mốc intraday lệch tối đa 5 giây. Không lấy hợp đồng đã đáo hạn làm chuẩn.
- Catalog giải phóng trạng thái đang xử lý trong finally, có backoff lỗi 15 giây và cache thành công 5 phút; lần truy cập sau có thể tải lại.
- Launcher pipeline dùng khóa bảo trì chung với launcher web; chỉ dừng tiến trình nền đã xác minh thuộc dự án, nhớ chế độ/port để khôi phục. Tiến trình foreground/không thuộc quản lý bị từ chối. Sao chép bộ phân tích sang staging, xây và validate tại đó trước khi đổi thư mục; giữ bản cũ khi tính toán/validation thất bại và lưu backup khi xuất bản. Không chạy pipeline SSI thật hay đăng ký Scheduled Task trong lượt sửa này.
- README thống nhất môi trường `$HOME/.venv`; SSI SDK được hướng dẫn cài riêng vào `.runtime/ssi-v3-python` giống loader hiện có.
- Đóng gói theo danh sách thư mục/file được phép, loại toàn bộ handoff và vùng runtime/cấu hình cá nhân, không theo symlink ra ngoài dự án. Bổ sung mẫu SSI và RSA; kết quả dùng `credential_scan_passed` kèm phạm vi kiểm tra, không tuyên bố bảo đảm sạch mọi dạng khóa.
- Khi chạy bộ kiểm tra còn phát hiện cache discovery phụ thuộc riêng mtime. Đã bổ sung dấu phiên bản SQLite/WAL để không bỏ qua commit xảy ra nhanh trên Windows, có test giữ nguyên mtime và test WAL chưa checkpoint.

Xác minh: bộ đầy đủ tại `handoff/checks/fixes-final-20261124/receipt.json` đạt 109 test Python và các kiểm tra JavaScript. Hai ca bổ sung sau đó kiểm tra khôi phục chế độ/port server sau thành công và sau validation thất bại cũng đạt, dùng hoàn toàn tiến trình/dữ liệu giả. `test_submission` chạy riêng đủ 6 ca đạt. Không dùng tài khoản SSI thật để thử gây xung đột.

Kiểm thử trình duyệt tại `handoff/checks/fixes-20261124-browser/receipt.json` đạt 18 bước, không ghi nhận lỗi JavaScript, gồm biểu đồ, tab báo cáo, giao dịch mô phỏng, cảnh báo, desktop/mobile 390px và phân tách tài khoản. Test chỉ yêu cầu metadata nến tạm tính tồn tại/cập nhật; không bắt một nhãn phụ chủ động ẩn phải hiện trên giao diện. Tiến trình demo của test đã dừng.

Server cổng 8870 không phản hồi lúc kiểm tra cuối, nên không có phiên live đang chạy được restart trong lượt sửa này.

Phạm vi: đọc lại các luồng SSI, catalog, pipeline, chênh lệch phái sinh, API web, frontend, script khởi chạy và đóng gói của bản hiện tại. Không có Git để xác định diff đáng tin cậy. Không sửa mã sản phẩm trong lượt rà soát này; không gọi API SSI/AI trả phí, không đặt lệnh, không đăng ký lịch chạy.

## Kết quả kiểm tra

- Bộ `handoff/run-checks.py operator-review-20261124`: 100 test Python đạt, các kiểm tra JavaScript đạt. Biên nhận tại `handoff/checks/operator-review-20261124/receipt.json`.
- Đã thấy bản mới bổ sung VN100, sửa thứ tự dữ liệu nến dự phòng và ánh xạ trạng thái kết nối. Không giữ nguyên kết luận lỗi cũ cho các nhánh này.
- Tái hiện độc lập bằng dữ liệu tổng hợp, không dùng tài khoản thật: `handoff/review-current-20261124.py`.
- `package_submission.py --verify-only` báo 357 file, 0 khớp mẫu khóa, có README, dữ liệu mẫu và báo cáo. Kết quả này chỉ chứng minh các mẫu đang quét không khớp; không chứng minh tuyệt đối không có credential.

## Phát hiện cần sửa

### P1 — Giá ngày bị biến thành cặp giá đã xác minh đồng thời

`web_platform.py:280–285` tạo giờ `14:45:00+07:00` cho cả hai giá OHLC ngày rồi đưa qua `matched_basis`. Fixture không có bất kỳ dấu thời gian giá gốc nào vẫn trả `display_pair.status=OK`, `display_status=LAST_MATCHED`, `timestamp_skew_seconds=0`. Trạng thái ngoài cùng vẫn UNAVAILABLE, nhưng cặp dùng để hiển thị và xu hướng lại mang thông tin xác minh sai.

Sửa theo hướng giữ so sánh đóng cửa cùng ngày với nhãn/phương pháp riêng, không tạo giờ giao dịch, không tuyên bố đã kiểm tra sai lệch 5 giây và không trộn với lịch sử cặp giá thực sự khớp thời gian.

### P1 — Chênh lệch kỳ hạn không kiểm tra ngày và giờ của hai chân

`web_platform.py:300–312` lấy giá hợp đồng đầu tiên làm chuẩn rồi trừ các hợp đồng khác chỉ dựa trên chỉ số cơ sở. Fixture giá 1.305 ngày 23/11 và 1.290 ngày 20/11 vẫn trả chênh lệch -15 điểm. Không thể diễn giải con số này là chênh lệch kỳ hạn tại một thời điểm.

Cần kiểm tra hai giá có thể so sánh, cùng nguồn/phương pháp, cùng phiên và phù hợp sai lệch thời gian; loại hợp đồng đã đáo hạn khỏi lựa chọn chuẩn. Không đủ điều kiện thì trả thiếu dữ liệu có lý do.

### P1 — Lịch pipeline mới chưa phối hợp với phiên SSI đang chạy

`install_ssi_daily_task.ps1` gọi trực tiếp `run-ssi-pipeline.ps1` lúc 16:15 và bật StartWhenAvailable. README lại yêu cầu dừng live trước khi chạy pipeline. Script lịch không thực hiện bước đó; pipeline tái tạo DB, tín hiệu và backtest ngay tại thư mục đang được web đọc (`x10web/ssi_pipeline.py:512`). Có nguy cơ chồng phiên đăng nhập SSI và người dùng đọc dữ liệu từ các thế hệ tính toán khác nhau. Đây là kết luận đọc mã; không kích hoạt thực tế trên tài khoản thật để thử gây xung đột.

Cần cơ chế bảo trì/khóa chung, xác minh tiến trình thuộc dự án, xuất kết quả vào vùng tạm và chỉ công bố khi toàn bộ bộ dữ liệu hợp lệ; khôi phục phiên trước đó khi hoàn tất hoặc thất bại.

### P2 — Yêu cầu bổ sung dữ liệu từng mã chỉ chạy một lần cho cả đời tiến trình

`x10web/ssi_catalog.py:168–176` thêm ticker vào `catalog_requested` nhưng worker không giải phóng khi xong hoặc khi gặp lỗi. Fixture lấy yêu cầu đầu khỏi queue rồi yêu cầu lại cùng mã không tạo lần tải mới. Một lỗi tạm thời có thể giữ mã thiếu dữ liệu đến khi restart; dữ liệu cũng không tự làm mới qua phiên kế tiếp.

Cần tách trạng thái đang xử lý khỏi thời hạn cache thành công, có retry/backoff khi lỗi và xóa trạng thái đang xử lý trong finally.

### P2 — Hướng dẫn cài mới không khớp môi trường script chạy

README hướng dẫn tạo `.venv` trong dự án, trong khi `start-x10.ps1:7` dùng cố định `$HOME/.venv`. Người cài mới làm đúng README vẫn có thể gặp lỗi thiếu môi trường hoặc chạy nhầm bộ thư viện. Cần thống nhất tài liệu và tất cả launcher, rồi thử trên môi trường sạch.

### P2 — Đóng gói đang tuyên bố an toàn rộng hơn khả năng kiểm tra

`package_submission.py:22–26` chỉ nhận diện ba dạng khóa AI; chưa nhận diện RSA XML hoặc khóa SSI dạng chuỗi thông thường. Một số tài liệu/metadata trong `handoff/` cũng không bị loại trừ. `verified_safe=True` vì không khớp ba regex chưa đủ làm chứng nhận không chứa credential. Chưa có bằng chứng khóa thật hiện nằm trong ZIP; lượt này chỉ chạy verify, không tạo ZIP.

Nên đóng gói theo danh sách cho phép, loại metadata điều phối không phục vụ bài nộp, bổ sung kiểm tra cấu hình nhạy cảm và mô tả kết quả quét đúng phạm vi.

## Giới hạn kết luận

Test đạt không phủ nhận các lỗi nhánh chưa được kiểm tra nêu trên. Kiểm thử trình duyệt cũ ban đầu dừng vì selector `nav a[href="#stock"]` trùng liên kết trong thanh điều hướng và khu vực hướng dẫn; không coi đó là lỗi sản phẩm. Bản test riêng `handoff/browser-review-current.mjs` thu hẹp selector về `#navigation`; lần chạy lại mở được trang, tạo tài khoản, lưu watchlist, tải nến và chuyển tab báo cáo rồi về biểu đồ. Sau đó dừng ở kỳ vọng nhãn nến tạm tính phải hiển thị, trong khi nhãn tồn tại nhưng đang ẩn. Không có lỗi JavaScript được ghi nhận; tiến trình demo sở hữu bởi test đã dừng. Chưa đủ bằng chứng kết luận tất cả thao tác trình duyệt/mobile đạt. Biên nhận: `handoff/checks/review-current-20261124b/receipt.json`.

Các giới hạn nghiệp vụ như độ phủ FA và nguồn lịch sử kế thừa vẫn cần trình bày đúng; không tự nới tiêu chí chiến lược hoặc thay nguồn API đã chốt với người dùng để làm kết quả đẹp hơn.

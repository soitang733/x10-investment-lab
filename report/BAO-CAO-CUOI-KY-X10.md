# BÁO CÁO ĐỒ ÁN CUỐI KỲ: NỀN TẢNG SÀNG LỌC CỔ PHIẾU, THANH KHOẢN VÀ KIỂM SOÁT RỦI RO X10 INVESTMENT LAB

**Học phần:** Gói phần mềm ứng dụng cho tài chính 1 (261BFF401101 / 261BFF401102)
**Lưu ý phạm vi nguồn API:** Đề bài gốc yêu cầu NEO API của VPBankS làm hạ tầng dữ liệu cốt lõi. Theo xác nhận của chủ đồ án về sự chấp thuận của giảng viên, sản phẩm này sử dụng **SSI FastConnect Data API (V3)** làm nguồn dữ liệu thị trường chính (kèm văn bản chấp thuận của giảng viên khi nộp hồ sơ chính thức), giữ nguyên chế độ **chỉ đọc dữ liệu thị trường** và **không phát sinh lệnh giao dịch tiền thật**.

---

## 1. Tóm tắt điều hành

Nhà đầu tư cá nhân trên thị trường chứng khoán Việt Nam thường ra quyết định dựa trên bảng giá rời rạc hoặc cảm tính, thiếu sự liên kết giữa: (1) sàng lọc cơ bản – kỹ thuật có kỷ luật, (2) đo lường thanh khoản thực tế trước khi đặt lệnh, (3) quản trị rủi ro danh mục (tập trung, VaR/CVaR, thanh khoản thoái vị thế), và (4) theo dõi chênh lệch hợp đồng tương lai chỉ số (**VN30** và **VN100**).

**X10 Investment Lab** giải quyết bài toán này bằng một nền tảng Web cục bộ chạy trên Python + SQLite + WebSocket, kết nối trực tiếp **SSI FastConnect V3** (Auth không OTP + REST Data + Streaming WebSocket) cùng kho phân tích **704 mã HOSE/HNX**. Sản phẩm cung cấp: bộ máy chấm điểm tổng hợp `20% FA hiệu dụng + 80% TA` với 6 cổng lọc mua nghiêm ngặt; công cụ đo chênh lệch mua–bán, độ sâu 3 mức giá, OBI và mô phỏng hấp thụ thanh khoản; sổ Paper Trading (phí `0,15%/chiều`, phiếu kiểm tra pre-trade dùng một lần); đo rủi ro danh mục (HHI, Historical VaR/CVaR 95%, tương quan, stress test); theo dõi chênh lệch phái sinh – cơ sở cho cả **VN30 (`41I1*`)** và **VN100 (`41I2*`)**; hệ thống cảnh báo thông minh qua WebSocket; và trợ lý giải thích thị trường (Gemini + Tavily) có kiểm soát nguồn dữ liệu.

---

## 2. Vấn đề và nhu cầu người dùng

- **Đối tượng mục tiêu:** Nhà đầu tư cá nhân và người học phân tích định lượng tại Việt Nam.
- **Khó khăn thực tế:**
  1. Bảng giá thông thường chỉ hiển thị giá khớp và 3 bước giá thô, không tính được chi phí trượt giá thực tế hay mất cân bằng cung–cầu (OBI).
  2. Thiếu công cụ kiểm chứng quy tắc sàng lọc trước khi vào lệnh (tránh nhìn trước dữ liệu tương lai, tránh mua khi thị trường chung yếu).
  3. Theo dõi phái sinh chỉ số (VN30, VN100) dễ ghép nhầm thời điểm giữa giá HĐTL và chỉ số cơ sở, hoặc ghép nhầm HĐTL trái phiếu (`41B5*`, `41BA*`) nếu không phân loại đúng hợp đồng.
  4. Nhà đầu tư thiếu môi trường kiểm tra rủi ro tập trung và kịch bản sốc danh mục trước khi mô phỏng giao dịch.

---

## 3. Thiết kế sản phẩm và Kiến trúc hệ thống

Sản phẩm tuân thủ kiến trúc 7 lớp tách biệt rõ giữa tầng thu thập dữ liệu, lưu trữ, logic tài chính và giao diện:

```mermaid
flowchart LR
  A["SSI FastConnect V3<br/>(WebSocket + REST)"] --> B["Thu thập & Rate Limit<br/>(ssi_v3.py, ssi_catalog.py, ssi_pipeline.py)"]
  B --> C["Chuẩn hóa & Lưu trữ SQLite<br/>(store.py · UTC+7 · Tách EOD vs Realtime)"]
  C --> D["Logic Tài chính<br/>(analytics.py, strategy_engine.py, backtest_engine.py)"]
  D --> E["Phân tích & Cảnh báo<br/>(discovery.py, alerts.py, research.py)"]
  E --> F["Web Server & WebSocket<br/>(web_platform.py · 127.0.0.1:8870/8871)"]
  F --> G["Giao diện 11 màn hình<br/>(web/ · Desktop & Mobile)"]
```

- **Lựa chọn công nghệ:** Python 3.13 + `http.server.ThreadingHTTPServer` + `websockets` + SQLite WAL + Vanilla JS + TradingView Lightweight Charts (local). Kiến trúc không phụ thuộc dịch vụ đám mây hay CDN ngoài để đảm bảo tính tái lập khi chấm bài offline/local.
- **Bảo mật & An toàn giao dịch:** Khóa SSI/Gemini/Tavily lưu mã hóa Windows DPAPI trong `.local-run/` (không lưu trong mã nguồn). Mật khẩu tài khoản web băm bằng `PBKDF2-HMAC-SHA256` (600.000 vòng), cookie `HttpOnly; SameSite=Strict`, kiểm tra `Origin`/`Host` và `X-CSRF-Token`. Không nhập hoặc sử dụng Trading API / OTP.

---

## 4. Dữ liệu SSI FastConnect V3 và Quy trình xử lý

### 4.1. Các luồng và nhóm API sử dụng
1. **WebSocket Streaming (`Stream`):**
   - Kênh cổ phiếu & phái sinh (tự khám phá rổ VN30 + 4 HĐTL `VN30` `41I1*` + 4 HĐTL `VN100` `41I2*`, giới hạn ≤ 100 mã): `TradeMessage`, `QuoteMessage` (3 bước giá), `ForeignRoomMessage`, `PutMessage`, `OddLotMessage`, `MarketDataMessage` (trần/sàn/tham chiếu).
   - Kênh chỉ số: `subscribe_index_trade` & `subscribe_index_summary` cho `VNINDEX`, `VN30`, `VN100`.
2. **REST Market Data (`Data` / `AsyncData`):**
   - `get_ohlc_1day_historical` (cập nhật EOD cho 704 mã HOSE/HNX + `VNINDEX`, kiểm tra overlap & tái tỷ lệ khi chênh > 0,5% với tối thiểu 3 quan sát chung).
   - `get_ohlc_1minute_historical` (nến 1 phút cho `VN30`, `VN100`, `FPT`, `SSI`, `VCB` và các HĐTL `41I1*`, `41I2*`).
   - `get_securities_info_by_board` (`HOSE`, `HNX`, `UPCOM`, `DERIVATIVES`), `get_master_data`, `get_index_summary` (6 chỉ số), `get_corporate_actions_historical`, `securitiesSummary`.

### 4.2. Chuẩn hóa, Múi giờ & Chất lượng dữ liệu
- **Múi giờ:** Mọi dấu thời gian từ SSI (`event_time`) và nội bộ (`store.timestamp`) được chuẩn hóa sang `Asia/Ho_Chi_Minh (UTC+7)`. Các màn hình và file biên bản JSON hiển thị thống nhất theo `UTC+7`.
- **Chống trôi đồng hồ kênh:** Mỗi kênh lưu clock riêng (`price_as_of`, `book_as_of`, `foreign_as_of`, `candle_as_of`, `market_as_of`, `put_as_of`, `odd_as_of`). Bản tin metadata/cổ tức/khối ngoại không bao giờ được làm mới `price_as_of` hay `book_as_of`.
- **Chống dữ liệu xấu & lặp:** Từ chối giá ≤ 0, NaN/Infinity, sổ lệnh bị crossed (`ask_1 < bid_1`); deduplicate theo `event_key` (SHA-256) và deduplicate theo `as_of` trước khi tính `basis_anomaly` / `basis_trend`.
- **Giới hạn tần suất & Phục hồi kết nối:** Pipeline REST dùng `rate_limit=4` req/s (`Config.rate_limit_per_second=3` cho realtime); ánh xạ đủ 4 trạng thái SDK (`connected/open`, `reconnected`, `disconnected`, `failed`) để tự phục hồi session và cảnh báo rõ trên UI khi mất kết nối.

---

## 5. Phương pháp tài chính và Mô hình phân tích

1. **Điểm tổng hợp FA/TA & 6 cổng lọc MUA (Bộ máy X10 gốc):**
   - $\text{Unified Score} = 0{,}20 \times \text{FA}_{\text{hiệu dụng}} + 0{,}80 \times \text{TA}$.
   - **FA (4 nhóm):** Chất lượng (40%), Tăng trưởng (25%), Định giá (20%), An toàn (15%); co về 50 theo độ phủ; lỗ ròng, VCSH âm hoặc CFO âm 2 năm đưa `FA_eff = 0`. Báo cáo năm áp dụng độ trễ công bố 90 ngày.
   - **TA (5 thành phần):** Động lượng 3/6/12T (30%), RS6M (25%), Xu hướng giá > MA50 > MA200 (25%), Breakout 20 phiên (15%), Volume ratio ≥ 0,8 (5%).
   - **6 điều kiện MUA:** `Unified >= 60`, `TA == READY`, GTGD TB20 ≥ 2 tỷ/phiên, `VN-Index >= MA50`, giá khớp ngày thị trường mới nhất, và thuộc Top 30.
2. **Thanh khoản & Vi cấu trúc sổ lệnh (`analytics.order_book`, `pre_trade`):**
   - $\text{Spread} = P_{\text{ask},1} - P_{\text{bid},1}$; $\text{Relative Spread} = \frac{\text{Spread}}{(P_{\text{ask},1} + P_{\text{bid},1})/2}$.
   - $\text{OBI} = \frac{\sum_{i=1}^3 Q_{\text{bid},i} - \sum_{i=1}^3 Q_{\text{ask},i}}{\sum_{i=1}^3 Q_{\text{bid},i} + \sum_{i=1}^3 Q_{\text{ask},i}} \in [-1, 1]$ (chỉ phản ánh sổ lệnh hiển thị 3 mức, không phải dòng lệnh đã khớp).
   - Mô phỏng khớp từng bước giá theo lô 100 cp tính VWAP dự kiến và slippage so với midpoint.
3. **Chênh lệch Phái sinh – Cơ sở (`analytics.basis`, `matched_basis`, `basis_trend`, `basis_anomaly`):**
   - Phân loại hợp đồng bằng `classify_derivative`: tách riêng HĐTL chỉ số `VN30` (`41I1*`) và `VN100` (`41I2*`), loại trừ HĐTL trái phiếu (`41B5*`, `41BA*`) khỏi công thức basis cổ phiếu.
   - $\text{Basis} = F - S_{\text{matched}}$ (chỉ ghép cặp khi cùng nguồn, `max_age <= 30s`, lệch đồng hồ `|t_F - t_S| <= 5s`, cùng ngày, có `expiry` xác thực).
   - Phân loại trạng thái giá: `PREMIUM` ($F > S$), `DISCOUNT` ($F < S$), `PAR` ($F = S$).
   - **Hội tụ / Phân kỳ (`basis_trend`):** so sánh $|B_t|$ với trung bình $|B|$ của 5 mốc phân biệt liền trước ($\Delta_{|B|} < -0{,}25 \Rightarrow$ Hội tụ; $\Delta_{|B|} > 0{,}25 \Rightarrow$ Phân kỳ; còn lại $\Rightarrow$ Ổn định).
   - **Cảnh báo bất thường (`basis_anomaly`):** ngưỡng nghiệp vụ `|basis_pct| > 1%` hoặc ngưỡng thống kê $|z| \ge 3$ trên 20 quan sát phân biệt trước đó.
4. **Quản trị rủi ro danh mục (`analytics.portfolio_risk`) & Phát hiện bất thường (`anomalies`):**
   - $\text{HHI} = \sum w_i^2$; Historical VaR 95% và CVaR 95% (1 phiên, tối thiểu 60 cặp phiên liền kề trên lịch VN-Index, không điền giá thiếu).
   - Z-score cửa sổ trượt 20 phiên trước (tuyệt đối không đưa quan sát hiện tại vào baseline) với ngưỡng $|z| \ge 3$ cho lợi suất ngày, khối lượng, giá trị giao dịch và dòng tiền ngoại ròng.

---

## 6. Triển khai sản phẩm

Giao diện gồm **11 màn hình** hoạt động liên thông qua `#overview`, `#stock`, `#market`, `#liquidity`, `#portfolio`, `#trading`, `#strategy`, `#derivatives`, `#alerts`, `#ai`, `#method`:
- **Màn hình Nhịp thị trường & Bộ lọc cổ phiếu:** Thanh chỉ số 6 rổ (`VNINDEX`, `VN30`, `VN100`, `HNXINDEX`, `HNX30`, `HNXUPCOMINDEX`) bấm xem biểu đồ trực tiếp; bản đồ nhiệt theo ngành; bộ lọc 704 mã và so sánh hiệu suất tối đa 4 mã trên các ngày giao dịch chung.
- **Màn hình Phân tích cổ phiếu:** Biểu đồ nến TradingView Lightweight Charts (khung 1m–1d), MA/Bollinger/RSI, công cụ vẽ lưu local, chấm điểm 6 cổng MUA, hồ sơ/sự kiện quyền SSI và BCTC năm/quý.
- **Màn hình Thanh khoản & Giao dịch mô phỏng:** Độ sâu 3 mức, biểu đồ OBI lịch sử, kiểm tra hấp thụ vốn trước giao dịch (`pretrade_tickets` có hạn 30 giây, dùng 1 lần).
- **Màn hình Chênh lệch phái sinh – cơ sở:** Bộ lọc **Tất cả / VN30 / VN100**, chọn từng hợp đồng xem diễn biến lịch sử basis, bảng hiển thị `Premium/Discount`, `Hội tụ/Phân kỳ`, `Calendar Spread` so với kỳ gần nhất, ngày đáo hạn xác thực và số ngày còn lại.
- **Màn hình Xếp hạng & Kiểm thử:** Biểu đồ đường tăng trưởng tài sản (X10 vs VN-Index) & Drawdown (%), phân tích theo giai đoạn và chẩn đoán độ phủ FA/TA.
- **Màn hình Cảnh báo & Phương pháp:** 6 loại quy tắc cảnh báo (`price_above`, `price_below`, `relative_spread_above`, `obi_above`, `obi_below`, `basis_abs_pct_above`), thông báo đẩy qua WebSocket, và công cụ tự đối chiếu công thức Spread/OBI xuất biên bản JSON ở `#method`.

---

## 7. Kiểm thử và Kết quả

### 7.1. Kết quả kiểm thử quá khứ (Backtest, phiên bản `next-close-realistic-v3`, tới `2026-11-27`)
- **Toàn giai đoạn:** X10 CAGR `+9,27%`, Sharpe `0,67`, Max Drawdown `-30,62%`, 1.084 giao dịch đã đóng, tỷ lệ thắng `32,10%`, lợi suất TB sau chi phí `+2,82%/lệnh`. VN-Index đạt CAGR `+6,55%`, Sharpe `0,43`, Max Drawdown `-40,34%`.
- **Giả định khớp lệnh:** tín hiệu sau đóng cửa ngày `t`, khớp tại đóng cửa `t+1`; vốn mô phỏng `1 tỷ đồng`; lô chẵn `100` cổ phiếu; phí môi giới `0,15%/chiều`; slippage `0,05%/chiều`; thuế bán `0,10%`; mỗi phiên không vượt `5%` GTGD bình quân 20 phiên; tiền bán chỉ được tái sử dụng sau `2` phiên. Khi lệnh thoát vượt sức chứa thanh khoản, hệ thống chia lệnh qua nhiều phiên.
- **Phân tách đánh giá hồi cứu theo thời gian:**
  - *Train 2019–2024:* X10 CAGR `+13,55%` (Sharpe `0,93`) vs VN-Index CAGR `+6,06%` (Sharpe `0,40`).
  - *Validation 2025:* X10 CAGR `+22,98%` (Sharpe `1,26`) vs VN-Index CAGR `+41,45%` (Sharpe `1,75`).
  - *Stress 2026:* X10 CAGR `-23,82%` (Sharpe `-2,05`, MDD `-24,38%`) vs VN-Index CAGR `-8,23%` (Sharpe `-0,34`, MDD `-16,38%`).
- **Cách diễn giải:** 2025 và 2026 đã được quan sát trong quá trình nghiên cứu nên không được gọi là tập ngoài mẫu hoàn toàn chưa từng nhìn thấy. Kết quả chứng minh quy trình mô phỏng và giới hạn rủi ro, không chứng minh khả năng sinh lời ổn định.

### 7.2. Kiểm thử phần mềm tự động & Trình duyệt
- **Python `unittest`:** Discovery tự động toàn bộ 273 test trong workspace vận hành và đạt 273/273. Trên clone công khai, các test phụ thuộc trực tiếp `analysis_data` riêng tư được skip có lý do; phần tương đương dùng fixture/frozen report vẫn chạy. Phạm vi gồm SSI V3 normalization, VN30/VN100/chặn TPCP, reconnect, mật khẩu/CSRF/Origin, UTC+7, chống double-spend, VaR/CVaR, Z-score, bot, pipeline, Open API và deploy.
- **JavaScript:** `test_vi.js` (tính ổn định bản dịch lặp, ẩn ticket riêng tư) và `test_chart_tools.js`.
- **Trình duyệt thật (Edge Headless, desktop & mobile 390px, sáng/tối):** Kiểm tra không có lỗi JavaScript/HTTP 5xx, không tràn ngang ở 390px, đối chiếu công thức `#method` sai số ≤ `1e-8`, và kiểm chứng đóng gói nộp bài (`0` khóa bí mật).
- **Tái lập và truy vết:** `reproduce.ps1` dựng fixture cố định, đối chiếu SHA-256 và chạy toàn bộ test phát hành. Pipeline EOD tạo `run_manifest.json` với hash artifact, số dòng và kết quả validation; endpoint `/v1/web/data-quality` cho phép đối chiếu trạng thái trên bản chạy.
- **Kiểm tra production:** `production_smoke.py` kiểm tra chỉ đọc trang chính, health, trạng thái web, chất lượng dữ liệu và Open API health; GitHub Actions tự chạy bước này khi cấu hình biến `X10_PRODUCTION_URL`.

---

## 8. Hạn chế và Sử dụng có trách nhiệm

1. **Giới hạn nguồn dữ liệu:**
   - Lịch sử 704 mã chỉ gồm HOSE và HNX (chưa gồm UPCoM); 685/704 mã có trạng thái `INSUFFICIENT_DATA` cho FA vì thiếu chuỗi BCTC lịch sử chuẩn hóa (chỉ 19 mã đạt `FA READY`), hệ thống giữ nguyên trạng thái thiếu thay vì tự gán số giả.
   - Chuỗi giá lịch sử kết hợp nguồn kế thừa (`DNSE`, `DNSE_SSI_ADJUSTED`, `vnstock KBS`) với dữ liệu mới từ `SSI` (`2023-11-16` trở đi).
   - Dữ liệu sự kiện WebSocket mới thu thập được theo từng phiên trực tiếp khi chạy máy cục bộ (không phải máy chủ 24/7); các chỉ số dài ngày kết hợp REST `1m` và `1d`.
2. **Giới hạn mô hình & mô phỏng:**
   - Danh sách cổ phiếu niêm yết hiện tại có sai lệch sống sót (*survivorship bias*).
   - Backtest v3 đã tính phí, slippage, thuế bán, lô 100, giới hạn `5% ADV20` và độ trễ tiền bán 2 phiên; chưa mô phỏng giới hạn giá trần/sàn hay thứ tự khớp lệnh nội ngày.
   - Sổ Paper Trading là mô-đun riêng, vẫn áp dụng phí `0,15%/chiều`; UI Pre-Trade hiển thị thuế bán và chu kỳ thanh toán để người dùng tham chiếu.
   - Historical VaR giả định phân phối quá khứ và không tính đến thanh khoản đứt gãy trong sự kiện cực đoan.
   - Quy đổi năm của basis (`annualized_simple_basis`) chưa trừ cổ tức và chi phí vốn, không phải tín hiệu arbitrage không rủi ro.
3. **Miễn trừ trách nhiệm:** Sản phẩm là công cụ phân tích học thuật, **không phải khuyến nghị đầu tư** và **không được dùng để tự động gửi lệnh tiền thật**.

---

## 9. Hướng phát triển

- Mở rộng thu thập đầy đủ cổ phiếu sàn **UPCoM** (ví dụ `VGI`, `MSR`) và chuẩn hóa BCTC từ nguồn công bố chính thức để nâng tỷ lệ `FA READY`.
- Triển khai tiến trình collector chạy độc lập trên máy chủ Linux riêng (HTTPS/WSS, PostgreSQL/Supabase) để thu thập liên tục 10–30 phiên sổ lệnh phục vụ nghiên cứu vi cấu trúc sâu hơn.
- Bổ sung thuế `0,1%`, chu kỳ `T+2,5` và mô phỏng độ trượt giá theo thanh khoản động trong trình mô phỏng.

---

## 10. Kết luận

X10 Investment Lab chứng minh cách xây dựng một sản phẩm FinTech hoàn chỉnh từ bài toán thực tế của nhà đầu tư cá nhân: kết nối dữ liệu thị trường thời gian thực qua API chính thức, chuẩn hóa chặt chẽ múi giờ/đơn vị/đồng hồ kênh, triển khai đầy đủ lớp logic tài chính định lượng có thể kiểm chứng số học, và bảo đảm an toàn tuyệt đối (không tiền thật, không lộ khóa bí mật).

---

## Phụ lục

- **Hướng dẫn cài đặt, chạy & cấu trúc mã nguồn:** Xem [README.md](../README.md).
- **Từ điển dữ liệu mẫu:** Xem [data_sample/DATA_DICTIONARY.md](../data_sample/DATA_DICTIONARY.md).
- **Đối chiếu tiêu chí đề thi & tên chức năng:** Xem [docs/DOI-CHIEU-DE-THI.md](../docs/DOI-CHIEU-DE-THI.md) và [docs/RA-SOAT-TEN-CHUC-NANG.md](../docs/RA-SOAT-TEN-CHUC-NANG.md).
- **Hồ sơ ngoại lệ nguồn API:** *(Đính kèm bản sao email/văn bản chấp thuận của giảng viên cho việc sử dụng SSI FastConnect V3 thay thế NEO API khi nộp bài).*

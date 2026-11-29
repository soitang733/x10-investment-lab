# X10 Investment Lab — Nền tảng Sàng lọc Cổ phiếu, Thanh khoản & Kiểm soát Rủi ro

X10 Investment Lab là sản phẩm Công nghệ tài chính (FinTech) phục vụ nhà đầu tư cá nhân và người học phân tích định lượng trên thị trường chứng khoán Việt Nam, kết hợp dữ liệu thị trường **SSI FastConnect V3 & SSI iBoard** (WebSocket + REST) với bộ máy phân tích định lượng Python trên kho **1.519 mã (HOSE / HNX / UPCoM)** và **2.045 phiên VN-Index EOD**.

- **Bản Cloud Live (Vercel + Azure VM HTTPS/WSS):** <https://x10-investment-lab.vercel.app>
- **Tài liệu Open API tương tác (17 endpoint Pure X10 EOD):** <https://x10-investment-lab.vercel.app/#api> · `/api/docs`

> **Lưu ý về nguồn API & An toàn giao dịch:** Đề bài gốc yêu cầu NEO API làm hạ tầng cốt lõi. Theo xác nhận của chủ đồ án về sự chấp thuận của giảng viên, sản phẩm sử dụng **SSI FastConnect Data API (V3) / iBoard** làm nguồn dữ liệu thị trường chính (hồ sơ chấp thuận đính kèm khi nộp bài). Toàn bộ hệ thống **chỉ đọc dữ liệu thị trường**, **không phát sinh lệnh giao dịch tiền thật**, và chỉ dùng cho mục đích phân tích học thuật.

---

## 1. Kiến trúc 7 lớp của sản phẩm

1. **Nguồn dữ liệu thị trường:** SSI FastConnect V3 (`ssi-sdk==3.3.2`: REST + Streaming WebSocket ở local) và `x10web/ssi_iboard_poller.py` (poll HOSE + 6 chỉ số mỗi 8s, HNX + UPCoM mỗi 24s trên Azure Cloud với chống trùng fingerprint).
2. **Thu thập & giới hạn tần suất:** `x10web/ssi_v3.py`, `x10web/ssi_catalog.py`, `x10web/ssi_pipeline.py`, `deploy/daily_eod_job.py` (`x10-eod.timer` chạy tự động EOD Thứ 2–Thứ 6 và `x10-db-maint.timer` bảo trì cuối tuần).
3. **Chuẩn hóa & lưu trữ bền:** `x10web/store.py` chuẩn hóa mọi dấu thời gian về `Asia/Ho_Chi_Minh (UTC+7)`, tách riêng đồng hồ từng kênh (`price_as_of`, `book_as_of`, `foreign_as_of`, `candle_as_of`...), chống trùng SHA-256 `event_key`, giữ riêng kho EOD (`stocks_analysis.sqlite`, `signals.sqlite`) và dữ liệu realtime.
4. **Logic tài chính định lượng:**
   - Bộ máy X10 gốc (`strategy_engine.py`, `backtest_engine.py`, `paper_trading.py`): Unified Score (`20% FA hiệu dụng + 80% TA`) với 6 cổng lọc MUA, quy tắc không điền khuyết cho nhóm `DATA_REVIEW` (< 252 phiên khớp lệnh để tính `MA200`/`r_12m`).
   - Vi cấu trúc & rủi ro (`x10web/analytics.py`): Spread, Relative Spread, OBI 3 mức giá, mô phỏng hấp thụ sổ lệnh, Historical VaR/CVaR 95% (≥ 60 phiên, không fill-forward), HHI, Z-score bất thường 20 phiên trước (`|z| ≥ 3,0`), và Basis Phái sinh – Cơ sở (`VN30` `41I1*` & `VN100` `41I2*`, loại trừ HĐTL trái phiếu, ghép cặp ≤ 5s).
5. **Phân tích, cảnh báo & Open API:** `x10web/discovery.py`, `x10web/alerts.py`, `x10web/foreign_intel.py`, `x10web/liquidity_intel.py`, `x10web/open_api.py` (17 endpoint Pure X10 EOD), và `x10web/research.py` (Gemini + Tavily có kiểm chứng nguồn).
6. **API & Giao diện Web (14 màn hình):** `web_platform.py` (HTTP + WebSocket `/events` & `/events/public`) và `web/` (14 view `#overview`, `#stock`, `#market`, `#foreign`, `#liquidity`, `#portfolio`, `#trading`, `#strategy`, `#derivatives`, `#alerts`, `#ai`, `#api`, `#profile`, `#method`; desktop & mobile 390px, chế độ sáng/tối).
7. **Người dùng cuối:** Khách xem ngay dữ liệu thị trường công khai không cần đăng nhập; đăng nhập tài khoản cục bộ (PBKDF2 600.000 vòng + CSRF) hoặc Google Sign-In (GIS) để lưu watchlist, cảnh báo, danh mục và giao dịch mô phỏng.

---

## 2. Quy mô dữ liệu & Kiểm chứng hiện tại

| Thành phần | Số liệu xác thực | Ghi chú phương pháp |
| --- | --- | --- |
| **Kho cổ phiếu EOD** | **1.519 mã** (HOSE / HNX / UPCoM) | 2.045 phiên VN-Index chuẩn lịch |
| **Đủ lịch sử TA (`READY`)** | **1.346 mã** | Đủ 200–252 phiên tính MA200 & động lượng 12T |
| **Chưa đủ lịch sử (`DATA_REVIEW`)** | **173 mã** | Mã mới niêm yết (IPO) / UPCoM giao dịch thưa — **không nội suy giá ảo** |
| **Độ phủ FA (`READY`)** | **659 mã** | Áp dụng độ trễ công bố BCTC năm 90 ngày |
| **Cổng API Mở (`/v1/open/*`)** | **17 endpoint** | 100% Pure X10 EOD, không trộn dữ liệu SSI Live |

---

## 3. Cấu trúc thư mục chính

- `web_platform.py`: Máy chủ HTTP/WebSocket hợp nhất, xác thực phiên/CSRF/Google GIS, `/v1/web/*`, `/v1/open/*`, `/v1/web/evidence`.
- `x10web/`: Thu thập SSI V3 & iBoard (`ssi_v3.py`, `ssi_iboard_poller.py`, `ssi_catalog.py`, `ssi_pipeline.py`), lưu trữ (`store.py`), tính toán (`analytics.py`, `discovery.py`, `foreign_intel.py`, `liquidity_intel.py`), Open API (`open_api.py`), mô phỏng (`demo.py`).
- `web/`: 14 màn hình tương tác, biểu đồ TradingView Lightweight Charts (local), từ điển Việt hóa hội tụ (`vi.js`) và trang đối chiếu công thức + tự kiểm thử (`research-workspace.js`).
- `strategy_engine.py`, `backtest_engine.py`, `paper_trading.py`, `stock_data_api.py`, `stock_report.py`, `stock_research.py`: Bộ máy định lượng, backtest và Paper Trading gốc.
- `deploy/`: Cấu hình triển khai Azure VM (`setup_azure_vm.sh`, `daily_eod_job.py`, `Caddyfile.template`, `pack_for_azure.ps1`), `vercel.json`, `DEPLOY_AZURE_VERCEL.md`.
- `data_sample/`: Bộ dữ liệu mẫu công khai và [từ điển dữ liệu](data_sample/DATA_DICTIONARY.md).
- `report/`: [Báo cáo cuối kỳ](report/BAO-CAO-CUOI-KY-X10.md).
- `package_submission.py`: Script đóng gói nộp bài sạch (`secret_hits == 0`).

---

## 4. Cài đặt & Cấu hình

Yêu cầu **Python 3.10+** (đã kiểm chứng trên Python 3.13.x) và **Node.js 20+** (cho test JS).

```powershell
# 1. Tạo hoặc kích hoạt môi trường ảo
python -m venv "$HOME/.venv"
& "$HOME/.venv/Scripts/Activate.ps1"

# 2. Cài thư viện Web + Deploy (nhẹ) và/hoặc toàn bộ bộ máy phân tích EOD
pip install -r requirements-web.txt
# (Tùy chọn khi chạy lại pipeline EOD từ đầu): pip install -r requirements.txt
# SSI V3 SDK tách riêng (nếu dùng chế độ streaming SSI SDK local):
pip install --target .runtime/ssi-v3-python -r requirements-ssi.txt
```

Sao chép `.env.example` thành `.env` để điền khóa (`SSI_CONSUMER_ID`, `SSI_CONSUMER_SECRET`, `GOOGLE_CLIENT_ID`, `GEMINI_API_KEY`, `TAVILY_API_KEY`) — **tuyệt đối không commit `.env` lên Git**. Trên Windows có thể mã hóa DPAPI trong `.local-run/` qua `.\configure-ssi.ps1` và `.\configure-ai.ps1`.

### Tái lập bằng một lệnh không cần khóa

Từ PowerShell trên Windows, chạy:

```powershell
.\reproduce.ps1
```

Lệnh tạo `.venv-repro`, cài `requirements-test.txt`, dựng lại fixture tổng hợp tại ngày cố định `2026-11-27`, chạy đúng bộ máy tín hiệu/backtest, so SHA-256 với `repro_expected.json`, rồi chạy test Python và JavaScript. Fixture được tạo trong thư mục tạm, không trộn với dữ liệu SSI hoặc `analysis_data`. Xem [quy trình và phạm vi tái lập](docs/REPRODUCIBILITY.md).

---

## 5. Chạy sản phẩm

### Chế độ DEMO (dữ liệu tổng hợp tách biệt, không cần khóa SSI)

```powershell
.\START-DEMO.cmd
# Hoặc:
python web_platform.py --demo
```

### Chế độ LIVE cục bộ hoặc Cloud

```powershell
# Chạy nền SSI V3 trên Windows:
.\start-x10.ps1 -Live -Background
# Hoặc chạy với SSI iBoard Cloud-Safe Poller:
python web_platform.py --iboard-live
```

Mở trình duyệt tại <http://127.0.0.1:8870>. Khách xem được toàn bộ màn hình phân tích thị trường công khai ngay mà không cần đăng nhập; đăng nhập để lưu watchlist, quy tắc cảnh báo, danh mục và giao dịch mô phỏng.

---

## 6. Kiểm thử & Đóng gói sạch

```powershell
# Cài đầy đủ dependency test, bao gồm pyarrow và SSI SDK
python -m pip install -r requirements-test.txt

# 1. Dựng lại fixture và kiểm tra digest chuẩn
python reproduce.py

# 2. Bộ kiểm thử Python cốt lõi (HTTP/WS, bảo mật, Open API, Google Auth, iBoard Poller, Evidence/Session, Deploy)
python -m unittest test_evidence_and_session test_account_google test_deploy_ready test_iboard_poller test_open_api test_web_platform test_ssi_v3 test_ssi_catalog test_ssi_pipeline test_discovery test_market_status test_ai_bridge test_app_security test_paper_trading test_foreign_intel test_liquidity_intel test_alert_rules test_data_lineage test_production_smoke -v

# 3. Kiểm thử JavaScript (hội tụ Việt hóa, biểu đồ, công thức so sánh)
node test_vi.js
node test_chart_tools.js
node test_workspace_math.js
node test_stock_workspace.js

# 4. Đóng gói và quét bí mật (xác nhận 0 khóa rò rỉ)
python package_submission.py
```

Sau mỗi pipeline EOD thành công, X10 tạo `analysis_data/run_manifest.json` gồm SHA-256, số dòng theo bảng, ngày thị trường và kết quả validation, không chứa khóa hay đường dẫn riêng tư. Trạng thái rút gọn được đọc tại `GET /v1/web/data-quality`.

Kiểm tra bản đã triển khai mà không làm thay đổi dữ liệu:

```powershell
python production_smoke.py --base-url https://ten-mien-x10.example
```

---

## 7. Giới hạn đã biết

- **Không đặt lệnh thật:** Toàn bộ lệnh chỉ là Paper Trading nội bộ; không dùng Trading API hay OTP của SSI.
- **Nhóm `DATA_REVIEW` (< 252 phiên):** 173/1.519 mã (chủ yếu UPCoM thanh khoản thưa và mã mới niêm yết IPO) chưa đủ 200–252 phiên khớp lệnh để tính `MA200`/`r_12m`; X10 giữ nguyên trạng thái `DATA_REVIEW`, tuyệt đối không điền khuyết giá ảo.
- **Backtest v3:** Dùng vốn mô phỏng 1 tỷ đồng, lô 100, giới hạn 5% ADV20, phí `0,15%/chiều`, slippage `0,05%/chiều`, thuế bán `0,10%` và tiền bán chờ 2 phiên; lệnh thoát quá lớn được chia theo thanh khoản. Chưa mô phỏng trần/sàn và thứ tự khớp lệnh nội ngày.
- **Paper Trading:** Sổ Paper là mô-đun riêng, áp dụng phí `0,15%/chiều`; phần Pre-Trade hiển thị thêm thuế bán và chu kỳ `T+2,5` ở mức tham chiếu.
- **Miễn trừ trách nhiệm:** Sản phẩm là công cụ phân tích học thuật, **không phải khuyến nghị đầu tư**. Kết quả backtest bao gồm cả giai đoạn tăng và giai đoạn suy giảm (`Validation 2025`, `Stress 2026`), còn survivorship bias do danh sách niêm yết hiện tại.

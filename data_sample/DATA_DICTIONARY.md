# Từ điển Dữ liệu Mẫu (`data_sample/`)

Thư mục này chứa trích xuất dữ liệu **công khai** (không chứa tài khoản cá nhân hay API key) phục vụ kiểm tra độc lập cấu trúc đầu vào/đầu ra của X10 Investment Lab.

## 1. `sample_prices.csv`
- **Nguồn:** Kho phân tích `stocks_analysis.sqlite` (cập nhật từ SSI FastConnect V3 `get_ohlc_1day_historical`).
- **Trường:** `ticker`, `date` (YYYY-MM-DD, giờ Việt Nam), `open`, `high`, `low`, `close`, `adjusted_close` (VND/cổ phiếu), `volume` (cổ phiếu), `trading_value` (VND), `source`.

## 2. `sample_indices.csv`
- **Nguồn:** `ssi_catalog` (SSI `get_index_summary`).
- **Trường:** `index` (`VNINDEX`, `VN30`, `HNXINDEX`, `HNX30`, `HNXUPCOMINDEX`, `VN100`), `date`, `index_value` (điểm), `change_pct` (%), `advancing`, `declining`, `unchanged`, `total_value` (VND), `source`.

## 3. `sample_derivatives_vn30_vn100.json`
- **Nguồn:** `ssi_instruments` (SSI `get_securities_info_by_board` / `get_securities_info`).
- **Trường:** `symbol` (`41I1*` cho VN30, `41I2*` cho VN100), `name`, `board`, `last_trading_date` (ngày đáo hạn xác thực), `underlying_index` (`VN30` hoặc `VN100`).

## 4. `sample_orderbook_fpt.json`
- **Nguồn:** `market_snapshots` (SSI WebSocket `QuoteMessage`, `TradeMessage`, `ForeignRoomMessage`).
- **Trường:** `price` (VND/cổ phiếu), `price_as_of` / `book_as_of` (ISO-8601 `UTC+7`), `bids`/`asks` (tối đa 3 bước giá: `price`, `quantity`), `foreign_buy_value`, `foreign_sell_value`, `foreign_room_total`, `foreign_room_remaining`, `price_unit`, `quantity_unit`.

## 5. Bảng tín hiệu định lượng (`signals_latest`)
- **Nguồn:** `signals.sqlite` (sinh bởi `strategy_engine.py` từ `stocks_analysis.sqlite` — dữ liệu thuần EOD của X10).
- **Trường chính:** `ticker`, `exchange` (`HOSE`/`HNX`/`UPCOM`), `signal_date` (YYYY-MM-DD), `sessions` (số phiên khớp lệnh thực tế), `fa_status` (`READY` / `INSUFFICIENT_DATA`), `fa_coverage` (`0..1`), `fa_score`, `effective_fa`, `ta_status` (`READY` / `MISSING_TA`), `ta_score`, `unified_score`, `final_action` (`BUY`, `HOLD`, `WATCH`, `EXIT`, `DATA_REVIEW`).
- **Quy tắc `DATA_REVIEW`:** Các mã mới niêm yết hoặc cổ phiếu UPCoM giao dịch thưa chưa tích lũy đủ 200–252 phiên khớp lệnh để tính `MA200` / `r_12m` được gán `DATA_REVIEW` (`Chưa đủ lịch sử (< 252P)`), không nội suy hay điền khuyết giá ảo.

## 6. Cổng API Mở (`/v1/open/*`, 17 endpoint)
- **Nguồn:** Chỉ đọc từ kho X10 EOD (`stocks_analysis.sqlite` + `signals.sqlite`), **không trộn** giá intraday SSI Live hay iBoard.
- **Khối `meta` chuẩn:** Mọi phản hồi JSON đều kèm `meta.source_attribution`, `meta.disclaimer` (công cụ phân tích học thuật, không phải khuyến nghị đầu tư), và `meta.pure_x10_eod: true`. Tài liệu Swagger tại `/api/docs` và `/api/openapi.json`.

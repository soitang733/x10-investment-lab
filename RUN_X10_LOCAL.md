# X10 Web Platform — local handoff

> **Phạm vi công khai:** Quy trình tái lập chính thức nằm trong `README.md`, `docs/REPRODUCIBILITY.md`, `reproduce.ps1` và GitHub Actions. Các đường dẫn `handoff/checks/...` bên dưới là nhật ký QA lịch sử trên máy phát triển, không nằm trong repo công khai và không phải điều kiện để chạy hoặc kiểm chứng fixture tái lập.

## Bản hoàn thiện web sau yêu cầu bàn giao

Người dùng chốt chỉ hoàn thiện web, không làm lại báo cáo/bìa. Mở `MO-X10.cmd` hoặc `http://127.0.0.1:8870`; xem `BAN-GIAO-WEB.md`. Backend live đã nạp bản sửa HTTP/AI và giữ dữ liệu người dùng. Frontend được phục vụ trực tiếp từ thư mục web; tải lại trang để nhận bản mới.

Kiểm chứng bổ sung: `operator-v12-web-release` có 81 tests Python + JS/chart đạt; `operator-v13-http-release` có 23 tests web đạt; `operator-browser-v9-web-complete` có 18 bước Edge DEMO đạt, không JS/network/HTTP5xx và cleanup xác minh; `operator-http-burst-release` có 32/32 đọc đồng thời đạt. Fixture `tests/fixtures/report_contexts.json` có nhãn input tổng hợp, `test_report_regression.py` giữ nguyên năm assertion báo cáo gốc và thêm hai ca tính toán. Hai kỳ vọng snapshot cũ của file test gốc khi đọc DB sống không được sửa hoặc gọi là đã xanh. Bản kiểm thử cố định thay thế phụ thuộc giá biến động trong suite hồi quy phát hành.

Các sửa cuối gồm guard overlap/hệ số điều chỉnh, UI dữ liệu thiếu và phản hồi BCTC chậm, lỗi AI an toàn, DEMO schema đầy đủ, xóa ticket khi chuẩn bị bán, giải thích lô/khối lượng sai, backlog HTTP 64 và bảng overview cuộn riêng. Claude đã phản hồi BAO-37; xem `handoff/CLAUDE_REVIEW.md`. Phản hồi không thay QA độc lập hoặc nghiệm thu production. Các số liệu và giới hạn nguồn bên dưới vẫn áp dụng.

Ứng dụng dành cho nhà đầu tư cá nhân nghiên cứu tín hiệu, thanh khoản và rủi ro trước khi mô phỏng giao dịch. Chỉ chạy loopback trên Windows; không có lệnh tiền thật. ZIP gốc và thuật toán gốc được giữ nguyên. Đây là bản bàn giao implementation để QA độc lập, chưa là production release.

## Chạy trên máy hiện tại

Cập nhật operator 20/11/2026 (nâng cấp hoàn chỉnh + pipeline SSI V3 704 mã):

- **Server live:** `http://127.0.0.1:8870` (WebSocket `8871`), dùng SDK chính thức `ssi-sdk==3.3.2` trong `.runtime/ssi-v3-python` (Auth không OTP + Data + DATA stream; không đặt lệnh thật).
- **Phạm vi stream realtime:** Khi không đặt `SSI_SYMBOLS`, `x10web/ssi_v3.py:discover_default_symbols` tự khám phá `FPT, SSI, VCB` + rổ `VN30` + tối đa 4 hợp đồng tương lai `41I1*` còn hạn (đã xác minh ngày đáo hạn qua `last_trading_date`, VD `41I1GC000` `2026-12-17`, `41I1H1000` `2027-01-21`, `41I1H3000` `2027-03-18`, `41I1H6000` `2027-06-17`), cùng chỉ số `VNINDEX`/`VN30`. `matched_basis` vẫn giữ `expiry` và `days_to_expiry` đã xác minh khi contract `UNAVAILABLE/STALE` (sau giờ khớp lệnh hoặc kỳ xa), đồng thời giữ `basis`/`basis_pct` trống thay vì bịa giá cũ.
- **Kho EOD / FA / Tín hiệu / Backtest vận hành (`analysis_data/`):** `.\run-ssi-pipeline.ps1` (qua `x10web/ssi_pipeline.py`) đã seed read-only 4.933 tệp thiếu từ `D:\dtata - Copy (2)\scraper_output` sang `scraper_output/`, cập nhật 704/704 mã + `VNINDEX` + corporate actions gần nhất từ SSI V3 (tái tỷ lệ chuỗi cũ trước biên bằng `DNSE_SSI_ADJUSTED` khi chênh tỷ lệ >0.5% để không nhảy bước giá), rồi chạy pipeline X10 gốc (`prepare_analysis_data.build` → `strategy_engine.build` → `backtest_engine.run` → `validate_analysis_data.py`). Kết quả: 704 mã (`1.238.050` dòng `price_daily`, `2.042` phiên `benchmark_daily` tới `2026-11-19`, `5.644` `corporate_actions`), `signals.sqlite` (`704` tín hiệu; snapshot `2026-11-19` với `VNINDEX` 1689.62: `WATCH: 696`, `DATA_REVIEW: 8`, `ta_ready: 696`, `fa_ready: 19`, `fa_pass: 3`), `backtest_report.json` (`backtest_stale: false`, `next-close-cash-v2`), đạt **15/15 assertion** của `validate_analysis_data.py`.
- **Runtime Parquet phụ:** Python hệ thống (`$HOME\.venv`, Python 3.13.17) có sẵn bản `pyarrow` cp312 bị lỗi import; đã cài `pyarrow==21.0.0` (cp313) riêng vào thư mục gitignored `.runtime/pipeline-python` thay vì đụng `$HOME\.venv`.
- **6 module mới & chuyển Telegram → Web:** Đã hoàn thiện parity trên web (thêm autocomplete 704 mã, tóm tắt `VN-Index` + độ rộng sàn `/v1/web/market-summary`, Anomaly Radar tự động, mô phỏng hấp thụ thanh khoản `simulate_only`, `post_trade_impact`, CVaR 95% + biến động năm + chốt bán 1 click + định giá danh mục theo giá SSI mới, bộ lọc/quản lý/xóa rule cảnh báo + đánh dấu đã đọc tất cả + cảnh báo bất thường watchlist, giải thích tín hiệu, 6 bước bộ máy & chẩn đoán `/v1/diagnostics`, cổ tức/chỉ số tài chính, nút chọn nhanh AI). Giữ nguyên toàn bộ 74 file nguồn gốc trong ZIP.

Khởi động/dừng bằng launcher (không cần nhập lại khóa đã cấu hình):

```powershell
.\start-x10.ps1 -Live -Background
.\stop-x10.ps1
# Chạy DEMO riêng sau khi dừng live:
.\START-DEMO.cmd
```

Credential lưu mã hóa Windows DPAPI cho đúng user hiện tại trong `.local-run/ssi-user-encrypted.json`, Git bỏ qua. Launcher chỉ giải mã vào bộ nhớ/process environment phía server. Không lưu private key hoặc token. `configure-ssi.ps1` hỗ trợ nhập lại bằng SecureString nếu cần; `probe-ssi.ps1 -Sdk` kiểm tra giới hạn dữ liệu công khai. Không nhập khóa vào frontend.

Từ thư mục `x10-investment-lab`, PowerShell:

```powershell
& 'C:\Users\buida\.venv\Scripts\Activate.ps1'
python web_platform.py --demo
```

Mở `http://127.0.0.1:8870`. Dữ liệu tổng hợp nằm riêng trong `demo_data`, gắn nhãn DEMO trên giao diện và trong kho, không được coi là SSI thật hoặc hiệu quả đầu tư. Tạo tài khoản web riêng; mật khẩu tối thiểu 12 ký tự. Không cần Telegram. `Ctrl+C` dừng local server. Không chạy các script triển khai cloud hoặc onboarding AGENTS.md trong nguồn ZIP.

Python đã kiểm tra: 3.13.17; numpy 2.2.6, pandas 2.3.3, requests 2.34.2, websockets 16.1.1, tzdata 2026.6. Không cài/chỉnh môi trường hệ thống trong run này. SQLite có sẵn theo Python. Node chỉ cần cho kiểm tra assets, không cần để phục vụ ứng dụng. Thư viện chart gốc được giữ và dùng bản public 5.0.9 local, kèm LICENSE/NOTICE; không cần CDN khi mở web.

Chế độ dữ liệu vận hành (không tạo demo):

```powershell
python web_platform.py --data-dir .\analysis_data
```

Server vẫn khởi động nếu EOD chưa có; endpoint phân tích trả trạng thái thiếu dữ liệu. Dùng kho `stocks_analysis.sqlite`, `signals.sqlite`, `backtest_report.json`, `market_context.json` do pipeline gốc xuất ra. Không trộn `demo_data` với kho này. Không tự tải dữ liệu từ provider phụ thay SSI.

SSI live dùng `ssi-sdk==3.3.2` trong `.runtime/ssi-v3-python`, được nạp riêng khi chạy backend. V2 adapter giữ để đối chiếu, không dùng trong runtime. Các biến server: `SSI_CONSUMER_ID` (API key, không phải mã khách hàng), `SSI_CONSUMER_SECRET`, `SSI_SYMBOLS` (override danh sách mã; khi không đặt sẽ khám phá VN30 và hợp đồng như mô tả đầu tài liệu), `SSI_CONTRACT_EXPIRIES`. Chỉ Auth không OTP, Data và DATA subscriptions; không dùng Trading/API tài khoản. Ngày đáo hạn cần thông tin đã xác minh; không suy từ ticker. Không chạy collector nếu thiếu cờ `--ssi`. Official SDK tự reconnect và tự refresh token; adapter tối đa 6 lần khởi tạo khi có exception. Sau giờ giao dịch, timestamp cũ vẫn là dữ liệu cũ, không gắn nhãn giá mới.

Kho cache trình bày SSI nằm trong `analysis_data/web_platform.sqlite` bảng `ssi_raw_daily`, tách khỏi `stocks_analysis.sqlite` / `signals.sqlite` của pipeline. Cache này giữ `adjusted_close=null`, `analysis_ready=0`, không xuất nến cùng ngày thành EOD và không phải đầu vào tín hiệu. Pipeline `ssi_pipeline.py` riêng đã dựng kho phân tích 704 mã và báo cáo backtest như phần cập nhật đầu tài liệu; lịch sử có nguồn hỗn hợp SSI và bản seed cũ, không phải toàn bộ dữ liệu do SSI tải mới. Việc gắn nhãn `SOURCE_ADJUSTED` và tái tỷ lệ lịch sử cũ dựa trên probe/overlap cần tiếp tục được QA về tính nhất quán corporate actions và thời điểm dữ liệu. Báo cáo backtest tồn tại không đồng nghĩa xác nhận hiệu quả đầu tư. Paper dùng ledger gốc, quote SSI mới hoặc EOD; vị thế vẫn báo DATA_REVIEW khi thiếu tín hiệu.

## Luồng kiểm thử sử dụng

1. Tạo tài khoản → thêm FPT vào Watchlist → Stock Analysis: tín hiệu, lý do, báo cáo gốc, nến/MA/Bollinger/RSI và nét vẽ.
2. Liquidity: spread, độ sâu ba mức, OBI và mốc thời gian sổ lệnh. Trading Lab: vốn 20 triệu VND, số lượng 100, kiểm tra Pre-Trade rồi xác nhận paper.
3. Portfolio: vị thế, tỷ trọng, tương quan, VaR95 một phiên, sample size, thanh khoản và stress. Paper dùng quy tắc khớp gốc (giá gần nhất SSI còn mới hoặc EOD), không khớp theo VWAP độ sâu; UI nói rõ hai mô hình khác nhau.
4. Alerts: tạo điều kiện FPT giá >1 trong DEMO; WebSocket cập nhật chuông. Đánh dấu đã đọc/chưa đọc, lọc mã/loại; bật bản tin watchlist lúc 08:00 hoặc cấp quyền browser notification nếu muốn.
5. Strategy: xếp hạng/danh mục mô hình, mở phần báo cáo backtest. Derivatives: VN30 và VN30-DEMO khớp thời gian, basis/expiry và lịch sử lưu bền.

Daily digest, signal/risk/basis alerts được đánh giá mỗi 60 giây khi server chạy; price/spread rules mỗi 2 giây. Bản tin có gửi bù sau 08:00 khi restart. Dedup lưu trong SQLite. Ngưỡng risk mặc định: một mã >40% tổng tài sản, VaR95 >5% tài sản hoặc thoái vị thế >5 phiên ở 10% ADV. Basis |%| >1% là heuristic tham khảo; chưa điều chỉnh funding/dividend, không phải khuyến nghị arbitrage. Các ngưỡng này không phải mức tin cậy đã hiệu chuẩn.

## Kiểm chứng và giới hạn

- **Kiểm thử tự động sau bản vá cuối (`20/11/2026`):**
  - 71 test tất định trên 8 bộ (`test_ssi_pipeline`, `test_ssi_v3`, `test_ai_bridge`, `test_web_platform`, `test_strategy_engine`, `test_paper_trading`, `test_model_portfolio`, `test_app_security`) đạt trong 26.471s. File ZIP gốc không sửa `test_stock_report.py` đạt `3/5` và lệch `2/5` giá trị P/E hardcode theo snapshot cũ (`NTP P/E TTM 9.2 -> 9.1`, `VPI pe_ttm 52.1 -> 52.2`) do `analysis_data/` đã cập nhật giá SSI V3 mới nhất `2026-11-19`.
  - `handoff/checks/operator-v9-full-x10-upgrade/receipt.json`: `test_web_platform` (`21/21 OK`), `passed: true`.
  - `handoff/checks/operator-browser-v6-full-x10-upgrade/receipt.json`: 15/15 bước Edge headless DEMO đạt, không page/network errors, responsive 390px, `cleanupVerified: true`.
  - `handoff/checks/operator-live-v5-full-x10/receipt.json`: Edge live SSI V3 + kho EOD 704 mã đạt (`passed: true`, `companies: 704`, `backtest_stale: false`, 6 màn hình live `#stock/#market/#liquidity/#strategy/#derivatives/#alerts` đều render sạch không lỗi JS, 4 hợp đồng `41I1*` giữ đúng `expiry` từ `last_trading_date` kể cả khi `STALE` sau giờ giao dịch).
  - Các receipt lỗi/trung gian được giữ nguyên để đối chiếu trung thực (không xóa/ghi đè): `operator-v6-full-x10-upgrade`, `operator-v7-full-x10-upgrade` (lộ thiếu bảng `demo_data` trước khi vá `demo.py`), `operator-live-v4-full-x10` (lộ thiếu `expiry` khi `matched_basis` trả `UNAVAILABLE/STALE`).
- `handoff/checks/operator-v4-ssi-v3/receipt.json`: 51 Python tests, JS syntax và chart tests gốc đạt; thêm một ca ledger live không có kho adjusted sau receipt này cũng đạt trong bộ `test_ssi_v3` (6 ca).
- `handoff/checks/operator-browser-v3-ssi-adapter/receipt.json`: 15 bước Edge DEMO đạt, không page/network errors, cleanup xác minh.
- `handoff/checks/operator-live-v3-bounded-progress/receipt.json`: giá/sổ lệnh/khối ngoại SSI thật, 379 nến raw FPT, biểu đồ Edge thật và timestamp tiếp tục cập nhật. Lần `operator-live-v3` đầu quan sát quá ngắn nên không thấy timestamp tăng; giữ receipt thất bại, sửa harness quan sát tối đa 15 giây.
- `handoff/ssi-v3-sdk-probe.json`, `ssi-v3-adjustment-probe*.json`: mẫu công khai xác minh SDK 3.3.2 parse `IndexTick.value` sai (adapter dùng `raw.p`), và xác minh `get_ohlc_1day_historical` của SSI V3 là `SOURCE_ADJUSTED` khớp hệ số chia cổ tức/tách cổ phiếu qua 5 chữ số thập phân.
- [Đối chiếu thẩm định Claude](handoff/CLAUDE_REVIEW.md): BAO-33, BAO-34, BAO-35 và **BAO-36** (`c8526231-d97c-4131-aeec-96dd36f4f288`) đã phản hồi; review văn bản không thay QA độc lập hay phê duyệt production.

**Cập nhật hoàn thiện thêm (AI live thật đã chạy):**
- **AI Gemini + Tavily thật (`operator-live-v6-ai-real`):** Đã cấu hình khóa mới do Founder cung cấp qua mã hóa Windows DPAPI trong `.local-run/ai-user-encrypted.json` (`GEMINI_API_KEY`, `TAVILY_API_KEY`, `GEMINI_MODEL=gemini-3.1-flash-lite`, `GEMINI_FALLBACK_MODEL=gemini-3.6-flash` — `configure-ai.ps1 -Status` chỉ hiện tên biến, không lộ giá trị). Đã kiểm chứng đầu-cuối trên Edge live tại `http://127.0.0.1:8870/#ai`: `/v1/ai-analysis` trả HTTP 200 trong `8651ms` (`1744` ký tự tiếng Việt nêu đúng tín hiệu FPT `WATCH / MARKET_DEFENSIVE` ngày `2026-11-19`, `P/E TTM 8.62`, `ROE 27.06%`, kèm `2` nguồn trích dẫn Tavily từ `vietstock.vn` và `baodautu.vn`), `pageErrors: []`, `cleanupVerified: true`.

**Giới hạn trung thực còn lại:**
- **Độ phủ FA từ dữ liệu seed lịch sử:** SSI V3 không cung cấp đầy đủ BCTC chi tiết; `financial_annual/quarterly` lấy từ bản mirror `scraper_output` đã seed read-only (hiện 19 mã `fa_ready` ở snapshot `2026-11-19`, trong khi 696 mã `ta_ready`).
- **QA & Telegram:** Chưa thực hiện QA độc lập (`0/2`), chưa phê duyệt production, chưa xóa/ngừng giữ mã `telegram_bot.py` cho đến khi QA & Founder chốt parity. Yêu cầu kỳ thi đề cập NEO, còn implementation này dùng SSI theo xác nhận của human CEO.

- `handoff/checks/v2-sqlite-adapter/receipt.json`: 38 unittest (web + strategy/model/security gốc), JS syntax và chart tests gốc qua.
- `handoff/checks/v4-anomaly-history/receipt.json`: 14 kiểm tra mở rộng nghiệp vụ/web mới qua. Kết quả origin xấu trong log là ca kiểm thử bị từ chối có chủ đích.
- `handoff/checks/browser-v8-complete-local/receipt.json`: Edge headless thực, journey end-to-end, chart canvas/báo cáo gốc, backtest tổng hợp, basis matched, dark/light, 390px; không JS/network errors. Có PNG cùng thư mục.
- `handoff/source-audit.json`: SHA ZIP đúng manifest; 74 tệp nguồn public so với ZIP đều giữ nguyên. Không mở credential entries.
- `handoff/browser-diagnosis.md`, `handoff/vendor-diagnosis.md`: lỗi đã giữ bằng chứng và cách sửa. Không replay suite thất bại mà không đổi giả thuyết/code; runner tạo receipt mới và từ chối tên đã tồn tại, watchdog 100–150 giây.

Tái chạy có chủ đích sau sửa code:

```powershell
python handoff\incremental-check.py ten-receipt-moi
& 'D:\baonguyen company\.runtime\node-v24.22.3-win-x64\node.exe' handoff\browser-check.mjs ten-browser-receipt-moi
```

Browser runner dùng playwright-core đã có trong Python distribution và Edge đã cài, tránh native greenlet hỏng của Python Playwright. Không cài browser hay package mới. Test tạo kho DEMO riêng `demo-<tên receipt>`; dừng child server trong finally.

Không có dữ liệu EOD vận hành trong ZIP. VaR chỉ có giá trị khi dữ liệu adjusted đáng tin cậy, đủ ít nhất 60 cặp phiên liền kề cùng benchmark; không fill-forward hoặc coi khoảng nhiều phiên là một phiên. Nếu không có benchmark calendar, API rủi ro có thể báo thiếu kho. Correlation không xác định cho chuỗi hằng. Order book chỉ nhìn ba mức, không có hàng đợi/hidden liquidity hoặc bảo đảm fill. Đồng timestamp SSI có độ phân giải giây: không có provider sequence nên dùng thứ tự nhận cho tie, giữ raw events để audit; chưa chứng minh tái tạo exchange order chính xác.

AI/news thật đã được kích hoạt qua DPAPI (`GEMINI_API_KEY`, `TAVILY_API_KEY`) và kiểm chứng đầu-cuối (`operator-live-v6-ai-real`) khi người dùng chủ động bấm gửi câu hỏi; vẫn tôn trọng giới hạn rate limit (`5/phút`, `30/ngày`). Original AI/research code (`stock_research.py`, `stock_ai_reply.py`) giữ nguyên. Foreign flow thiếu 20 phiên lịch sử phải báo thiếu baseline, không suy ra không có bất thường.

Không ngừng Telegram: chưa có independent QA hoặc xác nhận parity vận hành. QA độc lập tối đa hai vòng, hiện chưa thực hiện (0/2). Production cần Founder phê duyệt riêng. Nguồn yêu cầu kỳ thi đề cập NEO; SSI là lựa chọn được human CEO xác nhận cho implementation này, chưa có phê duyệt của giảng viên về điều kiện chấm NEO.

## AI Gemini/Tavily (cập nhật 20/11/2026)

Trạng thái: **đã cấu hình DPAPI và kiểm chứng câu trả lời AI thật trên web** (`handoff/checks/operator-live-v6-ai-real/receipt.json`). `x10web/research.py` nối trực tiếp về `stock_research.investment_research` gốc (Gemini Developer API + Tavily); `Handler.research_context` cung cấp dữ liệu SSI + kho EOD 704 mã và đánh dấu `unavailable_sections` nếu mã thiếu FA/TA. `gemini-3.1-flash-lite` được đặt làm `GEMINI_MODEL` chính (kèm `GEMINI_FALLBACK_MODEL=gemini-3.6-flash`) vì đo kiểm thực tế ngày `20/11/2026` cho thấy `gemini-3.1-flash-lite` phản hồi HTTP 200 trong `~1.2s`, còn `gemini-3.6-flash` / `gemini-3.5-flash` bị timeout >12s. Các file `stock_research.py`, `stock_ai_reply.py` giữ nguyên bản gốc 100%.

Quản lý khóa bằng Windows DPAPI (ẩn hoàn toàn, không ghi plaintext vào file hay log):

```powershell
.\configure-ai.ps1            # Gemini bắt buộc, Tavily tùy chọn
.\configure-ai.ps1 -Status    # chỉ liệt kê tên biến đã lưu
.\configure-ai.ps1 -Remove
.\stop-x10.ps1; .\start-x10.ps1 -Live -Background
```

Vì khóa từng được dán qua khung chat, bạn nên xoay (rotate) cặp khóa Gemini/Tavily bằng `.\configure-ai.ps1` khi thuận tiện. Kiểm thử offline + live đã xác minh: `test_ai_bridge.py` (`7/7` ca) và `operator-live-v6-ai-real` (`passed: true`, trả lời FPT `1744` ký tự, `2` nguồn Tavily, `0` page/network error, cleanup xác minh).

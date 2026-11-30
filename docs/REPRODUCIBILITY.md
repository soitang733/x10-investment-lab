# Quy trình tái lập X10 Investment Lab

## Mục tiêu

Quy trình này cho phép người chấm bắt đầu từ một bản clone sạch, dựng dữ liệu tổng hợp công khai, chạy lớp tạo tín hiệu và backtest thật của X10, rồi đối chiếu đầu ra bằng SHA-256. Quy trình không đọc `.env`, không dùng khóa SSI, không gọi mạng dữ liệu và không đưa ra tuyên bố về hiệu quả đầu tư.

## Chạy trên Windows

Yêu cầu Python 3.10 trở lên, Node.js 20 trở lên và PowerShell:

```powershell
git clone https://github.com/soitang733/x10-investment-lab.git
cd x10-investment-lab
.\reproduce.ps1
```

Kết quả đạt phải kết thúc bằng `X10_REPRODUCIBILITY_PASS`. Script thực hiện các bước:

1. Tạo môi trường riêng `.venv-repro`.
2. Cài dependency đã khóa phiên bản từ `requirements-test.txt`.
3. Tạo 360 phiên dữ liệu tổng hợp cho ba mã FPT, SSI và VCB, kết thúc tại ngày cố định `2026-11-27`.
4. Chạy `strategy_engine` thông qua adapter DEMO và chạy `backtest_engine` phiên bản `next-close-realistic-v3`.
5. Chuẩn hóa số lượng dòng, phân bố tín hiệu, chỉ số backtest và giả định khớp lệnh thành JSON.
6. So SHA-256 với `repro_expected.json`.
7. Tự tìm toàn bộ `test_*.py` và chạy từng module trong process cô lập, sau đó chạy bốn test JavaScript. Cách cô lập ngăn cache/thread/patch toàn cục của một suite làm nhiễu suite kế tiếp. Các test cần `analysis_data` vận hành riêng tư được đánh dấu skip rõ ràng trên clone công khai; chúng vẫn chạy trong workspace vận hành có dữ liệu.

## Ranh giới bằng chứng

Fixture có `source=DEMO`, `synthetic=true` và `performance_claim=NONE`. Digest chỉ chứng minh cùng mã nguồn và dependency tạo cùng kết quả tổng hợp; nó không chứng minh lợi nhuận thực tế, không thay thế dữ liệu SSI và không xác nhận toàn bộ lịch sử EOD vận hành.

Chế độ LIVE cần khóa SSI của chính người chạy. Kho `analysis_data` vận hành, dữ liệu tài khoản, credential và log không được commit. Kết quả backtest vận hành trong báo cáo phải được đánh giá riêng về nguồn lịch sử, corporate action, survivorship bias và độ trễ báo cáo tài chính.

Kết quả tái lập và SHA-256 ở trên áp dụng cho dữ liệu mẫu tổng hợp. Backtest vận hành sử dụng tập mã hiện còn niêm yết, nên có thể bỏ sót các mã đã hủy niêm yết trong kỳ kiểm thử. Kho lịch sử lưu cả dữ liệu kế thừa DNSE, DNSE đã điều chỉnh và KBS bên cạnh SSI FastConnect/SSI iBoard. Luồng cập nhật thị trường hiện hành dùng SSI. Khi đối chiếu một lần chạy thực tế, kiểm tra danh sách nguồn trong `historical_lineage_sources` tại `/v1/web/status`. Báo cáo hiệu quả chiến lược cần nêu rõ giới hạn của tập mã, dữ liệu điều chỉnh và kỳ đánh giá ngoài mẫu.

## Cập nhật chuẩn có kiểm soát

Không sửa trực tiếp SHA-256. Chỉ sau khi chủ động duyệt thay đổi công thức hoặc fixture mới chạy:

```powershell
python reproduce.py --update-expected
python reproduce.py
```

Commit thay đổi mã và `repro_expected.json` trong cùng một commit, kèm giải thích vì sao đầu ra thay đổi. GitHub Actions chạy lại quy trình trên mọi push và pull request.

## Truy vết dữ liệu vận hành và kiểm tra production

Pipeline EOD ghi `analysis_data/run_manifest.json` sau khi validation đạt. Manifest lưu tên tệp tương đối, kích thước, SHA-256, số dòng các bảng chính, nguồn SSI và ngày dữ liệu mới nhất; manifest không lưu credential, nội dung `.env` hoặc đường dẫn tuyệt đối.

Endpoint `GET /v1/web/data-quality` cung cấp trạng thái validation, tính toàn vẹn artifact và các lần đồng bộ gần nhất. Có thể kiểm tra một bản deploy chỉ đọc bằng:

```powershell
python production_smoke.py --base-url https://ten-mien-x10.example
```

Lệnh kiểm tra trang chính, health, trạng thái web, chất lượng dữ liệu và Open API health; trả mã thoát khác 0 nếu có tuyến lỗi.

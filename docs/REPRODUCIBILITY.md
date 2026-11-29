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
7. Chạy test Python phát hành và bốn test JavaScript.

## Ranh giới bằng chứng

Fixture có `source=DEMO`, `synthetic=true` và `performance_claim=NONE`. Digest chỉ chứng minh cùng mã nguồn và dependency tạo cùng kết quả tổng hợp; nó không chứng minh lợi nhuận thực tế, không thay thế dữ liệu SSI và không xác nhận toàn bộ lịch sử EOD vận hành.

Chế độ LIVE cần khóa SSI của chính người chạy. Kho `analysis_data` vận hành, dữ liệu tài khoản, credential và log không được commit. Kết quả backtest vận hành trong báo cáo phải được đánh giá riêng về nguồn lịch sử, corporate action, survivorship bias và độ trễ báo cáo tài chính.

## Cập nhật chuẩn có kiểm soát

Không sửa trực tiếp SHA-256. Chỉ sau khi chủ động duyệt thay đổi công thức hoặc fixture mới chạy:

```powershell
python reproduce.py --update-expected
python reproduce.py
```

Commit thay đổi mã và `repro_expected.json` trong cùng một commit, kèm giải thích vì sao đầu ra thay đổi. GitHub Actions chạy lại quy trình trên mọi push và pull request.

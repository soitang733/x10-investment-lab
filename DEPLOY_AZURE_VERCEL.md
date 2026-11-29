# Hướng dẫn Deploy X10 Investment Lab lên Azure VM + Vercel

## Kiến trúc tổng thể
- **Vercel (`https://<ten-app>.vercel.app`)**: Phục vụ giao diện tĩnh `web/` và proxy các route `/v1/*`, `/api/*`, `/health` về backend Azure qua `vercel.json` (cùng origin nên Cookie đăng nhập web, CSRF và 17 Open API hoạt động bình thường).
- **Azure VM (Ubuntu 24.04 + Caddy + Python + SQLite)**:
  - **Caddy (443 HTTPS tự động)**: Reverse proxy `/` -> `127.0.0.1:8870` và `/events` (WebSocket) -> `127.0.0.1:8871`.
  - **`x10-web.service` (24/7)**: Chạy `web_platform.py`. Tự kích hoạt `--ssi` (Hybrid Realtime + EOD) nếu `.env` có `SSI_CONSUMER_ID` và `SSI_CONSUMER_SECRET`; ngược lại chạy thuần EOD an toàn.
  - **`x10-eod.timer` (16:30 & 18:30 T2–T6 giờ VN)**: Chạy `deploy/daily_eod_job.py` để kéo phiên mới (cửa sổ 20 ngày gần nhất + mã niêm yết mới), build nguyên tử `stocks_analysis.sqlite` + `signals.sqlite`, chạy `validate_analysis_data.py` rồi mới restart `x10-web`.
  - **`x10-db-maint.timer` (03:00 Chủ nhật hằng tuần)**: Xóa tick realtime cũ > 7 ngày trong `web_platform.sqlite`, hết hạn session và chạy `VACUUM` giữ trống ổ đĩa 30 GB.

---

## Bước 1: Đặt DNS Name trên Azure Portal
1. Mở VM `vm-x10-lab` trên Azure Portal -> mục **Overview** -> bấm **Configure** ở dòng **DNS name**.
2. Nhập tên nhãn (ví dụ: `x10-lab`) -> **Save**.
3. Bạn sẽ có tên miền công khai dạng: `x10-lab.eastasia.cloudapp.azure.com`.

## Bước 2: Đóng gói gọn nhẹ trên máy Windows
Chạy PowerShell tại thư mục dự án (thay bằng DNS thật của bạn):

```powershell
Set-Location "d:\baonguyen company\state\workspaces\bao-nguyen\x10-investment-lab"
.\deploy\pack_for_azure.ps1 -AzureDomain "x10-lab.eastasia.cloudapp.azure.com"
```

Script sẽ tự động:
- Cập nhật đích proxy trong `vercel.json`.
- Loại bỏ `.runtime/` Windows, `scraper_output/`, `demo_data/`, `handoff/`, `.local-run/`.
- Dọn tick realtime > 7 ngày + `VACUUM` **trên bản sao staging** (không đụng DB gốc dưới máy bạn), rồi nén thành `deploy\x10-azure-bundle.tar.gz`.

## Bước 3: Upload & Cài đặt tự động trên Azure VM
```powershell
scp -i "$HOME\.ssh\vm-x10-lab_key.pem" ".\deploy\x10-azure-bundle.tar.gz" azureuser@x10-lab.eastasia.cloudapp.azure.com:~/
ssh -i "$HOME\.ssh\vm-x10-lab_key.pem" azureuser@x10-lab.eastasia.cloudapp.azure.com
```

Trong terminal SSH của Ubuntu:
```bash
sudo mkdir -p /opt/x10
sudo tar -xzf ~/x10-azure-bundle.tar.gz -C /opt/x10
sudo bash /opt/x10/deploy/setup_azure_vm.sh x10-lab.eastasia.cloudapp.azure.com
```

### Tùy chọn: Bật SSI Realtime + AI Gemini trên VM
Nếu muốn chạy chế độ Hybrid (vừa SSI live trong phiên vừa tự cập nhật EOD 16:30):
```bash
sudo nano /opt/x10/.env   # điền SSI_CONSUMER_ID, SSI_CONSUMER_SECRET, GEMINI_API_KEY
sudo systemctl restart x10-web
```

## Bước 4: Deploy Frontend lên Vercel
Tại máy Windows:
```powershell
npx vercel login
npx vercel --prod
```
Sau khi có URL từ Vercel (VD `x10-investment-lab.vercel.app`), quay lại SSH thêm domain Vercel vào `X10_PUBLIC_ORIGINS` trong `/opt/x10/.env`:
```bash
sudo sed -i 's|^X10_PUBLIC_ORIGINS=.*|X10_PUBLIC_ORIGINS=https://x10-lab.eastasia.cloudapp.azure.com,https://x10-investment-lab.vercel.app|' /opt/x10/.env
sudo systemctl restart x10-web
```

## Bước 5: Kiểm tra & Vận hành hằng ngày
- Kiểm tra web & API Docs:
  - `https://x10-investment-lab.vercel.app/#api`
  - `https://x10-investment-lab.vercel.app/api/docs`
  - `https://x10-lab.eastasia.cloudapp.azure.com/v1/open/health`
- Xem lịch chạy EOD & nhật ký trên VM:
  ```bash
  systemctl list-timers --all | grep x10
  journalctl -u x10-eod -n 50 --no-pager
  cat /opt/x10/analysis_data/last_daily_eod_run.json
  ```
- **Khi hết 1 tháng cuối kỳ (dừng tính tiền 100%):** Vào Azure Portal -> **Resource groups -> `rg-x10-lab` -> Delete resource group**.

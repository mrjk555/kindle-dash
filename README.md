# Kindle Paperwhite 3 Dashboard (Thời tiết + Newsfeed)

Mẫu dự án tạo ảnh dashboard **`1072 × 1448`** (grayscale PNG) cho **Kindle Paperwhite 3** theo kiến trúc không cần server tại nhà (**GitHub Actions + GitHub Pages / Cloudflare Worker**).

## Cấu trúc thư mục

- `render_dashboard.py`: Script Python (`Pillow`) lấy dữ liệu thời tiết từ **Open-Meteo** và tin tức từ **RSS** (mặc định VnExpress, Tuổi Trẻ, Hacker News), xuất ra ảnh `output/dashboard.png` đúng chuẩn `1072 × 1448`.
- `.github/workflows/render.yml`: Workflow GitHub Actions tự động chạy mỗi 30 phút và xuất ảnh lên nhánh `gh-pages` (hoặc đẩy sang Cloudflare KV).
- `cloudflare/worker.js`: Mã nguồn mẫu nếu bạn muốn phát ảnh qua Cloudflare Worker + KV (tương thích tốt cả HTTP lẫn HTTPS).
- `kindle/dash.sh`: Script mẫu phía Kindle PW3 (đã jailbreak + cài `FBInk`) để tải ảnh và vẽ lên màn hình.

## 1. Test nhanh trên máy tính Windows/Mac/Linux

1. Cài Python 3.10+ và cài thư viện:
   ```bash
   pip install -r requirements.txt
   ```
2. Chạy thử lấy dữ liệu thật (cần mạng):
   ```bash
   python render_dashboard.py
   ```
   Hoặc chạy chế độ dữ liệu mẫu offline:
   ```bash
   python render_dashboard.py --mock
   ```
3. Mở file `output/dashboard.png` để kiểm tra bố cục, font chữ tiếng Việt và cỡ chữ.

## 2. Tùy chỉnh nội dung & giao diện

Mở file `render_dashboard.py` và sửa phần cấu hình ở đầu file:
- `CITY_NAME`, `LATITUDE`, `LONGITUDE`: Đổi địa điểm dự báo thời tiết (ví dụ TP.HCM: `10.8231`, `106.6297`).
- `RSS_FEEDS`: Thêm/bớt nguồn RSS báo Việt Nam hoặc quốc tế.
- `MAX_NEWS_ITEMS`: Số lượng tin tức hiển thị tối đa.
- Font chữ: Mặc định tự tìm font trong `./fonts/`, font hệ thống Windows (`Segoe UI` / `Arial`), hoặc `Noto Sans` trên Linux. Bạn có thể bỏ file `.ttf` yêu thích vào thư mục `fonts/` (đặt tên `NotoSans-Regular.ttf` và `NotoSans-Bold.ttf`).

## 3. Triển khai miễn phí không cần server riêng

### Cách dễ nhất: GitHub Actions + GitHub Pages
1. Tạo repository mới trên GitHub và push toàn bộ thư mục này lên.
2. Vào **Settings → Actions → General**, bật **Read and write permissions** cho `Workflow permissions`.
3. Chạy thử workflow trong tab **Actions → Render Kindle PW3 Dashboard → Run workflow**.
4. Sau khi workflow chạy xong, vào **Settings → Pages**, chọn nguồn là nhánh **`gh-pages`** (thư mục `/ (root)`).
5. Ảnh của bạn sẽ luôn được cập nhật tự động tại địa chỉ:
   `https://<tên-github-của-bạn>.github.io/<tên-repo>/dashboard.png`

### Cách qua Cloudflare Worker + KV (hỗ trợ HTTP nếu cần)
1. Tạo 1 KV Namespace trên Cloudflare, upload code `cloudflare/worker.js` vào Worker và bind `DASHBOARD_KV`.
2. Thêm các secret `CF_ACCOUNT_ID`, `CF_KV_NAMESPACE_ID`, `CF_API_TOKEN` và biến `USE_CLOUDFLARE_KV = true` trong GitHub Repo Settings, rồi bỏ comment bước Cloudflare KV trong `.github/workflows/render.yml`.

# Kindle Paperwhite 3 Dashboard (Thời tiết + Âm lịch + Newsfeed)

Repo này tùy biến [pascalw/kindle-dash](https://github.com/pascalw/kindle-dash) cho **Kindle Paperwhite 3 (`1072 × 1448`)** tại Việt Nam:

- **Cloud Renderer (miễn phí trên GitHub Actions + GitHub Pages):** `render_dashboard.py` chạy mỗi 30 phút để lấy thời tiết + AQI (Open-Meteo), tính ngày Âm lịch + Giờ Hoàng Đạo (UTC+7), tổng hợp tin tức từ các nguồn RSS và xuất ra `dashboard.png` (`1072 × 1448`).
- **Kindle Client (`src/` + `KUAL/kindle-dash/`):** Dùng sẵn `next-wakeup` và `xh` của `kindle-dash`, ưu tiên `fbink` trên PW3, tự động đồng bộ ảnh từ `https://mrjk555.github.io/kindle-dash/dashboard.png` theo múi giờ `Asia/Ho_Chi_Minh`.

## Cấu trúc các file chính

- `render_dashboard.py`: Script Python (`Pillow`) render layout báo giấy E-ink.
- `requirements.txt`: Thư viện Python (`pillow>=10.0.0`).
- `.github/workflows/render.yml`: Workflow tự động render mỗi 30 phút và đẩy lên nhánh `gh-pages`.
- `.github/workflows/ci.yml`: Kiểm tra syntax shell script trong `src/`.
- `src/local/fetch-dashboard.sh`: Tải `dashboard.png` từ GitHub Pages của bạn.
- `src/local/env.sh`: Cấu hình múi giờ `Asia/Ho_Chi_Minh` và lịch tải `5,35 * * * *`.
- `src/dash.sh`, `src/stop.sh`: Vòng lặp cập nhật hỗ trợ cả `fbink` lẫn `eips`, không tắt framework đọc sách mặc định trừ khi bật `STOP_FRAMEWORK=true`.
- `KUAL/kindle-dash/menu.json`: Menu KUAL gồm cả nút **Start** và **Stop** Dashboard.

## Dọn dẹp các file cũ từ bản fork (khuyến nghị)

Trên repo `mrjk555/kindle-dash`, bạn có thể xóa các file thừa không dùng tới:
- `render.yml` (ở thư mục gốc — giữ lại `.github/workflows/render.yml`).
- `docs/screenshotter/` (tool chụp ảnh web cũ).
- `example/photo.jpg`, `example/example.png`.

## Cách tùy chỉnh nhanh

- **Đổi thành phố thời tiết:** Sửa `DASH_CITY`, `DASH_LAT`, `DASH_LON` trong `.github/workflows/render.yml` (và giá trị mặc định trong `render_dashboard.py`).
- **Đổi nguồn tin RSS:** Sửa danh sách `RSS_FEEDS` ở đầu `render_dashboard.py`.
- **Xem ảnh kết quả:** `https://mrjk555.github.io/kindle-dash/dashboard.png` (hoặc mở file `dashboard.png` trên nhánh `gh-pages`).

#!/usr/bin/env sh

# Cấu hình dành cho Việt Nam & Kindle Paperwhite 3
export WIFI_TEST_IP=${WIFI_TEST_IP:-1.1.1.1}
# Cập nhật mỗi 30 phút (lệch 5 phút sau khi GitHub Actions chạy ở :00 và :30)
export REFRESH_SCHEDULE=${REFRESH_SCHEDULE:-"5,35 * * * *"}
export TIMEZONE=${TIMEZONE:-"Asia/Ho_Chi_Minh"}

# Số lần refresh từng phần trước khi full-refresh xóa bóng ma e-ink
export FULL_DISPLAY_REFRESH_RATE=${FULL_DISPLAY_REFRESH_RATE:-6}

# Nếu khoảng thời gian chờ tới lần cập nhật tiếp theo > SLEEP_SCREEN_INTERVAL thì hiện sleeping.png
export SLEEP_SCREEN_INTERVAL=${SLEEP_SCREEN_INTERVAL:-3600}

# Đặt true nếu muốn tắt hẳn giao diện đọc sách của Kindle khi chạy dashboard (phải reboot để đọc lại)
export STOP_FRAMEWORK=${STOP_FRAMEWORK:-false}

export LOW_BATTERY_REPORTING=${LOW_BATTERY_REPORTING:-false}
export LOW_BATTERY_THRESHOLD_PERCENT=10

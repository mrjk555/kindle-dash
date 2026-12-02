"""
Kindle Paperwhite 3 (1072 x 1448) Weather & Newsfeed Dashboard Renderer.

Generates an 8-bit grayscale PNG optimized for e-ink displays using Open-Meteo
weather data and configurable RSS newsfeeds.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

# ============================================================================
# CẤU HÌNH NGƯỜI DÙNG (Chỉnh sửa trực tiếp tại đây)
# ============================================================================
WIDTH = 1072
HEIGHT = 1448
MARGIN_X = 52
MARGIN_Y = 46

# Địa điểm dự báo thời tiết (Mặc định: Hà Nội; TP.HCM: 10.8231, 106.6297)
CITY_NAME = os.getenv("DASH_CITY", "Hà Nội")
LATITUDE = float(os.getenv("DASH_LAT", "21.0285"))
LONGITUDE = float(os.getenv("DASH_LON", "105.8542"))
TIMEZONE_NAME = os.getenv("DASH_TZ", "Asia/Ho_Chi_Minh")

# Danh sách nguồn RSS (tên hiển thị, URL RSS)
RSS_FEEDS: list[tuple[str, str]] = [
    ("VnExpress", "https://vnexpress.net/rss/tin-moi-nhat.rss"),
    ("Tuổi Trẻ", "https://tuoitre.vn/rss/tin-moi-nhat.rss"),
    ("Hacker News", "https://hnrss.org/frontpage"),
]
MAX_NEWS_ITEMS = 7
REQUEST_TIMEOUT = 15

# Bảng màu thang xám cho E-ink (0 = đen tuyệt đối, 255 = trắng)
WHITE = 255
BLACK = 0
DARK_GRAY = 55
MID_GRAY = 120
LIGHT_GRAY = 205
BG_CARD = 242

WMO_DESCRIPTIONS_VI: dict[int, str] = {
    0: "Trời quang",
    1: "Ít mây",
    2: "Mây rải rác",
    3: "Nhiều mây",
    45: "Sương mù",
    48: "Sương muối",
    51: "Mưa phùn nhẹ",
    53: "Mưa phùn vừa",
    55: "Mưa phùn dày",
    61: "Mưa nhỏ",
    63: "Mưa vừa",
    65: "Mưa to",
    71: "Tuyết nhẹ",
    80: "Mưa rào nhẹ",
    81: "Mưa rào vừa",
    82: "Mưa rào lớn",
    95: "Dông",
    96: "Dông kèm mưa đá",
    99: "Dông mạnh",
}

WEEKDAYS_VI = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "CN"]


def get_local_now() -> datetime:
    """Return current local datetime, falling back to UTC+7 on Windows."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(TIMEZONE_NAME))
    except Exception:
        return datetime.now(timezone(timedelta(hours=7)))


def find_font_pair() -> tuple[str, str]:
    """Locate regular and bold TrueType fonts supporting Vietnamese Unicode."""
    base_dir = Path(__file__).resolve().parent
    candidates = [
        # 1. Font đặt cạnh project (ưu tiên cao nhất)
        (base_dir / "fonts" / "NotoSans-Regular.ttf", base_dir / "fonts" / "NotoSans-Bold.ttf"),
        (base_dir / "fonts" / "Inter-Regular.ttf", base_dir / "fonts" / "Inter-Bold.ttf"),
        (base_dir / "fonts" / "Roboto-Regular.ttf", base_dir / "fonts" / "Roboto-Bold.ttf"),
        # 2. Windows system fonts
        (Path(r"C:\Windows\Fonts\segoeui.ttf"), Path(r"C:\Windows\Fonts\segoeuib.ttf")),
        (Path(r"C:\Windows\Fonts\arial.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf")),
        (Path(r"C:\Windows\Fonts\tahoma.ttf"), Path(r"C:\Windows\Fonts\tahomabd.ttf")),
        # 3. Ubuntu / GitHub Actions fonts (fonts-noto-core / fonts-dejavu-core)
        (
            Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        ),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
    ]
    for regular, bold in candidates:
        if regular.exists() and bold.exists():
            return str(regular), str(bold)
    raise FileNotFoundError(
        "Không tìm thấy font TrueType hỗ trợ tiếng Việt. "
        "Hãy đặt font vào thư mục ./fonts/ hoặc cài fonts-noto-core."
    )


def load_fonts() -> dict[str, ImageFont.FreeTypeFont]:
    """Load font sizes tuned for 1072x1448 e-ink readability."""
    regular_path, bold_path = find_font_pair()
    return {
        "hero_temp": ImageFont.truetype(bold_path, 118),
        "city": ImageFont.truetype(bold_path, 44),
        "h1": ImageFont.truetype(bold_path, 34),
        "h2": ImageFont.truetype(bold_path, 28),
        "body_bold": ImageFont.truetype(bold_path, 26),
        "body": ImageFont.truetype(regular_path, 25),
        "meta": ImageFont.truetype(regular_path, 21),
        "meta_bold": ImageFont.truetype(bold_path, 21),
        "small": ImageFont.truetype(regular_path, 19),
    }


def fetch_url_bytes(url: str) -> bytes:
    """Fetch remote URL with browser-like User-Agent."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (compatible; KindlePW3Dashboard/1.0; +https://open-meteo.com)"
            )
        },
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
        return resp.read()


def fetch_weather() -> dict[str, Any]:
    """Fetch current, hourly, and daily weather forecast from Open-Meteo."""
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={LATITUDE}&longitude={LONGITUDE}"
        f"&current=temperature_2m,relative_humidity_2m,apparent_temperature,"
        f"weather_code,wind_speed_10m"
        f"&hourly=temperature_2m,precipitation_probability,weather_code"
        f"&daily=weather_code,temperature_2m_max,temperature_2m_min,"
        f"precipitation_probability_max"
        f"&timezone={TIMEZONE_NAME}&forecast_days=5"
    )
    return json.loads(fetch_url_bytes(url).decode("utf-8"))


def strip_html(raw: str) -> str:
    """Clean HTML tags and normalize whitespace from RSS fields."""
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_pubdate(raw_date: str) -> datetime:
    """Parse RFC822 or ISO8601 RSS dates into naive/aware timestamps for sorting."""
    if not raw_date:
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        dt = parsedate_to_datetime(raw_date.strip())
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(raw_date.strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)


def fetch_rss_items() -> list[dict[str, Any]]:
    """Fetch and merge news items from configured RSS/Atom feeds."""
    items: list[dict[str, Any]] = []
    local_tz = get_local_now().tzinfo

    for source_name, feed_url in RSS_FEEDS:
        try:
            raw_xml = fetch_url_bytes(feed_url)
            root = ET.fromstring(raw_xml)
        except Exception as exc:
            print(f"[WARN] Không đọc được RSS '{source_name}': {exc}")
            continue

        # RSS 2.0
        for node in root.findall(".//item")[:8]:
            title = strip_html(node.findtext("title") or "")
            if not title:
                continue
            pub_dt = parse_pubdate(node.findtext("pubDate") or "")
            local_time = (
                pub_dt.astimezone(local_tz).strftime("%H:%M")
                if pub_dt.year > 1970
                else ""
            )
            desc = strip_html(node.findtext("description") or "")
            items.append(
                {
                    "source": source_name,
                    "title": title,
                    "summary": desc,
                    "time_str": local_time,
                    "dt": pub_dt,
                }
            )

        # Atom fallback
        atom_ns = "{http://www.w3.org/2005/Atom}"
        for entry in root.findall(f".//{atom_ns}entry")[:8]:
            title = strip_html(entry.findtext(f"{atom_ns}title") or "")
            if not title:
                continue
            raw_dt = (
                entry.findtext(f"{atom_ns}updated")
                or entry.findtext(f"{atom_ns}published")
                or ""
            )
            pub_dt = parse_pubdate(raw_dt)
            local_time = (
                pub_dt.astimezone(local_tz).strftime("%H:%M")
                if pub_dt.year > 1970
                else ""
            )
            summary = strip_html(entry.findtext(f"{atom_ns}summary") or "")
            items.append(
                {
                    "source": source_name,
                    "title": title,
                    "summary": summary,
                    "time_str": local_time,
                    "dt": pub_dt,
                }
            )

    items.sort(key=lambda x: x["dt"], reverse=True)
    return items[:MAX_NEWS_ITEMS]


def get_mock_data() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Offline sample data for testing layout without internet access."""
    now = get_local_now()
    hourly_times = [(now + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(16)]
    daily_dates = [(now + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5)]

    weather = {
        "current": {
            "temperature_2m": 24.6,
            "apparent_temperature": 26.1,
            "relative_humidity_2m": 74,
            "wind_speed_10m": 11.5,
            "weather_code": 2,
        },
        "hourly": {
            "time": hourly_times,
            "temperature_2m": [25, 25, 24, 24, 23, 22, 22, 21, 21, 20, 20, 21, 22, 23, 25, 26],
            "precipitation_probability": [10, 10, 20, 25, 40, 35, 20, 15, 10, 10, 10, 5, 5, 10, 15, 20],
            "weather_code": [2, 2, 3, 3, 61, 61, 3, 2, 1, 1, 1, 1, 2, 2, 2, 1],
        },
        "daily": {
            "time": daily_dates,
            "weather_code": [2, 61, 3, 1, 0],
            "temperature_2m_max": [27, 25, 26, 28, 29],
            "temperature_2m_min": [20, 19, 19, 20, 21],
            "precipitation_probability_max": [20, 75, 30, 10, 5],
        },
    }

    news = [
        {
            "source": "VnExpress",
            "title": "Thời tiết miền Bắc chuyển mát, cuối tuần có nắng nhẹ và ít mưa",
            "summary": "Nhiệt độ trung bình ban ngày dao động từ 24 đến 28 độ C, độ ẩm dễ chịu.",
            "time_str": "14:45",
        },
        {
            "source": "Tuổi Trẻ",
            "title": "Nhiều địa phương đẩy mạnh ứng dụng dữ liệu mở vào cảnh báo thiên tai",
            "summary": "Hệ thống trạm đo tự động giúp cập nhật lượng mưa theo thời gian thực.",
            "time_str": "14:10",
        },
        {
            "source": "Hacker News",
            "title": "Show HN: Turning an old e-reader into a low-power ambient dashboard",
            "summary": "Using RTC wakeups and grayscale PNGs to achieve multi-week battery life.",
            "time_str": "13:30",
        },
        {
            "source": "VnExpress",
            "title": "Mở rộng tuyến đường sắt đô thị và hạ tầng giao thông kết nối vùng",
            "summary": "Dự án dự kiến rút ngắn thời gian di chuyển giữa các khu vực trọng điểm.",
            "time_str": "12:50",
        },
        {
            "source": "Tuổi Trẻ",
            "title": "Xu hướng dùng màn hình giấy điện tử e-ink cho thiết bị gia đình tiết kiệm điện",
            "summary": "Màn hình chỉ tiêu thụ năng lượng khi thay đổi nội dung hiển thị.",
            "time_str": "11:20",
        },
        {
            "source": "VnExpress",
            "title": "Giá năng lượng thế giới biến động nhẹ trong phiên giao dịch đầu tuần",
            "summary": "Các chuyên gia dự báo nguồn cung vẫn ổn định trong quý tới.",
            "time_str": "10:05",
        },
        {
            "source": "Hacker News",
            "title": "Open-Meteo: Free weather API without requiring keys for personal projects",
            "summary": "Fast JSON weather endpoints ideal for embedded displays and scripts.",
            "time_str": "09:15",
        },
    ]
    return weather, news


def text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0])


def wrap_text_by_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    """Wrap text strictly by rendered pixel width for proportional fonts."""
    words = text.split()
    if not words:
        return []

    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if text_width(draw, candidate, font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
            if len(lines) == max_lines:
                break

    if len(lines) < max_lines:
        lines.append(current)

    # Nếu văn bản vẫn còn dư, thêm dấu "..." vào dòng cuối
    joined_used = " ".join(lines)
    if len(joined_used) < len(" ".join(words)) and lines:
        last = lines[-1]
        while last and text_width(draw, last + "...", font) > max_width:
            last = last[:-1].rstrip()
        lines[-1] = last + "..."

    return lines


def draw_weather_icon(
    draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int, wmo_code: int
) -> None:
    """Draw crisp monochrome vector weather icons suitable for e-ink."""
    r = size // 4
    line_w = max(3, size // 22)

    def draw_sun(sx: int, sy: int, sr: int) -> None:
        draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), outline=BLACK, width=line_w)
        ray_in = int(sr * 1.35)
        ray_out = int(sr * 1.85)
        import math

        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            x1 = sx + int(ray_in * math.cos(rad))
            y1 = sy + int(ray_in * math.sin(rad))
            x2 = sx + int(ray_out * math.cos(rad))
            y2 = sy + int(ray_out * math.sin(rad))
            draw.line((x1, y1, x2, y2), fill=BLACK, width=line_w)

    def draw_cloud(ox: int, oy: int, scale: float = 1.0, fill_white: bool = True) -> None:
        w = int(size * 0.72 * scale)
        h = int(size * 0.34 * scale)
        left = ox - w // 2
        top = oy - h // 4
        # Nền trắng che các tia nắng phía sau nếu có
        if fill_white:
            draw.rounded_rectangle(
                (left, top + h // 3, left + w, top + h + h // 3),
                radius=h // 2,
                fill=WHITE,
                outline=BLACK,
                width=line_w,
            )
        else:
            draw.rounded_rectangle(
                (left, top + h // 3, left + w, top + h + h // 3),
                radius=h // 2,
                outline=BLACK,
                width=line_w,
            )
        # Bầu mây phía trên
        c1_r = int(h * 0.62)
        c2_r = int(h * 0.48)
        draw.ellipse(
            (ox - c1_r - int(w * 0.08), top - c1_r // 2, ox + c1_r - int(w * 0.08), top + int(c1_r * 1.5)),
            fill=WHITE,
            outline=BLACK,
            width=line_w,
        )
        draw.ellipse(
            (ox + int(w * 0.05), top, ox + int(w * 0.05) + c2_r * 2, top + c2_r * 2),
            fill=WHITE,
            outline=BLACK,
            width=line_w,
        )
        # Xóa đường viền bên trong bụng mây cho sạch
        draw.rounded_rectangle(
            (left + line_w, top + h // 3 + line_w, left + w - line_w, top + h + h // 3 - line_w),
            radius=max(1, h // 2 - line_w),
            fill=WHITE,
        )

    if wmo_code in (0, 1):
        draw_sun(cx, cy, r)
    elif wmo_code == 2:
        draw_sun(cx - int(size * 0.16), cy - int(size * 0.14), int(r * 0.8))
        draw_cloud(cx + int(size * 0.05), cy + int(size * 0.08), scale=0.9)
    elif wmo_code in (3, 45, 48):
        draw_cloud(cx, cy, scale=1.0)
        if wmo_code in (45, 48):
            for offset in (int(size * 0.28), int(size * 0.39)):
                draw.line(
                    (cx - int(size * 0.3), cy + offset, cx + int(size * 0.3), cy + offset),
                    fill=DARK_GRAY,
                    width=line_w,
                )
    elif wmo_code in (95, 96, 99):
        draw_cloud(cx, cy - int(size * 0.1), scale=0.95)
        bolt = [
            (cx + int(size * 0.02), cy + int(size * 0.14)),
            (cx - int(size * 0.08), cy + int(size * 0.3)),
            (cx + int(size * 0.02), cy + int(size * 0.3)),
            (cx - int(size * 0.06), cy + int(size * 0.45)),
        ]
        draw.line(bolt, fill=BLACK, width=line_w + 1)
    else:
        # Mưa / mưa rào
        draw_cloud(cx, cy - int(size * 0.1), scale=0.95)
        for dx in (-int(size * 0.2), 0, int(size * 0.2)):
            x1 = cx + dx
            y1 = cy + int(size * 0.18)
            draw.line((x1, y1, x1 - int(size * 0.07), y1 + int(size * 0.17)), fill=BLACK, width=line_w)


def render_dashboard(
    weather: dict[str, Any], news_items: list[dict[str, Any]], output_path: Path
) -> None:
    """Render the full 1072x1448 grayscale PNG dashboard."""
    img = Image.new("L", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)
    fonts = load_fonts()
    now = get_local_now()
    content_w = WIDTH - 2 * MARGIN_X

    # ------------------------------------------------------------------------
    # 1. HEADER BAR
    # ------------------------------------------------------------------------
    weekday_str = WEEKDAYS_VI[now.weekday()]
    date_str = f"{weekday_str}, {now.strftime('%d/%m/%Y')}"
    draw.text((MARGIN_X, MARGIN_Y), CITY_NAME.upper(), font=fonts["city"], fill=BLACK)
    date_w = text_width(draw, date_str, fonts["h2"])
    draw.text(
        (WIDTH - MARGIN_X - date_w, MARGIN_Y + 10),
        date_str,
        font=fonts["h2"],
        fill=DARK_GRAY,
    )
    y = MARGIN_Y + 64
    draw.line((MARGIN_X, y, WIDTH - MARGIN_X, y), fill=BLACK, width=3)

    # ------------------------------------------------------------------------
    # 2. HIỆN TẠI + DỰ BÁO THEO GIỜ
    # ------------------------------------------------------------------------
    current = weather.get("current", {})
    temp = round(current.get("temperature_2m", 0))
    feels = round(current.get("apparent_temperature", temp))
    humidity = round(current.get("relative_humidity_2m", 0))
    wind = round(current.get("wind_speed_10m", 0))
    wmo = int(current.get("weather_code", 0))
    desc = WMO_DESCRIPTIONS_VI.get(wmo, "Nhiều mây")

    y += 22
    # Icon bên trái
    draw_weather_icon(draw, MARGIN_X + 76, y + 76, size=132, wmo_code=wmo)

    # Nhiệt độ lớn ở giữa
    temp_str = f"{temp}°"
    draw.text((MARGIN_X + 178, y + 6), temp_str, font=fonts["hero_temp"], fill=BLACK)
    temp_w = text_width(draw, temp_str, fonts["hero_temp"])

    # Chi tiết bên phải nhiệt độ
    info_x = MARGIN_X + 178 + temp_w + 34
    draw.text((info_x, y + 18), desc, font=fonts["h1"], fill=BLACK)
    draw.text(
        (info_x, y + 66),
        f"Cảm giác như {feels}°C",
        font=fonts["body"],
        fill=DARK_GRAY,
    )
    draw.text(
        (info_x, y + 102),
        f"Độ ẩm {humidity}%  •  Gió {wind} km/h",
        font=fonts["body"],
        fill=DARK_GRAY,
    )

    y += 168

    # Khung dự báo 4 mốc giờ tiếp theo
    hourly = weather.get("hourly", {})
    h_times = hourly.get("time", [])
    h_temps = hourly.get("temperature_2m", [])
    h_probs = hourly.get("precipitation_probability", [])
    h_codes = hourly.get("weather_code", [])

    now_prefix = now.strftime("%Y-%m-%dT%H")
    start_idx = 0
    for idx, t_str in enumerate(h_times):
        if t_str[:13] >= now_prefix:
            start_idx = idx
            break

    hourly_slots = [start_idx + step for step in (2, 5, 8, 11) if start_idx + step < len(h_times)]
    card_h = 148
    if hourly_slots:
        draw.rounded_rectangle(
            (MARGIN_X, y, WIDTH - MARGIN_X, y + card_h),
            radius=14,
            fill=BG_CARD,
            outline=LIGHT_GRAY,
            width=2,
        )
        col_w = content_w // len(hourly_slots)
        for col_i, h_idx in enumerate(hourly_slots):
            cx = MARGIN_X + col_i * col_w + col_w // 2
            hour_label = h_times[h_idx][11:16]
            h_temp = f"{round(h_temps[h_idx])}°"
            h_prob = f"{round(h_probs[h_idx])}%" if h_idx < len(h_probs) else ""
            h_code = int(h_codes[h_idx]) if h_idx < len(h_codes) else 2

            hw = text_width(draw, hour_label, fonts["meta_bold"])
            draw.text((cx - hw // 2, y + 12), hour_label, font=fonts["meta_bold"], fill=DARK_GRAY)
            draw_weather_icon(draw, cx, y + 66, size=50, wmo_code=h_code)
            bottom_txt = f"{h_temp}  {h_prob}".strip()
            bw = text_width(draw, bottom_txt, fonts["body_bold"])
            draw.text((cx - bw // 2, y + 104), bottom_txt, font=fonts["body_bold"], fill=BLACK)

            if col_i > 0:
                sep_x = MARGIN_X + col_i * col_w
                draw.line((sep_x, y + 18, sep_x, y + card_h - 18), fill=LIGHT_GRAY, width=2)
        y += card_h + 18

    # Dải dự báo 4 ngày tiếp theo
    daily = weather.get("daily", {})
    d_times = daily.get("time", [])
    d_max = daily.get("temperature_2m_max", [])
    d_min = daily.get("temperature_2m_min", [])
    d_codes = daily.get("weather_code", [])
    d_probs = daily.get("precipitation_probability_max", [])

    day_count = min(4, len(d_times))
    if day_count > 0:
        day_col_w = content_w // day_count
        for i in range(day_count):
            dx = MARGIN_X + i * day_col_w
            dt_obj = datetime.strptime(d_times[i], "%Y-%m-%d")
            day_label = "Hôm nay" if i == 0 else WEEKDAYS_VI[dt_obj.weekday()]
            d_code = int(d_codes[i]) if i < len(d_codes) else 2
            hi = round(d_max[i])
            lo = round(d_min[i])
            prob = round(d_probs[i]) if i < len(d_probs) else 0

            draw.text((dx + 6, y + 6), day_label, font=fonts["meta_bold"], fill=BLACK)
            draw_weather_icon(draw, dx + 32, y + 58, size=44, wmo_code=d_code)
            draw.text((dx + 68, y + 36), f"{lo}°–{hi}°", font=fonts["body_bold"], fill=BLACK)
            draw.text((dx + 68, y + 68), f"Mưa {prob}%", font=fonts["small"], fill=DARK_GRAY)

        y += 108

    # ------------------------------------------------------------------------
    # 3. NEWSFEED / BẢNG TIN RSS
    # ------------------------------------------------------------------------
    draw.line((MARGIN_X, y, WIDTH - MARGIN_X, y), fill=BLACK, width=3)
    y += 18
    draw.text((MARGIN_X, y), "TIN TỨC MỚI NHẤT", font=fonts["h1"], fill=BLACK)
    count_hint = f"{len(news_items)} tin nổi bật"
    cw = text_width(draw, count_hint, fonts["meta"])
    draw.text((WIDTH - MARGIN_X - cw, y + 8), count_hint, font=fonts["meta"], fill=MID_GRAY)
    y += 52
    draw.line((MARGIN_X, y, WIDTH - MARGIN_X, y), fill=LIGHT_GRAY, width=2)
    y += 14

    footer_reserve = 68
    max_news_y = HEIGHT - MARGIN_Y - footer_reserve

    if not news_items:
        draw.text(
            (MARGIN_X, y + 20),
            "Không tải được tin tức RSS. Kiểm tra lại kết nối mạng hoặc URL RSS.",
            font=fonts["body"],
            fill=DARK_GRAY,
        )
    else:
        for idx, item in enumerate(news_items):
            if y > max_news_y - 90:
                break

            badge_text = item["source"].upper()
            time_part = f" • {item['time_str']}" if item.get("time_str") else ""
            meta_line = f"{badge_text}{time_part}"
            draw.text((MARGIN_X, y), meta_line, font=fonts["meta_bold"], fill=MID_GRAY)
            y += 28

            title_lines = wrap_text_by_width(
                draw, item["title"], fonts["body_bold"], content_w, max_lines=2
            )
            for line in title_lines:
                draw.text((MARGIN_X, y), line, font=fonts["body_bold"], fill=BLACK)
                y += 33

            if item.get("summary") and y + 32 < max_news_y:
                sum_lines = wrap_text_by_width(
                    draw, item["summary"], fonts["small"], content_w, max_lines=1
                )
                for sline in sum_lines:
                    draw.text((MARGIN_X, y + 2), sline, font=fonts["small"], fill=DARK_GRAY)
                    y += 26

            y += 10
            if idx < len(news_items) - 1 and y < max_news_y - 16:
                draw.line((MARGIN_X, y, WIDTH - MARGIN_X, y), fill=LIGHT_GRAY, width=1)
                y += 12

    # ------------------------------------------------------------------------
    # 4. FOOTER
    # ------------------------------------------------------------------------
    footer_y = HEIGHT - MARGIN_Y - 26
    draw.line((MARGIN_X, footer_y - 14, WIDTH - MARGIN_X, footer_y - 14), fill=BLACK, width=2)
    left_footer = f"Cập nhật lúc {now.strftime('%H:%M • %d/%m/%Y')}"
    right_footer = "Kindle PW3 (1072×1448) • Open-Meteo & RSS"
    draw.text((MARGIN_X, footer_y), left_footer, font=fonts["small"], fill=DARK_GRAY)
    rw = text_width(draw, right_footer, fonts["small"])
    draw.text((WIDTH - MARGIN_X - rw, footer_y), right_footer, font=fonts["small"], fill=MID_GRAY)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG", optimize=True)
    print(f"[OK] Đã xuất ảnh dashboard: {output_path} ({WIDTH}x{HEIGHT})")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Render 1072x1448 weather & RSS newsfeed PNG for Kindle Paperwhite 3."
    )
    parser.add_argument(
        "-o",
        "--output",
        default="output/dashboard.png",
        help="Đường dẫn file PNG đầu ra (mặc định: output/dashboard.png)",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Dùng dữ liệu mẫu offline để test nhanh giao diện không cần mạng",
    )
    args = parser.parse_args()

    if args.mock:
        weather, news = get_mock_data()
    else:
        weather = fetch_weather()
        news = fetch_rss_items()

    render_dashboard(weather, news, Path(args.output))


if __name__ == "__main__":
    main()

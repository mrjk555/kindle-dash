"""
Kindle Paperwhite 3 (1072 x 1448) Weather & Newsfeed Dashboard Renderer.

Newspaper-inspired dual-panel layout matching high-contrast e-ink aesthetics:
- Top box: Current weather + AQI (left) and 5-day forecast grid (right) via Open-Meteo.
- Bottom box: Featured headline + 4 news items via RSS with relative timestamps.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

# ============================================================================
# CẤU HÌNH NGƯỜI DÙNG (Chỉnh sửa trực tiếp tại đây hoặc qua biến môi trường)
# ============================================================================
WIDTH = 1072
HEIGHT = 1448
OUTER_X = 28
OUTER_Y = 26

# Địa điểm dự báo thời tiết (Mặc định: Hà Nội; TP.HCM: 10.8231, 106.6297)
CITY_NAME = os.getenv("DASH_CITY", "Hà Nội")
LATITUDE = float(os.getenv("DASH_LAT", "21.0285"))
LONGITUDE = float(os.getenv("DASH_LON", "105.8542"))
TIMEZONE_NAME = os.getenv("DASH_TZ", "Asia/Ho_Chi_Minh")

# Danh sách nguồn RSS (tên hiển thị, chuyên mục mặc định, URL RSS)
RSS_FEEDS: list[tuple[str, str, str]] = [
    ("VnExpress", "TIN MỚI NHẤT", "https://vnexpress.net/rss/tin-moi-nhat.rss"),
    ("Tuổi Trẻ Online", "THỜI SỰ", "https://tuoitre.vn/rss/tin-moi-nhat.rss"),
    ("VnExpress", "CÔNG NGHỆ & KHOA HỌC", "https://vnexpress.net/rss/khoa-hoc.rss"),
    ("VnExpress", "KINH DOANH", "https://vnexpress.net/rss/kinh-doanh.rss"),
]
MAX_NEWS_ITEMS = 5
REQUEST_TIMEOUT = 15

# Bảng màu thang xám cho E-ink (0 = đen, 255 = trắng)
WHITE = 255
BLACK = 0
DARK_GRAY = 65
MID_GRAY = 125
LIGHT_GRAY = 195
VERY_LIGHT_GRAY = 232

WMO_DESCRIPTIONS_VI: dict[int, str] = {
    0: "Trời quang, nắng",
    1: "Nắng nhẹ, ít mây",
    2: "Mây rải rác",
    3: "Trời nhiều mây",
    45: "Có sương mù",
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
    95: "Có mưa dông",
    96: "Dông, mưa đá",
    99: "Dông mạnh",
}

WEEKDAYS_FULL_VI = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
WEEKDAYS_SHORT_VI = ["THỨ 2", "THỨ 3", "THỨ 4", "THỨ 5", "THỨ 6", "THỨ 7", "CHỦ NHẬT"]
CAN_VI = ["Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý"]
CHI_VI = ["Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ", "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi"]


def _jd_from_date(dd: int, mm: int, yy: int) -> int:
    """Calculate Julian Day Number from Gregorian date."""
    a = (14 - mm) // 12
    y = yy + 4800 - a
    m = mm + 12 * a - 3
    jd = dd + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045
    if jd < 2299161:
        jd = dd + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083
    return jd


def _new_moon_day(k: int, tz_hours: float = 7.0) -> int:
    """Compute Julian day number of the k-th new moon (Ho Ngoc Duc algorithm)."""
    t = k / 1236.85
    t2 = t * t
    t3 = t2 * t
    dr = math.pi / 180.0
    jde = 2415020.75933 + 29.53058868 * k + 0.0001178 * t2 - 0.000000155 * t3
    jde += 0.00033 * math.sin((166.56 + 132.87 * t - 0.009173 * t2) * dr)
    m = 359.2242 + 29.10535608 * k - 0.0000333 * t2 - 0.00000347 * t3
    m_prime = 306.0253 + 385.81691806 * k + 0.0107306 * t2 + 0.00001236 * t3
    f = 21.2964 + 390.67050646 * k - 0.0016528 * t2 - 0.00000239 * t3
    c1 = (0.1734 - 0.000393 * t) * math.sin(m * dr) + 0.0021 * math.sin(2 * m * dr)
    c1 -= 0.4068 * math.sin(m_prime * dr) + 0.0161 * math.sin(2 * m_prime * dr)
    c1 -= 0.0004 * math.sin(3 * m_prime * dr)
    c1 += 0.0104 * math.sin(2 * f * dr) - 0.0051 * math.sin((m + m_prime) * dr)
    c1 -= 0.0074 * math.sin((m - m_prime) * dr) + 0.0004 * math.sin((2 * f + m) * dr)
    c1 -= 0.0004 * math.sin((2 * f - m) * dr) - 0.0006 * math.sin((2 * f + m_prime) * dr)
    c1 += 0.0010 * math.sin((2 * f - m_prime) * dr) + 0.0005 * math.sin((m + 2 * m_prime) * dr)
    dt = (0.001 + 0.00084 * t) if t < -11 else (-0.00013 + 0.000071 * t)
    return math.floor(jde + c1 - dt + 0.5 + tz_hours / 24.0)


def _sun_longitude(jdn: int, tz_hours: float = 7.0) -> int:
    """Compute Sun longitude sector (0..11) at given Julian day number."""
    t = (jdn - 2451545.0 - tz_hours / 24.0) / 36525.0
    t2 = t * t
    dr = math.pi / 180.0
    l0 = 280.46646 + 36000.76983 * t + 0.0003032 * t2
    m = 357.52911 + 35999.05029 * t - 0.0001537 * t2
    c = (1.914602 - 0.004817 * t - 0.000014 * t2) * math.sin(m * dr)
    c += (0.019993 - 0.000101 * t) * math.sin(2 * m * dr) + 0.000289 * math.sin(3 * m * dr)
    lon = (l0 + c) % 360.0
    return math.floor(lon / 30.0)


def _lunar_month_11(yy: int, tz_hours: float = 7.0) -> int:
    """Find Julian day number of the 11th lunar month start."""
    off = _jd_from_date(31, 12, yy) - 2415021
    k = math.floor(off / 29.530588853)
    nm = _new_moon_day(k, tz_hours)
    if _sun_longitude(nm, tz_hours) >= 9:
        nm = _new_moon_day(k - 1, tz_hours)
    return nm


def _leap_month_offset(a11: int, tz_hours: float = 7.0) -> int:
    """Find leap month offset after lunar month 11."""
    k = math.floor((a11 - 2415021.076998695) / 29.530588853 + 0.5)
    last_long = -1
    for i in range(14):
        nm = _new_moon_day(k + i, tz_hours)
        sun_long = _sun_longitude(nm, tz_hours)
        if sun_long == last_long:
            return i
        last_long = sun_long
    return 0


def solar_to_lunar_vi(dt: datetime, tz_hours: float = 7.0) -> tuple[int, int, int, bool]:
    """Convert Gregorian datetime to Vietnamese lunar date (day, month, year, is_leap)."""
    day_num = _jd_from_date(dt.day, dt.month, dt.year)
    k = math.floor((day_num - 2415021.076998695) / 29.530588853)
    month_start = _new_moon_day(k + 1, tz_hours)
    if month_start > day_num:
        month_start = _new_moon_day(k, tz_hours)

    a11 = _lunar_month_11(dt.year, tz_hours)
    b11 = a11
    if a11 >= month_start:
        lunar_year = dt.year
        a11 = _lunar_month_11(dt.year - 1, tz_hours)
    else:
        lunar_year = dt.year + 1
        b11 = _lunar_month_11(dt.year + 1, tz_hours)

    lunar_day = int(day_num - month_start + 1)
    diff = math.floor((month_start - a11) / 29)
    is_leap = False
    lunar_month = diff + 11

    if b11 - a11 > 365:
        leap_diff = _leap_month_offset(a11, tz_hours)
        if diff >= leap_diff:
            lunar_month = diff + 10
            if diff == leap_diff:
                is_leap = True

    if lunar_month > 12:
        lunar_month -= 12
    if lunar_month >= 11 and diff < 4:
        lunar_year -= 1

    return lunar_day, int(lunar_month), int(lunar_year), is_leap


HOANG_DAO_BY_CHI: dict[int, str] = {
    0: "Dần (3-5h), Mão (5-7h), Thìn (7-9h), Tỵ (9-11h), Thân (15-17h), Dậu (17-19h)",
    1: "Tý (23-1h), Dần (3-5h), Mão (5-7h), Ngọ (11-13h), Thân (15-17h), Tuất (19-21h)",
    2: "Tý (23-1h), Sửu (1-3h), Thìn (7-9h), Tỵ (9-11h), Mùi (13-15h), Tuất (19-21h)",
    3: "Tý (23-1h), Dần (3-5h), Mão (5-7h), Ngọ (11-13h), Mùi (13-15h), Dậu (17-19h)",
    4: "Dần (3-5h), Thìn (7-9h), Tỵ (9-11h), Thân (15-17h), Dậu (17-19h), Hợi (21-23h)",
    5: "Sửu (1-3h), Thìn (7-9h), Ngọ (11-13h), Mùi (13-15h), Tuất (19-21h), Hợi (21-23h)",
}


def day_can_chi(dt: datetime) -> str:
    """Return Vietnamese Can-Chi name of a solar day (e.g. 'Ngày Ất Mão')."""
    jdn = _jd_from_date(dt.day, dt.month, dt.year)
    return f"Ngày {CAN_VI[(jdn + 9) % 10]} {CHI_VI[(jdn + 1) % 12]}"


def hoang_dao_hours(dt: datetime) -> str:
    """Return auspicious hours (Giờ Hoàng Đạo) for the given day."""
    jdn = _jd_from_date(dt.day, dt.month, dt.year)
    chi_idx = (jdn + 1) % 12
    return HOANG_DAO_BY_CHI[chi_idx % 6]


def get_local_now() -> datetime:
    """Return current local datetime, falling back to UTC+7 on Windows."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(TIMEZONE_NAME))
    except Exception:
        return datetime.now(timezone(timedelta(hours=7)))


def find_fonts() -> tuple[str, str, str]:
    """Locate Sans Regular, Sans Bold, and Serif Bold TrueType fonts."""
    base_dir = Path(__file__).resolve().parent
    sans_candidates = [
        (base_dir / "fonts" / "NotoSans-Regular.ttf", base_dir / "fonts" / "NotoSans-Bold.ttf"),
        (base_dir / "fonts" / "Inter-Regular.ttf", base_dir / "fonts" / "Inter-Bold.ttf"),
        (base_dir / "fonts" / "Roboto-Regular.ttf", base_dir / "fonts" / "Roboto-Bold.ttf"),
        (Path(r"C:\Windows\Fonts\segoeui.ttf"), Path(r"C:\Windows\Fonts\segoeuib.ttf")),
        (Path(r"C:\Windows\Fonts\arial.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf")),
        (
            Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        ),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
    ]

    sans_reg = sans_bold = ""
    for reg, bold in sans_candidates:
        if reg.exists() and bold.exists():
            sans_reg, sans_bold = str(reg), str(bold)
            break

    if not sans_reg:
        raise FileNotFoundError(
            "Không tìm thấy font Sans-serif hỗ trợ tiếng Việt. "
            "Hãy đặt font vào ./fonts/ hoặc cài fonts-noto-core."
        )

    serif_candidates = [
        base_dir / "fonts" / "NotoSerif-Bold.ttf",
        Path(r"C:\Windows\Fonts\georgiab.ttf"),
        Path(r"C:\Windows\Fonts\timesbd.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
    ]
    serif_bold = sans_bold
    for s_path in serif_candidates:
        if s_path.exists():
            serif_bold = str(s_path)
            break

    return sans_reg, sans_bold, serif_bold


def load_fonts() -> dict[str, ImageFont.FreeTypeFont]:
    """Load font sizes tuned for the 1072x1448 newspaper layout."""
    sans_reg, sans_bold, serif_bold = find_fonts()
    return {
        "city": ImageFont.truetype(sans_bold, 30),
        "hero_num": ImageFont.truetype(sans_bold, 86),
        "hero_unit": ImageFont.truetype(sans_bold, 32),
        "section": ImageFont.truetype(sans_bold, 25),
        "sub_header": ImageFont.truetype(sans_bold, 21),
        "badge": ImageFont.truetype(sans_bold, 15),
        "badge_sm": ImageFont.truetype(sans_bold, 14),
        "cond": ImageFont.truetype(sans_bold, 20),
        "body": ImageFont.truetype(sans_reg, 19),
        "body_bold": ImageFont.truetype(sans_bold, 19),
        "header_date": ImageFont.truetype(sans_bold, 17),
        "meta": ImageFont.truetype(sans_reg, 16),
        "meta_bold": ImageFont.truetype(sans_bold, 16),
        "small": ImageFont.truetype(sans_reg, 15),
        "small_bold": ImageFont.truetype(sans_bold, 15),
        "headline_featured": ImageFont.truetype(serif_bold, 30),
        "headline": ImageFont.truetype(serif_bold, 25),
        "summary": ImageFont.truetype(sans_reg, 19),
        "footer": ImageFont.truetype(sans_bold, 15),
    }


def fetch_url_bytes(url: str) -> bytes:
    """Fetch remote URL with browser-like User-Agent."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (compatible; KindlePW3Dashboard/2.0; +https://open-meteo.com)"
            )
        },
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
        return resp.read()


def fetch_weather_and_aqi() -> tuple[dict[str, Any], int | None]:
    """Fetch weather forecast and US AQI from Open-Meteo (keyless)."""
    weather_url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={LATITUDE}&longitude={LONGITUDE}"
        f"&current=temperature_2m,relative_humidity_2m,apparent_temperature,"
        f"weather_code,wind_speed_10m"
        f"&daily=weather_code,temperature_2m_max,temperature_2m_min"
        f"&timezone={TIMEZONE_NAME}&forecast_days=6"
    )
    weather = json.loads(fetch_url_bytes(weather_url).decode("utf-8"))

    aqi_val: int | None = None
    try:
        aqi_url = (
            f"https://air-quality-api.open-meteo.com/v1/air-quality"
            f"?latitude={LATITUDE}&longitude={LONGITUDE}&current=us_aqi"
        )
        aqi_data = json.loads(fetch_url_bytes(aqi_url).decode("utf-8"))
        raw_aqi = aqi_data.get("current", {}).get("us_aqi")
        if raw_aqi is not None:
            aqi_val = round(float(raw_aqi))
    except Exception as exc:
        print(f"[WARN] Không lấy được AQI: {exc}")

    return weather, aqi_val


def aqi_label_vi(aqi: int | None) -> str:
    """Format US AQI value with Vietnamese quality category."""
    if aqi is None:
        return "--"
    if aqi <= 50:
        level = "Tốt"
    elif aqi <= 100:
        level = "TB"
    elif aqi <= 150:
        level = "Kém"
    elif aqi <= 200:
        level = "Xấu"
    else:
        level = "Rất xấu"
    return f"{aqi} ({level})"


def strip_html(raw: str) -> str:
    """Clean HTML tags, CDATA artifacts, and normalize whitespace."""
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_pubdate(raw_date: str) -> datetime:
    """Parse RFC822 or ISO8601 RSS timestamps."""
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


def format_relative_vi(pub_dt: datetime, now: datetime) -> str:
    """Format timestamp difference in uppercase Vietnamese relative style."""
    if pub_dt.year <= 1970:
        return "MỚI CẬP NHẬT"
    diff_sec = max(0, int((now - pub_dt.astimezone(now.tzinfo)).total_seconds()))
    mins = diff_sec // 60
    if mins < 2:
        return "VỪA XONG"
    if mins < 60:
        return f"{mins} PHÚT TRƯỚC"
    hours = mins // 60
    if hours < 24:
        return f"{hours} GIỜ TRƯỚC"
    days = hours // 24
    return f"{days} NGÀY TRƯỚC"


def fetch_rss_items(now: datetime) -> list[dict[str, Any]]:
    """Fetch, deduplicate, and balance news items across all configured RSS feeds."""
    per_feed: list[list[dict[str, Any]]] = []
    seen_titles: set[str] = set()

    for source_name, default_cat, feed_url in RSS_FEEDS:
        feed_items: list[dict[str, Any]] = []
        try:
            raw_xml = fetch_url_bytes(feed_url)
            root = ET.fromstring(raw_xml)
        except Exception as exc:
            print(f"[WARN] Không đọc được RSS '{source_name}': {exc}")
            continue

        for node in root.findall(".//item")[:6]:
            title = strip_html(node.findtext("title") or "")
            if not title or title.lower() in seen_titles:
                continue
            seen_titles.add(title.lower())
            pub_dt = parse_pubdate(node.findtext("pubDate") or "")
            cat = strip_html(node.findtext("category") or "").upper() or default_cat
            if len(cat) > 28:
                cat = cat[:25].rstrip() + "..."
            desc = strip_html(node.findtext("description") or "")
            feed_items.append(
                {
                    "source": source_name.upper(),
                    "category": cat,
                    "title": title,
                    "summary": desc,
                    "rel_time": format_relative_vi(pub_dt, now),
                    "dt": pub_dt,
                }
            )

        atom_ns = "{http://www.w3.org/2005/Atom}"
        for entry in root.findall(f".//{atom_ns}entry")[:6]:
            title = strip_html(entry.findtext(f"{atom_ns}title") or "")
            if not title or title.lower() in seen_titles:
                continue
            seen_titles.add(title.lower())
            raw_dt = (
                entry.findtext(f"{atom_ns}updated")
                or entry.findtext(f"{atom_ns}published")
                or ""
            )
            pub_dt = parse_pubdate(raw_dt)
            desc = strip_html(entry.findtext(f"{atom_ns}summary") or "")
            feed_items.append(
                {
                    "source": source_name.upper(),
                    "category": default_cat,
                    "title": title,
                    "summary": desc,
                    "rel_time": format_relative_vi(pub_dt, now),
                    "dt": pub_dt,
                }
            )

        if feed_items:
            feed_items.sort(key=lambda x: x["dt"], reverse=True)
            per_feed.append(feed_items)

    # Lấy xen kẽ từng nguồn (round-robin) để đa dạng chủ đề, sau đó xếp tin mới nhất lên TIÊU ĐIỂM
    selected: list[dict[str, Any]] = []
    round_idx = 0
    while len(selected) < MAX_NEWS_ITEMS:
        added = False
        for bucket in per_feed:
            if round_idx < len(bucket):
                selected.append(bucket[round_idx])
                added = True
                if len(selected) >= MAX_NEWS_ITEMS:
                    break
        if not added:
            break
        round_idx += 1

    selected.sort(key=lambda x: x["dt"], reverse=True)
    return selected


def get_mock_data() -> tuple[dict[str, Any], int, list[dict[str, Any]]]:
    """Sample offline data matching the reference newspaper layout."""
    now = get_local_now()
    daily_dates = [(now + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6)]
    weather = {
        "current": {
            "temperature_2m": 24,
            "apparent_temperature": 25,
            "relative_humidity_2m": 62,
            "wind_speed_10m": 12,
            "weather_code": 1,
        },
        "daily": {
            "time": daily_dates,
            "weather_code": [1, 0, 3, 61, 2, 0],
            "temperature_2m_max": [26, 26, 23, 20, 22, 25],
            "temperature_2m_min": [18, 19, 17, 15, 16, 18],
        },
    }
    news = [
        {
            "source": "VNEXPRESS",
            "category": "KINH TẾ & HẠ TẦNG",
            "title": "Khởi công giai đoạn hai tuyến đường sắt đô thị kết nối khu công nghệ cao với trung tâm Hà Nội",
            "summary": "Dự án có tổng chiều dài hơn 18 km với 12 nhà ga hiện đại, dự kiến rút ngắn thời gian di chuyển từ khu vực phía Tây vào nội đô xuống còn 22 phút, góp phần giảm tải áp lực giao thông.",
            "rel_time": "25 PHÚT TRƯỚC",
        },
        {
            "source": "TUỔI TRẺ ONLINE",
            "category": "CÔNG NGHỆ & KHOA HỌC",
            "title": "Thế hệ màn hình mực điện tử màu tốc độ cao mới mở ra kỷ nguyên thiết bị đọc sách không mỏi mắt",
            "summary": "Công nghệ vi nang cải tiến giúp tăng tốc độ làm tươi khung hình lên gấp 3 lần trong khi vẫn giữ mức tiêu thụ điện năng cực thấp dưới ánh nắng trực tiếp.",
            "rel_time": "1 GIỜ TRƯỚC",
        },
        {
            "source": "THỜI BÁO KINH TẾ",
            "category": "TÀI CHÍNH - THỊ TRƯỜNG",
            "title": "Xuất khẩu nông sản chế biến sâu đạt mức tăng trưởng kỷ lục trong tháng cuối năm",
            "summary": "Nhờ đáp ứng các tiêu chuẩn khắt khe về truy xuất nguồn gốc và giảm phát thải carbon, nhóm hàng cà phê, hạt điều và trái cây chế biến tiếp tục mở rộng thị phần.",
            "rel_time": "2 GIỜ TRƯỚC",
        },
        {
            "source": "BÁO HÀ NỘI MỚI",
            "category": "ĐỜI SỐNG & ĐÔ THỊ",
            "title": "Mở rộng không gian đi bộ và tuyến xe đạp công cộng quanh khu vực Hồ Tây vào dịp cuối tuần",
            "summary": "Thành phố bố trí thêm 15 trạm xe đạp trợ lực điện cùng hệ thống biển chỉ dẫn song ngữ, tạo điểm đến văn hóa – thể thao xanh phục vụ người dân và du khách.",
            "rel_time": "3 GIỜ TRƯỚC",
        },
        {
            "source": "VIETNAMPLUS",
            "category": "THẾ GIỚI",
            "title": "Các quốc gia Bắc Âu đẩy mạnh lưu trữ năng lượng tái tạo bằng hệ thống pin nhiệt quy mô lớn",
            "summary": "Giải pháp sử dụng cát và đá nghiền để tích trữ nhiệt năng dư thừa từ điện gió giúp cung cấp sưởi ấm ổn định cho hàng chục nghìn hộ gia đình suốt mùa đông.",
            "rel_time": "4 GIỜ TRƯỚC",
        },
    ]
    return weather, 48, news


def text_size(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont
) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def wrap_text_by_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    """Wrap proportional text accurately by pixel width."""
    words = text.split()
    if not words:
        return []

    lines: list[str] = []
    current = words[0]
    truncated = False

    for idx, word in enumerate(words[1:], start=1):
        candidate = f"{current} {word}"
        if text_size(draw, candidate, font)[0] <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
            if len(lines) == max_lines:
                truncated = idx < len(words)
                break
    else:
        if len(lines) < max_lines:
            lines.append(current)

    if truncated and lines:
        last = lines[-1]
        while last and text_size(draw, last + "...", font)[0] > max_width:
            last = last[:-1].rstrip()
        lines[-1] = last + "..."

    return lines


def draw_weather_icon(
    draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int, wmo_code: int
) -> None:
    """Draw crisp monochrome vector weather icons for e-ink screens."""
    line_w = max(2, size // 24)
    sun_r = max(6, int(size * 0.2))

    def draw_sun(sx: int, sy: int, sr: int) -> None:
        draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), outline=BLACK, width=line_w)
        ray_in = int(sr * 1.38)
        ray_out = int(sr * 1.85)
        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            x1 = sx + int(ray_in * math.cos(rad))
            y1 = sy + int(ray_in * math.sin(rad))
            x2 = sx + int(ray_out * math.cos(rad))
            y2 = sy + int(ray_out * math.sin(rad))
            draw.line((x1, y1, x2, y2), fill=BLACK, width=line_w)

    def draw_cloud(ox: int, oy: int, scale: float = 1.0) -> None:
        w = int(size * 0.72 * scale)
        h = int(size * 0.34 * scale)
        left = ox - w // 2
        top = oy - h // 4
        c1_r = int(h * 0.62)
        c2_r = int(h * 0.48)
        body_top = top + h // 3
        body_bot = top + h + h // 3
        radius = max(4, h // 2)

        # 1. Thân đáy đám mây
        draw.rounded_rectangle(
            (left, body_top, left + w, body_bot),
            radius=radius,
            fill=WHITE,
            outline=BLACK,
            width=line_w,
        )
        # 2. Hai bầu mây phía trên
        draw.ellipse(
            (ox - c1_r - int(w * 0.08), top - c1_r // 2, ox + c1_r - int(w * 0.08), top + int(c1_r * 1.5)),
            fill=WHITE,
            outline=BLACK,
            width=line_w,
        )
        draw.ellipse(
            (ox + int(w * 0.04), top, ox + int(w * 0.04) + c2_r * 2, top + c2_r * 2),
            fill=WHITE,
            outline=BLACK,
            width=line_w,
        )
        # 3. Tô trắng phần bên trong thân để nối liền nét thành 1 đám mây sạch
        draw.rounded_rectangle(
            (left + line_w, body_top + line_w, left + w - line_w, body_bot - line_w),
            radius=max(2, radius - line_w),
            fill=WHITE,
        )
        draw.ellipse(
            (ox - c1_r - int(w * 0.08) + line_w, top - c1_r // 2 + line_w,
             ox + c1_r - int(w * 0.08) - line_w, top + int(c1_r * 1.5) - line_w),
            fill=WHITE,
        )

    if wmo_code == 0:
        draw_sun(cx, cy, sun_r)
    elif wmo_code in (1, 2):
        draw_sun(cx - int(size * 0.17), cy - int(size * 0.16), int(sun_r * 0.85))
        draw_cloud(cx + int(size * 0.05), cy + int(size * 0.1), scale=0.9)
    elif wmo_code in (3, 45, 48):
        draw_cloud(cx, cy + int(size * 0.04), scale=0.95)
        if wmo_code in (45, 48):
            for offset in (int(size * 0.28), int(size * 0.38)):
                draw.line(
                    (cx - int(size * 0.28), cy + offset, cx + int(size * 0.28), cy + offset),
                    fill=DARK_GRAY,
                    width=line_w,
                )
    elif wmo_code in (95, 96, 99):
        draw_cloud(cx, cy - int(size * 0.08), scale=0.9)
        bolt = [
            (cx + int(size * 0.02), cy + int(size * 0.14)),
            (cx - int(size * 0.08), cy + int(size * 0.29)),
            (cx + int(size * 0.02), cy + int(size * 0.29)),
            (cx - int(size * 0.06), cy + int(size * 0.43)),
        ]
        draw.line(bolt, fill=BLACK, width=line_w + 1)
    else:
        draw_cloud(cx, cy - int(size * 0.08), scale=0.92)
        for dx in (-int(size * 0.18), 0, int(size * 0.18)):
            x1 = cx + dx
            y1 = cy + int(size * 0.19)
            draw.line((x1, y1, x1 - int(size * 0.06), y1 + int(size * 0.16)), fill=BLACK, width=line_w)


def draw_badge(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    filled: bool = True,
    pad_x: int = 12,
    pad_y: int = 6,
) -> int:
    """Draw a crisp rectangular badge and return its right x coordinate."""
    tw, th = text_size(draw, text, font)
    box_w = tw + pad_x * 2
    box_h = th + pad_y * 2 + 2
    if filled:
        draw.rectangle((x, y, x + box_w, y + box_h), fill=BLACK)
        draw.text((x + pad_x, y + pad_y - 1), text, font=font, fill=WHITE)
    else:
        draw.rectangle((x, y, x + box_w, y + box_h), fill=WHITE, outline=BLACK, width=2)
        draw.text((x + pad_x, y + pad_y - 1), text, font=font, fill=BLACK)
    return x + box_w


def render_dashboard(
    weather: dict[str, Any],
    aqi_val: int | None,
    news_items: list[dict[str, Any]],
    output_path: Path,
) -> None:
    """Render the full 1072x1448 newspaper-style dashboard PNG."""
    img = Image.new("L", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)
    fonts = load_fonts()
    now = get_local_now()

    left_edge = OUTER_X
    right_edge = WIDTH - OUTER_X

    # ========================================================================
    # PHẦN 1: KHUNG THỜI TIẾT TRÊN CÙNG (2 CỘT)
    # ========================================================================
    w_top = OUTER_Y
    w_bottom = 384
    split_x = 496
    draw.rectangle((left_edge, w_top, right_edge, w_bottom), outline=BLACK, width=2)
    draw.line((split_x, w_top, split_x, w_bottom), fill=BLACK, width=2)

    # --- CỘT TRÁI: THỜI TIẾT HIỆN TẠI ---
    lx = left_edge + 22
    rx = split_x - 22

    # Header: Dòng 1 = Thứ, ngày/tháng dương lịch | Tên ngày âm lịch & ngày/tháng ÂL
    #         Dòng 2 = Giờ Hoàng đạo trong ngày
    l_day, l_month, _l_year, l_leap = solar_to_lunar_vi(now)
    leap_tag = "N" if l_leap else ""
    solar_part = f"{WEEKDAYS_FULL_VI[now.weekday()]}, {now.strftime('%d/%m')}"
    lunar_part = f"{day_can_chi(now)} • {l_day:02d}/{l_month:02d}{leap_tag}"

    draw.text((lx, w_top + 18), solar_part, font=fonts["header_date"], fill=BLACK)
    sw, _ = text_size(draw, solar_part, fonts["header_date"])
    sep_x = lx + sw + 10
    draw.text((sep_x, w_top + 17), "|", font=fonts["header_date"], fill=MID_GRAY)
    draw.text((sep_x + 14, w_top + 18), lunar_part, font=fonts["header_date"], fill=BLACK)

    hd_prefix = "Giờ Hoàng đạo: "
    hd_text = hoang_dao_hours(now)
    hd_prefix_w, _ = text_size(draw, hd_prefix, fonts["small_bold"])
    header_w = rx - lx
    first_line_words: list[str] = []
    rest_words: list[str] = []
    hd_words = hd_text.split(", ")
    for idx_w, chunk in enumerate(hd_words):
        part = f"{chunk}," if idx_w < len(hd_words) - 1 else chunk
        cand = " ".join(first_line_words + [part])
        if not rest_words and (hd_prefix_w + text_size(draw, cand, fonts["small"])[0]) <= header_w:
            first_line_words.append(part)
        else:
            rest_words.append(part)

    draw.text((lx, w_top + 50), hd_prefix, font=fonts["small_bold"], fill=BLACK)
    draw.text(
        (lx + hd_prefix_w, w_top + 50),
        " ".join(first_line_words),
        font=fonts["small"],
        fill=DARK_GRAY,
    )
    if rest_words:
        draw.text(
            (lx, w_top + 72),
            " ".join(rest_words),
            font=fonts["small"],
            fill=DARK_GRAY,
        )

    draw.line((lx, w_top + 100, rx, w_top + 100), fill=MID_GRAY, width=2)

    # Giữa: Icon lớn + Nhiệt độ + Mô tả & Cao/Thấp
    current = weather.get("current", {})
    temp = round(current.get("temperature_2m", 0))
    humidity = round(current.get("relative_humidity_2m", 0))
    wind = round(current.get("wind_speed_10m", 0))
    wmo = int(current.get("weather_code", 1))
    desc = WMO_DESCRIPTIONS_VI.get(wmo, "Nhiều mây")

    daily = weather.get("daily", {})
    d_times = daily.get("time", [])
    d_max = daily.get("temperature_2m_max", [])
    d_min = daily.get("temperature_2m_min", [])
    d_codes = daily.get("weather_code", [])

    today_hi = round(d_max[0]) if d_max else temp
    today_lo = round(d_min[0]) if d_min else temp

    mid_y = w_top + 202
    draw_weather_icon(draw, lx + 58, mid_y, size=110, wmo_code=wmo)

    temp_num = f"{temp}"
    num_w, _ = text_size(draw, temp_num, fonts["hero_num"])
    temp_x = lx + 132
    draw.text((temp_x, w_top + 144), temp_num, font=fonts["hero_num"], fill=BLACK)
    draw.text((temp_x + num_w + 2, w_top + 154), "°C", font=fonts["hero_unit"], fill=BLACK)

    # Cột mô tả ngắn bên phải nhiệt độ
    cond_x = temp_x + num_w + 56
    cond_w = rx - cond_x
    cond_lines = wrap_text_by_width(draw, desc, fonts["cond"], cond_w, max_lines=2)
    cy_cond = w_top + 150 if len(cond_lines) > 1 else w_top + 162
    for cl in cond_lines:
        draw.text((cond_x, cy_cond), cl, font=fonts["cond"], fill=BLACK)
        cy_cond += 26

    line_y = max(cy_cond + 8, w_top + 210)
    draw.line((cond_x, line_y, rx, line_y), fill=LIGHT_GRAY, width=2)
    draw.text(
        (cond_x, line_y + 10),
        f"C: {today_hi}° / T: {today_lo}°",
        font=fonts["meta_bold"],
        fill=DARK_GRAY,
    )

    # Thanh thông số đáy cột trái: Độ ẩm | Gió | AQI
    bot_line_y = w_bottom - 52
    draw.line((lx, bot_line_y, rx, bot_line_y), fill=MID_GRAY, width=2)
    metrics_y = bot_line_y + 16
    col_span = (rx - lx) // 3
    metrics = [
        ("Độ ẩm: ", f"{humidity}%"),
        ("Gió: ", f"{wind} km/h"),
        ("AQI: ", aqi_label_vi(aqi_val)),
    ]
    for i, (label, val) in enumerate(metrics):
        mx = lx + i * col_span + (0 if i == 0 else 10)
        lw, _ = text_size(draw, label, fonts["meta"])
        draw.text((mx, metrics_y), label, font=fonts["meta"], fill=DARK_GRAY)
        draw.text((mx + lw, metrics_y), val, font=fonts["meta_bold"], fill=BLACK)
        if i > 0:
            sep_x = lx + i * col_span - 2
            draw.line((sep_x, metrics_y - 2, sep_x, metrics_y + 22), fill=LIGHT_GRAY, width=2)

    # --- CỘT PHẢI: DỰ BÁO 5 NGÀY TỚI ---
    rlx = split_x + 22
    rrx = right_edge - 22

    draw.text((rlx, w_top + 20), "DỰ BÁO 5 NGÀY TỚI", font=fonts["sub_header"], fill=BLACK)
    draw.line((rlx, w_top + 58, rrx, w_top + 58), fill=MID_GRAY, width=2)

    # Bảng 5 cột dự báo: Icon -> Khoảng nhiệt độ -> Thứ/ngày -> Ngày âm lịch
    grid_top = w_top + 74
    grid_bottom = w_bottom - 20
    draw.rectangle((rlx, grid_top, rrx, grid_bottom), outline=BLACK, width=2)

    start_day_idx = 1 if len(d_times) >= 6 else 0
    forecast_indices = list(range(start_day_idx, min(start_day_idx + 5, len(d_times))))
    num_days = max(1, len(forecast_indices))
    grid_col_w = (rrx - rlx) / num_days

    for idx_col, d_i in enumerate(forecast_indices):
        c_left = int(rlx + idx_col * grid_col_w)
        c_right = int(rlx + (idx_col + 1) * grid_col_w)
        cx = (c_left + c_right) // 2
        if idx_col > 0:
            draw.line((c_left, grid_top, c_left, grid_bottom), fill=MID_GRAY, width=1)

        dt_obj = datetime.strptime(d_times[d_i], "%Y-%m-%d")
        wday_lbl = WEEKDAYS_SHORT_VI[dt_obj.weekday()]
        date_lbl = dt_obj.strftime("%d/%m")
        ld_i, lm_i, _ly_i, lleap_i = solar_to_lunar_vi(dt_obj)
        lunar_lbl = f"{ld_i:02d}/{lm_i:02d}{'N' if lleap_i else ''}"
        d_code = int(d_codes[d_i]) if d_i < len(d_codes) else 2
        hi = round(d_max[d_i]) if d_i < len(d_max) else temp
        lo = round(d_min[d_i]) if d_i < len(d_min) else temp

        # 1. Icon thời tiết
        draw_weather_icon(draw, cx, grid_top + 50, size=56, wmo_code=d_code)

        # 2. Khoảng nhiệt độ
        hi_str = f"{hi}°"
        lo_str = f" / {lo}°"
        hi_w, _ = text_size(draw, hi_str, fonts["body_bold"])
        lo_w, _ = text_size(draw, lo_str, fonts["meta"])
        tx = cx - (hi_w + lo_w) // 2
        draw.text((tx, grid_top + 98), hi_str, font=fonts["body_bold"], fill=BLACK)
        draw.text((tx + hi_w, grid_top + 100), lo_str, font=fonts["meta"], fill=DARK_GRAY)

        # Đường kẻ ngắn ngăn cách
        draw.line((cx - 30, grid_top + 138, cx + 30, grid_top + 138), fill=LIGHT_GRAY, width=2)

        # 3. Thứ / ngày dương lịch
        ww, _ = text_size(draw, wday_lbl, fonts["meta_bold"])
        draw.text((cx - ww // 2, grid_top + 154), wday_lbl, font=fonts["meta_bold"], fill=BLACK)
        dw, _ = text_size(draw, date_lbl, fonts["meta"])
        draw.text((cx - dw // 2, grid_top + 178), date_lbl, font=fonts["meta"], fill=DARK_GRAY)

        # 4. Ngày âm lịch
        lw_day, _ = text_size(draw, lunar_lbl, fonts["small_bold"])
        draw.text((cx - lw_day // 2, grid_top + 212), lunar_lbl, font=fonts["small_bold"], fill=DARK_GRAY)

    # ========================================================================
    # PHẦN 2: KHUNG BẢNG TIN RSS DƯỚI CÙNG
    # ========================================================================
    n_top = w_bottom + 24
    n_bottom = HEIGHT - OUTER_Y
    draw.rectangle((left_edge, n_top, right_edge, n_bottom), outline=BLACK, width=2)

    nx = left_edge + 26
    nrx = right_edge - 26
    news_w = nrx - nx

    # Header khung tin tức
    head_y = n_top + 24
    badge_end_x = draw_badge(draw, nx, head_y + 2, "BẢN TIN", fonts["badge"], filled=True)
    draw.text((badge_end_x + 14, head_y - 1), "TIN TỨC TRONG NGÀY", font=fonts["section"], fill=BLACK)

    upd_str = f"CẬP NHẬT LÚC {now.strftime('%H:%M • %d/%m/%Y')}"
    uw, _ = text_size(draw, upd_str, fonts["meta"])
    draw.text((nrx - uw, head_y + 6), upd_str, font=fonts["meta"], fill=DARK_GRAY)

    header_sep_y = n_top + 74
    draw.line((nx, header_sep_y, nrx, header_sep_y), fill=BLACK, width=3)

    # Danh sách bài viết (1 bài tiêu điểm + tối đa 4 bài tiếp theo)
    footer_sep_y = n_bottom - 54
    curr_y = header_sep_y + 20
    max_news_y = footer_sep_y - 14

    if not news_items:
        draw.text(
            (nx, curr_y + 20),
            "Không tải được tin tức RSS. Kiểm tra lại kết nối mạng hoặc danh sách RSS.",
            font=fonts["body"],
            fill=DARK_GRAY,
        )
    else:
        for idx, item in enumerate(news_items):
            if curr_y > max_news_y - 110:
                break

            if idx > 0:
                draw.line((nx, curr_y, nrx, curr_y), fill=LIGHT_GRAY, width=2)
                curr_y += 16

            # Dòng meta: Badge TIÊU ĐIỂM (item đầu) + Chuyên mục | Nguồn • Thời gian
            meta_x = nx
            if idx == 0:
                meta_x = draw_badge(
                    draw, nx, curr_y - 2, "TIÊU ĐIỂM", fonts["badge_sm"], filled=True, pad_x=10, pad_y=4
                ) + 12

            draw.text((meta_x, curr_y), item["category"], font=fonts["meta_bold"], fill=DARK_GRAY)

            right_meta = f"{item['source']} • {item['rel_time']}"
            rmw, _ = text_size(draw, right_meta, fonts["meta_bold"])
            draw.text((nrx - rmw, curr_y), right_meta, font=fonts["meta_bold"], fill=DARK_GRAY)
            curr_y += 30

            # Tiêu đề (Serif đậm)
            h_font = fonts["headline_featured"] if idx == 0 else fonts["headline"]
            h_step = 38 if idx == 0 else 32
            title_lines = wrap_text_by_width(draw, item["title"], h_font, news_w, max_lines=2)
            for tline in title_lines:
                draw.text((nx, curr_y), tline, font=h_font, fill=BLACK)
                curr_y += h_step

            # Tóm tắt (Sans-serif thường, tối đa 2 dòng)
            if item.get("summary") and curr_y + 52 < max_news_y:
                curr_y += 4
                sum_lines = wrap_text_by_width(
                    draw, item["summary"], fonts["summary"], news_w, max_lines=2
                )
                for sline in sum_lines:
                    if curr_y + 26 > max_news_y:
                        break
                    draw.text((nx, curr_y), sline, font=fonts["summary"], fill=DARK_GRAY)
                    curr_y += 26

            curr_y += 16

    # Footer trong khung tin tức
    draw.line((nx, footer_sep_y, nrx, footer_sep_y), fill=BLACK, width=2)
    fy = footer_sep_y + 18
    left_footer = f"CHẾ ĐỘ E-INK ({WIDTH}×{HEIGHT})   •   NGUỒN TIN TỔNG HỢP RSS"
    right_footer = "OPEN-METEO AQI & RSS   •   TRANG 1 / 1"
    draw.text((nx, fy), left_footer, font=fonts["footer"], fill=DARK_GRAY)
    rfw, _ = text_size(draw, right_footer, fonts["footer"])
    draw.text((nrx - rfw, fy), right_footer, font=fonts["footer"], fill=DARK_GRAY)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG", optimize=True)
    print(f"[OK] Đã xuất ảnh dashboard: {output_path} ({WIDTH}x{HEIGHT})")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Render 1072x1448 newspaper-style weather & RSS PNG for Kindle Paperwhite 3."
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
        help="Dùng dữ liệu mẫu offline để test giao diện",
    )
    args = parser.parse_args()

    now = get_local_now()
    if args.mock:
        weather, aqi_val, news = get_mock_data()
    else:
        weather, aqi_val = fetch_weather_and_aqi()
        news = fetch_rss_items(now)

    render_dashboard(weather, aqi_val, news, Path(args.output))


if __name__ == "__main__":
    main()

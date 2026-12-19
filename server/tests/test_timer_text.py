"""Chay: .venv313\\Scripts\\python.exe tests\\test_timer_text.py"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from timer_text import parse, say_time  # noqa: E402
from vi_text import fix_asr, normalize_numbers  # noqa: E402

NOW = datetime(2026, 12, 19, 21, 0)
# cau -> (kind, [(act, "dd HH:MM")], phan lam ngay)
C = [
    ("ba mươi phút nữa tắt máy lạnh", "set", [("off", "19 21:30")], ""),
    ("hẹn giờ tắt máy lạnh hai tiếng", "set", [("off", "19 23:00")], ""),
    ("hẹn giờ tắt máy lạnh sau một tiếng rưỡi", "set", [("off", "19 22:30")], ""),
    ("tắt máy lạnh sau nửa tiếng", "set", [("off", "19 21:30")], ""),
    ("một giờ nữa tắt điều hòa", "set", [("off", "19 22:00")], ""),
    ("hai tiếng mười lăm phút nữa tắt máy lạnh", "set", [("off", "19 23:15")], ""),
    ("tắt máy lạnh lúc mười một giờ", "set", [("off", "19 23:00")], ""),
    ("mười một giờ rưỡi đêm tắt máy lạnh nha", "set", [("off", "19 23:30")], ""),
    ("11h30 tắt máy lạnh", "set", [("off", "19 23:30")], ""),
    ("23:15 tắt máy lạnh", "set", [("off", "19 23:15")], ""),
    ("sáu giờ sáng tắt máy lạnh", "set", [("off", "20 06:00")], ""),
    ("năm giờ kém mười lăm sáng tắt máy lạnh", "set", [("off", "20 04:45")], ""),
    ("mười hai giờ đêm tắt máy lạnh", "set", [("off", "20 00:00")], ""),
    ("hai giờ sáng mai tắt máy lạnh", "set", [("off", "20 02:00")], ""),
    ("năm giờ chiều mai bật máy lạnh", "set", [("on", "20 17:00")], ""),
    ("sáu giờ sáng bật máy lạnh tám giờ tắt", "set", [("on", "20 06:00"), ("off", "20 08:00")], ""),
    ("bật máy lạnh hai tiếng rồi tắt", "set", [("off", "19 23:00")], "bật máy lạnh"),
    ("bật máy lạnh hai sáu độ rồi ba tiếng sau tắt", "set", [("off", "20 00:00")], "bật máy lạnh 26 độ"),
    ("bật máy lạnh 26 độ 2 tiếng nữa tắt", "set", [("off", "19 23:00")], "bật máy lạnh 26 độ"),
    ("bật máy lạnh bốn lăm phút", "set", [("off", "19 21:45")], "bật máy lạnh"),
    ("tắt máy lạnh lúc 11 giờ được không", "set", [("off", "19 23:00")], ""),
    ("hẹn giờ tắt máy lạnh", "ask", None, None),
    ("hủy hẹn giờ", "cancel", None, None),
    ("tắt hẹn giờ đi", "cancel", None, None),
    ("thôi khỏi hẹn giờ nữa", "cancel", None, None),
    ("có hẹn giờ gì không", "list", None, None),
    ("còn bao lâu nữa máy lạnh tắt", "list", None, None),
    ("mấy giờ máy lạnh tắt", "list", None, None),
    ("bạn hẹn giờ được không", "can", None, None),
    ("ba mươi phút nữa tắt đảo gió", "unsupported", None, None),
    ("ba mươi phút nữa tắt tivi", "unsupported", None, None),
    ("ba mươi phút nữa chỉnh hai lăm độ", "maybe_unsupported", None, None),
    # khong phai hen gio
    *[(x, None, None, None) for x in (
        "mấy giờ rồi", "tắt máy lạnh", "bật máy lạnh hai sáu độ", "giảm hai độ", "để quạt nhẹ thôi", "xin chào",
        "máy lạnh bật được hai tiếng chưa", "máy lạnh có đang bật không", "chuyển tivi sang kênh bảy",
        "tăng âm lượng tivi ba lần", "tắt hết đi", "phòng đang bao nhiêu độ", "thôi tắt máy lạnh đi")],
]
bad = 0
for text, kind, timers, now_text in C:
    r = parse(normalize_numbers(fix_asr(text)), NOW)
    got = (r and r["kind"], r and r.get("timers") and [(a, at.strftime("%d %H:%M")) for a, at in r["timers"]],
           r and r.get("now_text"))
    if got != (kind, timers, now_text):
        bad += 1
        print("SAI", text, "\n   can ", (kind, timers, now_text), "\n   ra  ", got)
assert say_time(datetime(2026, 12, 20, 6, 0), NOW) == "6 giờ sáng mai"
assert say_time(datetime(2026, 12, 19, 23, 30), NOW) == "11 giờ 30 phút đêm"
print(f"Dung {len(C) - bad}/{len(C)}")
sys.exit(bool(bad))

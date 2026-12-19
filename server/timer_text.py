"""Hieu cau hen gio tieng Viet: "30 phút nữa tắt máy lạnh", "hẹn 11 giờ rưỡi đêm tắt", "bật máy lạnh 2 tiếng rồi tắt".

Dung luat, khong dung LLM: model 1.7B tinh gio hay sai, ma sai gio thi may lanh tat nham luc.
Dau vao la cau da qua vi_text.fix_asr + normalize_numbers (chu thuong).
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

_W = {"một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5, "lăm": 5, "sáu": 6, "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9,
      "mười": 10, "nửa": 0.5}
_N = r"(\d{1,3}|một|hai|ba|bốn|năm|sáu|bảy|bẩy|tám|chín|mười)"
_PART = r"(sáng|trưa|chiều|tối|đêm|khuya)"

# Khoang thoi gian. "giờ"/"h" chi la khoang khi co "sau/trong" o truoc hoac "nữa/sau/đồng hồ" o sau.
REL = re.compile(
    r"(?<!\w)(?P<pre>(?:sau|trong|thêm)\s+(?:vòng\s+|khoảng\s+)?)?(?:"
    r"(?P<half>nửa)\s+(?P<u0>tiếng|giờ)"
    rf"|(?P<h>{_N[1:-1]})\s*(?P<u>tiếng|giờ|h)(?P<dh>\s+đồng hồ)?(?:\s+(?P<r>rưỡi)|\s*(?P<m2>{_N[1:-1]})\s*(?:phút|p)?(?!\s*độ))?"
    r"|(?P<hr>tiếng rưỡi)"
    rf"|(?P<m>{_N[1:-1]})\s*(?:phút|p)"
    rf"|(?P<s>{_N[1:-1]})\s*giây"
    r")(?!\w)(?P<post>\s+(?:nữa|sau))?(?!\w)")
CLOCK = re.compile(
    rf"(?<!\w)(?:lúc\s+|vào\s+|đến\s+|tới\s+|đúng\s+)*(?:(?P<mid>nửa đêm)|(?P<p0>{_PART[1:-1]})?\s*(?P<h>{_N[1:-1]})\s*(?:giờ|h|:)"
    rf"(?:\s*(?P<r>rưỡi)|\s*kém\s+(?P<k>{_N[1:-1]})|\s*(?P<m>{_N[1:-1]})(?:\s*phút)?(?!\w)(?!\s*(?:độ|tiếng|giờ|h|lần)(?!\w)))?)"
    rf"(?:\s+(?P<p>{_PART[1:-1]}))?(?:\s+(?P<day>ngày mai|hôm sau|mai|nay|hôm nay))?(?!\w)")

TALK = re.compile(r"\bhẹn\b|\btimer\b")
CANCEL = re.compile(r"\b(?:hủy|huỷ|bỏ|xóa|xoá|khỏi|ngưng|dừng|tắt|thôi|đừng|không)\s+(?:cái\s+|hết\s+|mấy\s+|các\s+|lịch\s+|cần\s+)*hẹn\b")
CAN_Q = re.compile(r"\bhẹn giờ\b.*\bđược\s+(?:không|hông|ko)\s*\??$")
LIST_Q = re.compile(r"\bhẹn\b.*\b(?:không|chưa|gì|nào|mấy giờ|bao lâu|bao nhiêu|lúc nào|khi nào)\b"
                    r"|\b(?:còn\s+)?(?:bao lâu|mấy giờ|khi nào|chừng nào|lúc nào)\b.*\b(?:tắt|bật)\b"
                    r"|\b(?:tắt|bật)\b.*\b(?:lúc mấy giờ|mấy giờ|khi nào|chừng nào|lúc nào|bao lâu nữa)\b")
ASKING = re.compile(r"\b(?:chưa|không|hả|sao|gì)\s*\??$|\brồi\s*\??$")
POLITE_Q = re.compile(r"\bđược\s+(?:không|hông|ko)\s*\??$")
OFF = re.compile(r"\b(?:tắt|ngắt|nghỉ)\b")
ON = re.compile(r"\b(?:bật|mở|khởi động)\b")
NOT_POWER = re.compile(r"\b(?:tắt|bật|mở)\s+(?:chế độ\s+|cái\s+)*(?:đảo gió|quạt|đèn|tivi|ti vi|tv|loa|nhạc|tiếng)\b")
SPLIT = re.compile(r"\s*(?:,|\brồi\b|\bxong\b|\bvà\b|\bsau đó\b)\s*")
MAX = timedelta(hours=24)
ASK_TTL = 90                # giay: cho nguoi dung tra loi "sau bao lâu, hay lúc mấy giờ?"


@dataclass
class When:
    at: datetime
    rel: bool           # khoang thoi gian (30 phút nữa) hay gio dong ho
    future: bool        # co "nữa/sau/trong": chac chan la hen, khong phai "chạy 2 tiếng"
    start: int
    end: int


def _n(v) -> float:
    return _W[v] if v in _W else int(v)


def _rel(m, now: datetime) -> When | None:
    g = m.groupdict()
    future = bool(g["pre"] or g["post"])
    if g["u"] in ("giờ", "h") and not (future or g["dh"]) or g["u0"] == "giờ" and False:
        return None
    if g["half"]:
        sec = 1800
    elif g["h"]:
        sec = _n(g["h"]) * 3600 + (1800 if g["r"] else 0) + (_n(g["m2"]) * 60 if g["m2"] else 0)
    elif g["hr"]:
        sec = 5400
    elif g["m"]:
        sec = _n(g["m"]) * 60
    else:
        sec = _n(g["s"])
    return When(now + timedelta(seconds=sec), True, future, m.start(), m.end()) if sec > 0 else None


def _clock(m, now: datetime, base: datetime) -> When | None:
    g = m.groupdict()
    part, day = g["p"] or g["p0"], g["day"]
    if g["mid"]:
        h, mi, part = 0, 0, "sáng"
    else:
        h, mi = int(_n(g["h"])), 0
        if g["r"]:
            mi = 30
        elif g["m"]:
            mi = int(_n(g["m"]))
        elif g["k"]:
            h, mi = h - 1, 60 - int(_n(g["k"]))
    if not (0 <= h <= 24 and 0 <= mi < 60):
        return None
    h %= 24
    if h <= 12:
        if part == "sáng":
            h %= 12
        elif part == "trưa":
            h = h if h >= 10 else h + 12
        elif part == "chiều":
            h = h % 12 + 12
        elif part == "tối":
            h = 0 if h == 12 else h + 12 if h else 0
        elif part in ("đêm", "khuya"):
            h = 0 if h == 12 else h + 12 if h >= 7 else h
    t0 = now.replace(second=0, microsecond=0)
    if day in ("ngày mai", "mai", "hôm sau"):
        at = t0.replace(hour=h, minute=mi) + timedelta(days=1)
        return When(at, False, True, m.start(), m.end())
    hours = [h] if part or h > 12 or h == 0 else sorted({h % 12, h % 12 + 12})   # "11 giờ": 11 hay 23, lay cai gan nhat
    cands = []
    for x in hours:
        at = t0.replace(hour=x, minute=mi)
        cands.append(at if at > base else at + timedelta(days=1))
    return When(min(cands), False, False, m.start(), m.end())


def find_whens(t: str, now: datetime) -> list[When]:
    out, pos, base = [], 0, now
    while pos < len(t):
        best = None
        for rx, fn in ((REL, lambda m: _rel(m, now)), (CLOCK, lambda m: _clock(m, now, base))):
            p = pos
            while m := rx.search(t, p):
                w = fn(m)
                if w:
                    if best is None or w.start < best.start or (w.start == best.start and w.end > best.end):
                        best = w
                    break
                p = m.start() + 1
        if not best:
            break
        out.append(best)
        base, pos = max(base, best.at), best.end
    return out


def parse(text: str, now: datetime | None = None) -> dict | None:
    """-> None (khong phai cau hen gio) hoac {"kind": ...}:
    set: timers [(action, datetime)], now_text (phan lam ngay, vd. "bật máy lạnh 26 độ")
    ask: action (thieu gio) | cancel: action | list | can | unsupported | toolong"""
    now = now or datetime.now()
    t = " ".join(text.split())
    talk = bool(TALK.search(t))
    if CANCEL.search(t):
        m = re.search(r"\bhẹn\b.*", t)
        on, off = ON.search(m.group()), OFF.search(m.group())
        return {"kind": "cancel", "action": "on" if on and not off else "off" if off and not on else None}
    whens = find_whens(t, now)
    if CAN_Q.search(t) and not whens:
        return {"kind": "can"}
    if LIST_Q.search(t) and not whens:
        return {"kind": "list"}
    if not talk and (not whens or ASKING.search(t) and not POLITE_Q.search(t)):
        return None
    if not whens:
        if NOT_POWER.search(t):
            return {"kind": "unsupported"}
        return {"kind": "ask", "action": "on" if ON.search(t) and not OFF.search(t) else "off"}

    clauses = []                                       # moi ve cau toi da 1 moc gio
    for c in SPLIT.split(t):
        ws = find_whens(c, now)
        cuts = [0] + [w.start for w in ws[1:]] + [len(c)]
        clauses += [c[a:b].strip() for a, b in zip(cuts, cuts[1:])]
    timers, now_parts, base = [], [], now
    for c in filter(None, clauses):
        ws = find_whens(c, now)
        w = ws[0] if ws else None
        if w and not w.rel and timers:                 # "6 giờ sáng bật, 8 giờ tắt": 8 gio tinh tu luc 6 gio
            w = _clock(CLOCK.search(c, w.start), now, base) or w
        on, off = ON.search(c), OFF.search(c)
        if w is None:
            if not timers:
                now_parts.append(c)
            elif (on or off) and len(clauses) > 1 and timers[-1][0] is None:
                timers[-1] = ("off" if off else "on", timers[-1][1])
            continue
        if NOT_POWER.search(c):
            return {"kind": "unsupported"}
        rest = (c[:w.start] + " " + c[w.end:]).strip()
        if on and off and on.start() < off.start():    # "bật máy lạnh 26 độ 2 tiếng nữa tắt"
            now_parts.append(c[:min(w.start, off.start())].strip())
            act = "off"
        elif on and not off and w.rel and not w.future and not talk:
            now_parts.append(rest)                     # "bật máy lạnh 2 tiếng": bat ngay, 2 tieng sau tat
            act = "off"
        elif on or off:
            act = "off" if off else "on"
        else:
            act = None                                 # dong tu co the o ve sau: "2 tiếng nữa rồi tắt"
        timers.append((act, w.at))
        base = max(base, w.at)
    if not talk and all(a is None for a, _ in timers):
        if not any(w.future or not w.rel for w in whens):
            return None
        return {"kind": "maybe_unsupported"}           # "30 phút nữa chỉnh 25 độ": nguoi goi xem co lenh nao khong
    timers = [(a or "off", at) for a, at in timers]
    if any(at - now > MAX for _, at in timers):
        return {"kind": "toolong"}
    nt = " ".join(re.sub(r"\bhẹn(?: giờ)?\b", " ", " ".join(now_parts)).split())
    if not (ON.search(nt) or OFF.search(nt) or re.search(r"\bđộ\b|quạt|đảo gió|chế độ", nt)):
        nt = ""
    return {"kind": "set", "timers": timers, "now_text": nt}


def say_time(at: datetime, now: datetime | None = None) -> str:
    now = now or datetime.now()
    h = at.hour
    part = "đêm" if h < 1 or h >= 22 else "sáng" if h < 11 else "trưa" if h < 13 else "chiều" if h < 18 else "tối"
    h12 = h if 1 <= h <= 12 else 12 if h == 0 else h - 12
    mi = f" {at.minute} phút" if at.minute else ""
    return f"{h12} giờ{mi} {part}" + (" mai" if at.date() > now.date() and h >= 4 else "")


def say_left(seconds: float) -> str:
    if seconds < 55:
        return f"{max(1, round(seconds))} giây"
    m = max(1, round(seconds / 60))
    h, m = divmod(m, 60)
    return " ".join(x for x in (f"{h} tiếng" if h else "", f"{m} phút" if m else "") if x)

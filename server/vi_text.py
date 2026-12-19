"""Chuan hoa cau tieng Viet tu ASR truoc khi dua cho LLM, va kiem tra tham so tool theo cau noi.

ASR doc so thanh chu ("hai mươi lăm độ", "hai sáu độ"); model 1.7B hay hieu sai, nen doi ra so.
"""
import re

UNITS = {"không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5,
         "nhăm": 5, "sáu": 6, "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9}


# Loi nhan dang giong noi hay gap (sai dau) voi cac tu cua may lanh.
_ASR_AC = re.compile(r"\bmáy\s+(?:lăn|lan|lành|lãnh|lắng|làn|lẳng|lặn|lanh)\b")
_ASR_DH = re.compile(r"\b(?:điều|đều|diều)\s+(?:hoa|hóa|hỏa|hoá|hõa)\b")
_ASR_ON = re.compile(r"\b(?:đang|đáng|đan|đăng)\s+(?:bực|bậc|bắt|bất|bờ|bặt|bạt|bật)\b")
_ASR_SWING = re.compile(r"\b(?:đảo|đào|đáo|đạo|đão|đao|dao|đảu|đáu)\s+(?:gió|dó|giỏ|giò|gio|zó)\b")
# Dong tu bat/tat bi sai dau, chi sua khi dung ngay truoc thiet bi / chuc nang (tranh "một bậc").
_TARGET = r"(?=(?:cái\s+|chế độ\s+)?(?:đảo gió|máy lạnh|điều h(?:òa|oà)|quạt)\b)"
_ASR_VERB_ON = re.compile(r"\b(?:bực|bậc|bước|bặt|bất|bắt|bạt|bậy)\s+" + _TARGET)
_ASR_VERB_OFF = re.compile(r"\b(?:tắc|tác|tát|tắp|tấc|tạc)\s+" + _TARGET)


def fix_asr(text: str) -> str:
    """'máy lăn có đáng bực không' -> 'máy lạnh có đang bật không'; 'bực đào gió' -> 'bật đảo gió'."""
    text = _ASR_AC.sub("máy lạnh", text)
    text = _ASR_DH.sub("điều hòa", text)
    text = _ASR_SWING.sub("đảo gió", text)
    text = _ASR_VERB_ON.sub("bật ", text)
    text = _ASR_VERB_OFF.sub("tắt ", text)
    if re.search(r"máy lạnh|điều h(?:òa|oà)", text):
        text = _ASR_ON.sub("đang bật", text)
    return text


def normalize_numbers(text: str) -> str:
    t = text.split()
    out = []
    i = 0
    while i < len(t):
        w = t[i]
        nxt = t[i + 1] if i + 1 < len(t) else ""
        nxt2 = t[i + 2] if i + 2 < len(t) else ""
        if w == "mười":                                   # mười, mười tám, mười lăm
            val, i = 10, i + 1
            if nxt in UNITS and UNITS[nxt] > 0:
                val, i = 10 + UNITS[nxt], i + 1
            out.append(str(val))
        elif w in UNITS and UNITS[w] > 0 and nxt == "mươi":   # hai mươi, hai mươi lăm
            val, i = UNITS[w] * 10, i + 2
            if nxt2 in UNITS and UNITS[nxt2] > 0:
                val, i = val + UNITS[nxt2], i + 1
            out.append(str(val))
        elif (w in UNITS and UNITS[w] > 0 and nxt in UNITS and nxt2 == "độ"                  # hai sáu độ = 26
              or w in UNITS and UNITS[w] > 0 and nxt in ("lăm", "nhăm") and nxt2 == "phút"):   # bốn lăm phút = 45
            out.append(str(UNITS[w] * 10 + UNITS[nxt]))
            i += 2
        elif w in UNITS and nxt == "độ":                  # giảm hai độ = 2
            out.append(str(UNITS[w]))
            i += 1
        else:
            out.append(w)
            i += 1
    return " ".join(out)


# Truong nao model chi duoc dat khi cau noi co nhac toi (model nho hay tu them).
FIELD_HINTS = {
    "fan": re.compile(r"quạt|gió\s+(mạnh|nhẹ|to|nhỏ|yếu|vừa|cao|thấp|lớn)|tốc độ|mạnh lên|nhẹ lại"),
    "mode": re.compile(r"chế độ|làm lạnh|làm mát|sưởi|hút ẩm|\bkhô\b|tự động|quạt thôi|chỉ quạt"),
    "swing": re.compile(r"đảo|xoay|lắc|cánh"),
}
SWING_OFF = re.compile(r"(tắt|ngừng|dừng|thôi|bỏ|không)\s+(chế độ\s+|cái\s+)?(đảo|xoay|lắc)")
SWING_ON = re.compile(r"(bật|mở|cho|để)\s+(chế độ\s+|cái\s+)?(đảo|xoay|lắc)")
_AC = r"(máy lạnh|máy điều h(?:òa|oà)|điều h(?:òa|oà))"
_FILL = r"(cái\s+|giùm\s+|giúp\s+|hộ\s+|luôn\s+|cả\s+|lại\s+)*"
POWER_ON = re.compile(r"(bật|mở)\s+" + _FILL + _AC)
POWER_OFF = re.compile(r"tắt\s+" + _FILL + r"(" + _AC[1:-1] + r"|hết)")
# Muc quat noi ro trong cau ("quạt vừa", "quạt bật ở chế độ vừa", "quạt mạnh lên"): lay theo cau noi.
FAN_SAID = re.compile(r"quạt(?:\s+(?:bật|để|ở|chạy|chế độ|mức|tốc độ|số|cho|sang|về|lên|xuống))*\s+"
                      r"(vừa|trung bình|cao|mạnh|to|lớn|thấp|nhẹ|yếu|nhỏ|êm|tự động|auto)\b")
FAN_WORD = {"vừa": "normal", "trung bình": "normal", "cao": "high", "mạnh": "high", "to": "high",
            "lớn": "high", "thấp": "low", "nhẹ": "low", "yếu": "low", "nhỏ": "low", "êm": "low",
            "tự động": "auto", "auto": "auto"}
# Chê nóng / lạnh (khong noi so do): "lạnh quá" -> tang nhiet do, "nóng quá" -> giam ("máy lạnh" khong tinh).
COLD = re.compile(r"(?<!máy )\blạnh\s+(quá|ghê|qué|thế|vậy|lắm|run|buốt|cóng)\b|\b(rét|lạnh run|lạnh cóng)\b")
HOT = re.compile(r"\bnóng\s+(quá|ghê|thế|vậy|lắm|bức|nực)\b|\b(nực|oi bức|oi quá)\b")
TEMP_DOWN = re.compile(r"\b(giảm|hạ|bớt|xuống)\b")
TEMP_UP = re.compile(r"\b(tăng|thêm|nâng|lên)\b")


def ground_ac_args(text: str, args: dict) -> dict:
    """Bo truong model tu them; bat/tat may va dao gio theo dung cau noi."""
    a = dict(args)
    for field, rx in FIELD_HINTS.items():
        if field in a and not rx.search(text):
            a.pop(field)
    if POWER_OFF.search(text):
        a["power"] = False
    elif POWER_ON.search(text):
        a["power"] = True
    if SWING_OFF.search(text):
        a["swing"] = False
        if a.get("power") is False and not POWER_OFF.search(text):
            a.pop("power")                                  # "tắt đảo gió" khong phai tat may
    elif SWING_ON.search(text):
        a["swing"] = True
    m = FAN_SAID.search(text)
    if m:
        a["fan"] = FAN_WORD[m.group(1)]
    # Dau cua temperature_change theo dong tu ("giảm 1 độ" ma model ra +1).
    tc = a.get("temperature_change")
    if isinstance(tc, (int, float)) and tc and "độ" not in text:
        cold, hot = COLD.search(text), HOT.search(text)
        if cold and not hot:
            a["temperature_change"] = abs(tc)
        elif hot and not cold:
            a["temperature_change"] = -abs(tc)
    if isinstance(tc, (int, float)) and tc and "độ" in text:
        down, up = TEMP_DOWN.search(text), TEMP_UP.search(text)
        if down and not up:
            a["temperature_change"] = -abs(tc)
        elif up and not down:
            a["temperature_change"] = abs(tc)
    return a

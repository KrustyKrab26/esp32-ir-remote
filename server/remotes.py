"""Remote hoc duoc cho thiet bi khac (TV, quat, den, loa, dieu hoa khac...).

ESP32 chi bat ma (/learn) va phat lai (/send). Danh sach thiet bi va ma tung nut luu o
data/remotes.json; app (muc Remote) va tro ly dung chung.

Cau noi -> nut: luat theo ten thiet bi + ten nut / cach goi quen thuoc ("to lên" = tang am luong),
model LLM chi la du phong va phai khop voi cau noi (model 1.7B hay doan bua).
"""
import json
import os
import re
import statistics
import threading
import time
import unicodedata
import uuid
from difflib import SequenceMatcher
from pathlib import Path

from vi_text import UNITS

KINDS = {"tv": "Tivi", "fan": "Quạt", "light": "Đèn", "audio": "Loa / âm ly", "box": "Đầu thu / TV box",
         "ac": "Điều hòa khác", "other": "Khác"}

_D = [(f"d{i}", str(i)) for i in range(10)]
_NAV = [("up", "Lên"), ("down", "Xuống"), ("left", "Trái"), ("right", "Phải"), ("ok", "OK"),
        ("back", "Quay lại"), ("home", "Home")]
_VOL = [("vol_up", "Tăng âm lượng"), ("vol_down", "Giảm âm lượng"), ("mute", "Tắt tiếng")]
_CH = [("ch_up", "Kênh tiếp"), ("ch_down", "Kênh trước")]
PRESETS = {
    "tv": [("power", "Nguồn"), *_VOL, *_CH, *_NAV, ("menu", "Menu"), ("input", "Nguồn vào"), *_D],
    "box": [("power", "Nguồn"), *_NAV, ("menu", "Menu"), *_VOL, ("play", "Phát / dừng"), *_CH, *_D],
    "fan": [("power", "Nguồn"), ("speed", "Tốc độ"), ("swing", "Xoay"), ("timer", "Hẹn giờ"), ("mode", "Chế độ gió")],
    "light": [("power", "Nguồn"), ("on", "Bật"), ("off", "Tắt"), ("brighter", "Sáng hơn"), ("dimmer", "Tối hơn"),
              ("color", "Đổi màu")],
    "audio": [("power", "Nguồn"), *_VOL, ("play", "Phát / dừng"), ("next", "Bài tiếp"), ("prev", "Bài trước"),
              ("input", "Nguồn vào")],
    "ac": [("on", "Bật"), ("off", "Tắt")],
    "other": [("power", "Nguồn"), ("on", "Bật"), ("off", "Tắt")],
}
PRESET_NAME = {key: name for items in PRESETS.values() for key, name in items}

# Cach nguoi ta hay goi tung nut (sau khi chuan hoa).
ALIASES = {
    "power": ["nguồn", "nút nguồn"],
    "on": ["bật", "mở"],
    "off": ["tắt"],
    "vol_up": ["tăng âm lượng", "tăng âm", "tăng tiếng", "tăng volume", "âm lượng lên", "âm lượng tăng", "to lên",
               "to tiếng", "lớn tiếng", "vặn to", "mở to", "volume lên"],
    "vol_down": ["giảm âm lượng", "giảm âm", "giảm tiếng", "giảm volume", "âm lượng xuống", "âm lượng giảm",
                 "nhỏ lại", "nhỏ xuống", "nhỏ tiếng", "bớt tiếng", "bé lại", "vặn nhỏ", "volume xuống"],
    "mute": ["tắt tiếng", "tắt âm", "im lặng", "mute", "câm"],
    "ch_up": ["kênh tiếp", "kênh sau", "kênh kế", "chuyển kênh", "đổi kênh", "qua kênh", "kênh lên", "tăng kênh",
              "lên kênh"],
    "ch_down": ["kênh trước", "lùi kênh", "kênh lùi", "kênh xuống", "giảm kênh", "xuống kênh", "kênh cũ"],
    "up": ["lên trên", "đi lên", "nút lên", "mũi tên lên"],
    "down": ["xuống dưới", "đi xuống", "nút xuống", "mũi tên xuống"],
    "left": ["sang trái", "qua trái", "bên trái", "nút trái"],
    "right": ["sang phải", "qua phải", "bên phải", "nút phải"],
    "ok": ["ok", "oke", "enter", "nút chọn", "đồng ý"],
    "back": ["quay lại", "trở lại", "trở về", "back"],
    "home": ["home", "màn hình chính", "trang chủ"],
    "input": ["nguồn vào", "input", "đổi nguồn", "hdmi", "source"],
    "menu": ["menu"],
    "play": ["phát", "tạm dừng", "dừng", "play", "pause", "tiếp tục"],
    "next": ["bài tiếp", "bài sau", "qua bài", "next"],
    "prev": ["bài trước", "lùi bài", "bài cũ"],
    "speed": ["tốc độ", "số gió", "đổi số", "tăng gió"],
    "swing": ["xoay", "quay qua lại", "lắc"],
    "timer": ["hẹn giờ"],
    "mode": ["chế độ gió", "đổi chế độ"],
    "brighter": ["sáng hơn", "sáng lên", "tăng sáng", "sáng thêm"],
    "dimmer": ["tối hơn", "tối lại", "giảm sáng", "dịu lại", "mờ lại"],
    "color": ["đổi màu", "màu khác"],
}
for _i in range(10):
    ALIASES[f"d{_i}"] = [f"số {_i}", f"nút {_i}"]
# Khong noi ten thiet bi thi chi nhan cac nut nay ("tăng âm lượng" thi chi co TV/loa). Nut bat/tat,
# dieu huong... phai noi ro thiet bi, tranh bam nham ("ok cảm ơn em", "bật quạt" cua may lanh).
GLOBAL_KEYS = {"vol_up", "vol_down", "mute", "ch_up", "ch_down", "next", "prev"}
AC_CONTEXT = re.compile(r"quạt|gió|máy lạnh|điều hòa|\bđộ\b|nóng|lạnh")

KIND_WORDS = {
    "tv": ["tivi", "ti vi", "tv", "ti-vi", "tê vê", "tivy"],
    "fan": ["quạt máy", "quạt đứng", "quạt điện", "quạt trần", "quạt bàn", "quạt treo", "quạt hơi nước", "quạt cây"],
    "light": ["đèn"],
    "audio": ["loa", "âm ly", "amply", "dàn âm thanh", "dàn loa", "dàn karaoke"],
    "box": ["đầu thu", "android box", "tv box", "tivi box"],
    "ac": [],      # "máy lạnh" tron la cai Sanyo; dieu hoa khac phai goi ten rieng ("điều hòa phòng ngủ")
    "other": [],
}
AC_GENERIC = ["máy lạnh", "máy điều hòa", "điều hòa"]

# Cau noi chi gom dong tu bat/tat + ten thiet bi + may chu dem nay moi tinh la bam nut nguon
# ("tắt tivi đi em"); "mở youtube trên tivi" thi khong.
VERBS = {"bật": "on", "mở": "on", "tắt": "off"}
FILLER = set("đi giùm giúp hộ dùm nha nhé nhá với luôn em anh chị mình tui tôi cho cái lại lên ạ ơi coi thử "
             "xem bạn hết thôi nào cái giùm dùm".split())

_NUMW = {**{k: v for k, v in UNITS.items() if v}, "mười": 10}
_NUMW_RX = "|".join(sorted(_NUMW, key=len, reverse=True))
COUNT_RE = re.compile(r"(\d+|" + _NUMW_RX + r")\s*(?:lần|nấc|cái|bậc|mức|cấp|vạch|lượt)(?!\w)")
CHANNEL_RE = re.compile(r"kênh\s+(?:số\s+)?(\d{1,3}|" + _NUMW_RX + r")(?!\w)")

# Dau thanh dat 2 kieu ("hoà"/"hòa", "thuỷ"/"thủy"): quy ve 1 kieu de so khop.
_OA = {"oà": "òa", "oá": "óa", "oả": "ỏa", "oã": "õa", "oạ": "ọa", "oè": "òe", "oé": "óe", "oẻ": "ỏe",
       "oẽ": "õe", "oẹ": "ọe", "uỳ": "ùy", "uý": "úy", "uỷ": "ủy", "uỹ": "ũy", "uỵ": "ụy"}
_OA_RX = re.compile("|".join(_OA))


def norm(s) -> str:
    s = unicodedata.normalize("NFC", str(s or "")).lower()
    s = _OA_RX.sub(lambda m: _OA[m.group(0)], s)
    s = re.sub(r"[^\w\s]", " ", s)
    return " ".join(s.split())


ALIASES_N = {k: [norm(p) for p in v] for k, v in ALIASES.items()}
KIND_WORDS_N = {k: [norm(p) for p in v] for k, v in KIND_WORDS.items()}
AC_GENERIC_N = [norm(p) for p in AC_GENERIC]
_RX: dict[str, re.Pattern] = {}


def has(text: str, phrase: str) -> bool:
    rx = _RX.get(phrase)
    if rx is None:
        rx = _RX[phrase] = re.compile(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)")
    return bool(phrase) and rx.search(text) is not None


def _num(v: str) -> int:
    return int(v) if v.isdigit() else _NUMW[v]


def parse_times(t: str) -> int:
    m = COUNT_RE.search(t)
    return max(1, min(10, _num(m.group(1)))) if m else 1


# ---------------- Ma IR ----------------
def clean_raw(raw: list[int], tol: float = 0.2) -> list[int]:
    """ESP32 do xung bi rung vai chuc us khi WiFi chay: gom cac do dai gan nhau (lech < 20%)
    thanh 1 nhom va thay bang trung vi cua nhom, de phat lai deu nhu remote that."""
    out = list(raw)
    for parity in (0, 1):                       # xung (mark) va khoang nghi (space) rieng
        vals = [v for i, v in enumerate(raw) if i % 2 == parity and v < 20000]
        groups: list[list[int]] = []
        for v in sorted(vals):
            if groups and v <= groups[-1][0] * (1 + tol):
                groups[-1].append(v)
            else:
                groups.append([v])
        rep = {}
        for g in groups:
            med = round(statistics.median(g))
            for v in g:
                rep[v] = med
        out = [rep.get(v, v) if i % 2 == parity else v for i, v in enumerate(out)]
    return out


def code_from_capture(r: dict) -> dict:
    raw = [int(x) for x in r.get("raw") or []]
    code = {"proto": r.get("proto") or "UNKNOWN", "bits": int(r.get("bits") or 0), "raw": clean_raw(raw), "khz": 38}
    if r.get("state"):
        code["state"] = r["state"]
    elif r.get("value") and code["proto"] != "UNKNOWN":
        code["value"] = r["value"]
    else:
        code["proto"] = "UNKNOWN"
    return code


def describe_code(c: dict) -> str:
    if c.get("state"):
        return f"{c['proto']} · mã điều hòa {len(c['state']) // 2} byte"
    if c.get("proto") not in (None, "", "UNKNOWN"):
        return f"{c['proto']} · {c.get('bits')} bit"
    return f"Mã thô · {len(c.get('raw') or [])} xung"


# ---------------- Luu tru ----------------
class RemoteStore:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.Lock()
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.data = {"devices": []}

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def devices(self) -> list[dict]:
        return self.data["devices"]

    def get(self, dev_id: str) -> dict | None:
        return next((d for d in self.devices() if d["id"] == dev_id), None)

    def button(self, dev_id: str, btn_id: str):
        d = self.get(dev_id)
        b = next((b for b in d["buttons"] if b["id"] == btn_id), None) if d else None
        return d, b

    def add_device(self, name: str, kind: str) -> dict:
        with self._lock:
            d = {"id": uuid.uuid4().hex[:8], "name": name, "kind": kind, "buttons": []}
            self.devices().append(d)
            self._save()
            return d

    def update_device(self, dev_id: str, name: str | None = None, kind: str | None = None) -> dict | None:
        with self._lock:
            d = self.get(dev_id)
            if d:
                if name:
                    d["name"] = name
                if kind:
                    d["kind"] = kind
                self._save()
            return d

    def delete_device(self, dev_id: str) -> bool:
        with self._lock:
            n = len(self.devices())
            self.data["devices"] = [d for d in self.devices() if d["id"] != dev_id]
            self._save()
            return len(self.devices()) < n

    def set_button(self, dev_id: str, name: str, key: str | None, code: dict) -> dict:
        """Hoc lai nut da co (cung key hoac cung ten) thi ghi de, giu vi tri."""
        with self._lock:
            d = self.get(dev_id)
            b = next((b for b in d["buttons"] if (key and b.get("key") == key) or norm(b["name"]) == norm(name)), None)
            if not b:
                b = {"id": uuid.uuid4().hex[:8]}
                d["buttons"].append(b)
            b.update(name=name, key=key or None, code=code, learned=time.strftime("%Y-%m-%d %H:%M"))
            self._save()
            return b

    def set_ac(self, dev_id: str, cfg: dict | None, state: dict | None = None) -> dict | None:
        """Dieu hoa nhan dien duoc giao thuc: luu cau hinh (giao thuc, model...) va trang thai."""
        with self._lock:
            d = self.get(dev_id)
            if d:
                if cfg is None:
                    d.pop("ac", None)
                    d.pop("state", None)
                else:
                    d["ac"] = cfg
                    d["state"] = state
                self._save()
            return d

    def set_ac_state(self, dev_id: str, state: dict):
        with self._lock:
            d = self.get(dev_id)
            if d and d.get("ac"):
                d["state"] = state
                self._save()

    def rename_button(self, dev_id: str, btn_id: str, name: str):
        with self._lock:
            _, b = self.button(dev_id, btn_id)
            if b:
                b["name"] = name
                self._save()
            return b

    def delete_button(self, dev_id: str, btn_id: str) -> bool:
        with self._lock:
            d = self.get(dev_id)
            if not d:
                return False
            n = len(d["buttons"])
            d["buttons"] = [b for b in d["buttons"] if b["id"] != btn_id]
            self._save()
            return len(d["buttons"]) < n

    @staticmethod
    def public_button(b: dict) -> dict:
        return {"id": b["id"], "name": b["name"], "key": b.get("key"), "info": describe_code(b["code"])}

    def public_device(self, d: dict) -> dict:
        out = {"id": d["id"], "name": d["name"], "kind": d["kind"], "kind_name": KINDS.get(d["kind"], d["kind"]),
               "buttons": [self.public_button(b) for b in d["buttons"]]}
        if d.get("ac"):
            out["ac"] = {"proto": d["ac"]["proto"], "model_name": d["ac"].get("model_name") or "",
                         "state": d.get("state")}
        return out

    def public(self) -> list[dict]:
        return [self.public_device(d) for d in self.devices()]


def presets_public() -> dict:
    return {k: [{"key": key, "name": name} for key, name in v] for k, v in PRESETS.items()}


# ---------------- Cau noi -> nut ----------------
def device_phrases(dev: dict) -> set[str]:
    name = norm(dev["name"])
    out = {name} if name else set()
    words = KIND_WORDS_N.get(dev["kind"], [])
    out.update(words)
    gen = words + (AC_GENERIC_N if dev["kind"] == "ac" else [])
    for w in gen:                                   # "tivi sony" -> ca "tv sony"; "điều hòa phòng ngủ" -> "máy lạnh phòng ngủ"
        if name.startswith(w + " "):
            rest = name[len(w) + 1:]
            out.update(f"{w2} {rest}" for w2 in gen)
    if dev["kind"] == "ac":
        out -= set(AC_GENERIC_N)                    # ten chi la "Điều hòa" thi trung voi may lanh Sanyo
    return out


def mentioned(t: str, devices: list[dict]) -> list[dict]:
    """Thiet bi duoc goi ten trong cau (cum ten dai nhat thang)."""
    scored = []
    for d in devices:
        s = max((len(p) for p in device_phrases(d) if has(t, p)), default=0)
        if s:
            scored.append((s, d))
    if not scored:
        return []
    top = max(s for s, _ in scored)
    return [d for s, d in scored if s == top]


def _is_digit_key(b: dict) -> bool:
    k = b.get("key") or ""
    return len(k) == 2 and k[0] == "d" and k[1].isdigit()


def button_phrases(b: dict) -> set[str]:
    ph = set(ALIASES_N.get(b.get("key"), ()))
    if not _is_digit_key(b) and not norm(b["name"]).isdigit():
        ph.add(norm(b["name"]))                     # nut so chi nhan "số 7" / "kênh 7", khong nhan so tro
    return {p for p in ph if p}


def best_button(t: str, dev: dict, explicit: bool):
    best, score = None, 0
    for b in dev["buttons"]:
        if not explicit and b.get("key") not in GLOBAL_KEYS:
            continue
        for p in button_phrases(b):
            if len(p) > score and has(t, p):
                best, score = b, len(p)
    return best, score


def digit_button(dev: dict, ch: str):
    return next((b for b in dev["buttons"] if b.get("key") == f"d{ch}" or norm(b["name"]) == ch), None)


def drop_phrase(t: str, p: str) -> str:
    return re.sub(r"(?<!\w)" + re.escape(p) + r"(?!\w)", " ", t, count=1)


def power_verb(t: str, dev: dict) -> str | None:
    rest = t
    for p in sorted(device_phrases(dev), key=len, reverse=True):
        if has(rest, p):
            rest = drop_phrase(rest, p)
            break
    words = rest.split()
    verbs = [w for w in words if w in VERBS]
    if not verbs or any(w not in FILLER and w not in VERBS for w in words):
        return None
    return VERBS[verbs[0]]


def pick_power(dev: dict, verb: str):
    want = {"on": "bật", "off": "tắt"}[verb]
    for b in dev["buttons"]:
        if b.get("key") == verb or norm(b["name"]) == want:
            return b
    for b in dev["buttons"]:
        if b.get("key") == "power" or "nguồn" in norm(b["name"]):
            return b
    return None


def match_command(text: str, devices: list[dict]) -> dict | None:
    """-> {"device", "buttons": [...], "times", "channel"?} hoac {"device", "buttons": [], "wanted": ten nut
    chua hoc} hoac None (khong phai lenh cho thiet bi da hoc)."""
    if not devices:
        return None
    t = norm(text)
    named = mentioned(t, devices)
    explicit = bool(named)
    if not explicit and AC_CONTEXT.search(t):
        return None                                  # "cho quạt to lên", "gió nhỏ lại": la may lanh
    cands = named or devices
    if explicit:                                     # "âm lượng tv giảm" -> tim nut trong "âm lượng giảm"
        t = " ".join(drop_phrase(t, max((p for p in device_phrases(named[0]) if has(t, p)), key=len)).split())
    m = CHANNEL_RE.search(t)                       # "chuyển kênh 7" -> bam nut 7
    if m:
        digits = str(_num(m.group(1)))
        for d in cands:
            if not explicit and d["kind"] not in ("tv", "box"):
                continue
            seq = [digit_button(d, ch) for ch in digits]
            if all(seq):
                return {"device": d, "buttons": seq, "times": 1, "channel": digits}
        if explicit:
            return {"device": cands[0], "buttons": [], "wanted": "các nút số"}
    found = []
    for d in cands:
        b, s = best_button(t, d, explicit)
        if b:
            found.append((s, d, b))
    if found:
        top = max(f[0] for f in found)
        tops = [f for f in found if f[0] == top]
        if not explicit and len(tops) > 1:
            return None                              # nhieu thiet bi cung co nut nay ma khong noi ro
        _, d, b = tops[0]
        return {"device": d, "buttons": [b], "times": parse_times(t)}
    if not explicit:
        return None
    d = cands[0]
    verb = power_verb(t, d)
    if verb:
        b = pick_power(d, verb)
        if b:
            return {"device": d, "buttons": [b], "times": 1}
        return {"device": d, "buttons": [], "wanted": "nguồn"}
    kind_keys = {k for k, _ in PRESETS.get(d["kind"], [])}
    for key, phrases in ALIASES_N.items():          # goi dung ten nut nhung chua hoc
        if key in kind_keys and key not in ("on", "off", "power") and any(has(t, p) for p in phrases):
            return {"device": d, "buttons": [], "wanted": PRESET_NAME[key].lower()}
    return None


def find_device(devices: list[dict], name) -> dict | None:
    n = norm(name)
    if not n:
        return None
    for d in devices:
        if norm(d["name"]) == n or d["id"] == name:
            return d
    best = max(devices, key=lambda d: SequenceMatcher(None, norm(d["name"]), n).ratio(), default=None)
    return best if best and SequenceMatcher(None, norm(best["name"]), n).ratio() >= 0.75 else None


def find_button(dev: dict, name) -> dict | None:
    n = norm(name)
    if not n:
        return None
    for b in dev["buttons"]:
        if norm(b["name"]) == n or b.get("key") == name or n in ALIASES_N.get(b.get("key"), ()):
            return b
    best = max(dev["buttons"], key=lambda b: SequenceMatcher(None, norm(b["name"]), n).ratio(), default=None)
    return best if best and SequenceMatcher(None, norm(best["name"]), n).ratio() >= 0.75 else None


def ground_press(text: str, args: dict, devices: list[dict]) -> dict | None:
    """Kiem tra loi goi press_button cua model voi cau noi: thiet bi phai duoc nhac (hoac nha chi co 1),
    nut phai co that; nut nguon/bat/tat chi bam khi luat da nhan ra (tranh tat nham TV)."""
    t = norm(text)
    named = mentioned(t, devices)
    dev = find_device(devices, args.get("device"))
    if named and dev not in named:
        dev = named[0]
    if dev is None and len(devices) == 1:
        dev = devices[0]
    if dev is None:
        return None
    b = find_button(dev, args.get("button"))
    if not b:
        return None
    said = any(has(t, p) for p in button_phrases(b))
    if not said and (not named or b.get("key") in ("power", "on", "off")):
        return None
    return {"device": dev, "buttons": [b], "times": parse_times(t)}


def summary_for_llm(devices: list[dict], limit: int = 14) -> str:
    """'- Tivi: Nguồn, Tăng âm lượng, ..., các nút số' cho prompt."""
    lines = []
    for d in devices:
        names = [b["name"] for b in d["buttons"] if not (_is_digit_key(b) or norm(b["name"]).isdigit())]
        if any(_is_digit_key(b) or norm(b["name"]).isdigit() for b in d["buttons"]):
            names.append("các nút số")
        shown = ", ".join(names[:limit]) + (", ..." if len(names) > limit else "")
        lines.append(f"- {d['name']}: {shown or '(chưa học nút nào)'}")
    return "\n".join(lines)


def say_device(d: dict) -> str:
    n = d["name"]
    return n if len(n) > 1 and n[1].isupper() else n[:1].lower() + n[1:]

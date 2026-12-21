"""Tro ly nha: cau noi (tieng Viet) -> LLM chon tool -> goi ESP32 -> tra loi 1 cau."""
import asyncio
import collections
import json
import random
import re
import time
import unicodedata
import uuid
from datetime import datetime

from esp32 import Esp32, Esp32Error
from llm import LlamaServer
from ir_ac import IrTool, apply_change, split_raw
from remotes import (AC_GENERIC_N, RemoteStore, device_phrases, find_button, find_device, ground_press, has, match_command,
                     mentioned, norm, say_device, summary_for_llm)
from timer_text import ASK_TTL, find_whens, parse as parse_timer, say_left, say_time
from timers import MAIN
from vi_text import fix_asr, ground_ac_args, normalize_numbers

MODES = ["cool", "heat", "dry", "fan", "auto"]
FANS = ["auto", "low", "normal", "high"]
MODE_VI = {"cool": "làm lạnh", "heat": "sưởi", "dry": "hút ẩm", "fan": "quạt", "auto": "tự động"}
FAN_VI = {"auto": "tự động", "low": "thấp", "normal": "vừa", "high": "cao"}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "set_air_conditioner",
            "description": "Control the air conditioner (máy lạnh / điều hòa). Include ONLY the fields "
                           "the user wants to change.",
            "parameters": {
                "type": "object",
                "properties": {
                    "power": {"type": "boolean", "description": "true = turn on (bật), false = turn off (tắt)"},
                    "mode": {"type": "string", "enum": MODES,
                             "description": "cool=làm lạnh, heat=sưởi, dry=hút ẩm, fan=quạt, auto=tự động"},
                    "temperature": {"type": "integer", "minimum": 16, "maximum": 30,
                                    "description": "Absolute target temperature in °C"},
                    "temperature_change": {"type": "integer",
                                           "description": "Relative change in °C, e.g. -2 for 'giảm 2 độ', "
                                                          "1 for 'tăng 1 độ' or 'nóng quá'"},
                    "fan": {"type": "string", "enum": FANS,
                            "description": "Fan speed: auto=tự động, low=thấp/nhẹ, normal=vừa, high=cao/mạnh"},
                    "swing": {"type": "boolean", "description": "Louver swing (đảo gió) on/off"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_home_status",
            "description": "Read the current air conditioner state and the room temperature / humidity.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

# Chi dua cho model khi da hoc remote it nhat 1 thiet bi (TV, quat, den...).
def press_tool(devices: list[dict]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": "press_button",
            "description": "Press a button on the learned IR remote of another device (TV, fan, light, "
                           "speaker...). Use the exact device and button names from the list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "device": {"type": "string", "enum": [d["name"] for d in devices]},
                    "button": {"type": "string", "description": "Button name from the list, e.g. Nguồn"},
                    "times": {"type": "integer", "minimum": 1, "maximum": 10,
                              "description": "How many presses, only if the user says a number"},
                },
                "required": ["device", "button"],
            },
        },
    }

SYSTEM = """Bạn là trợ lý nhà thông minh, nói tiếng Việt.
- Khi người dùng muốn điều khiển thiết bị, BẮT BUỘC gọi công cụ, không hỏi lại. Không được nói là đã làm nếu chưa gọi công cụ.
- Câu của người dùng đến từ nhận dạng giọng nói: chữ thường, không dấu câu, có thể sai vài chữ. Hãy đoán ý hợp lý.
- "máy lạnh", "điều hòa", "máy điều hòa" là cùng một thiết bị.
- Chỉ truyền những tham số người dùng nhắc tới, không tự thêm tham số khác.
- Trả lời 1 câu ngắn (dưới 20 từ), không emoji, không markdown, chỉ nói điều có trong kết quả công cụ.
Ví dụ:
"bật máy lạnh" / "mở điều hòa" -> set_air_conditioner(power=true)
"mở máy lạnh 26 độ" -> set_air_conditioner(power=true, temperature=26)
"tắt máy lạnh" -> set_air_conditioner(power=false)
"chỉnh 25 độ" / "để 25 độ" -> set_air_conditioner(temperature=25)
"giảm 2 độ" -> set_air_conditioner(temperature_change=-2)
"nóng quá" -> set_air_conditioner(temperature_change=-2)
"lạnh quá" -> set_air_conditioner(temperature_change=2)
"quạt mạnh lên" -> set_air_conditioner(fan="high")
"bật đảo gió" -> set_air_conditioner(swing=true)
"tắt đảo gió" -> set_air_conditioner(swing=false)   (không phải tắt máy)
"phòng bao nhiêu độ" -> get_home_status()
Chào hỏi, nói chuyện, HỎI trạng thái (máy lạnh có đang bật không, độ ẩm bao nhiêu...) hoặc nhờ thiết bị {other}: KHÔNG gọi công cụ, chỉ trả lời ngắn.
Thiết bị hiện có: 1 máy lạnh.{devices}
Trạng thái lúc này:
{status}"""

# Buoc 2: tra loi kieu tro chuyen (se duoc doc bang giong nu VieNeu-TTS).
SYSTEM_CHAT = """Bạn là trợ lý nhà thông minh, nói tiếng Việt như bạn bè thân trong nhà: tự nhiên, thoải mái, không khách sáo. Xưng "tui", gọi người dùng là "bạn". Không xưng "em", không dùng "dạ", "ạ", "vâng".
Quy tắc:
- Câu trả lời sẽ được đọc thành tiếng: 1 đến 2 câu ngắn, giọng nói chuyện, không emoji, không markdown, không gạch đầu dòng.
- Câu của người dùng đến từ nhận dạng giọng nói, có thể sai chữ (ví dụ "máy lăn" là "máy lạnh", "đang bực" là "đang bật", "hê lô" là "hello"). Hãy đoán ý và trả lời đúng ý.
- Khi được hỏi trạng thái, nhiệt độ, độ ẩm, giờ giấc: trả lời đúng theo thông tin bên dưới, không bịa số.
- Hiện tui điều khiển được máy lạnh (bật tắt, nhiệt độ 16-30 độ, chế độ làm lạnh/hút ẩm/quạt/sưởi/tự động, quạt thấp/vừa/cao/tự động, đảo gió) và đo nhiệt độ, độ ẩm trong phòng.{remotes}
- "Đảo gió" là cánh gió của máy lạnh tự lắc lên xuống để gió thổi đều khắp phòng; tắt đảo gió thì cánh đứng yên, gió thổi một hướng. Máy lạnh này CÓ đảo gió; hỏi "có đảo gió không" là hỏi lúc này đang đảo gió hay không.
- Nói về máy lạnh thì gọi là "máy lạnh" hoặc "nó", không nói "tui đang chạy".
- Chào hỏi, cảm ơn, tán gẫu thì đáp lại vui vẻ, ngắn gọn.
- Không cần lần nào cũng hỏi lại "bạn cần gì thêm không".
Ví dụ cách nói:
Người dùng: xin chào -> Tui: Chào bạn, nay cần tui giúp gì nè?
Người dùng: hê lô em -> Tui: Hello bạn, tui đây!
Người dùng: cảm ơn nhé -> Tui: Có gì đâu, cần gì cứ gọi tui nha.
Người dùng: máy lạnh có đang bật không -> Tui: (đọc trạng thái bên dưới) Máy lạnh đang tắt nè, bạn muốn tui bật lên không?
Người dùng: phòng có nóng không -> Tui: (đọc nhiệt độ phòng bên dưới) rồi nhận xét ngắn là nóng, mát hay dễ chịu.
Người dùng: mở nhạc đi -> Tui: Mở nhạc thì tui chưa làm được rồi.
Thông tin nhà lúc này ({now}):
{status}{facts}"""

WEEKDAYS = ["thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật"]

CALL_RE = re.compile(r"<tool_call>\s*<function=([\w\-.]+)>(.*?)</function>\s*</tool_call>", re.S)
PARAM_RE = re.compile(r"<parameter=([\w\-.]+)>\s*(.*?)\s*</parameter>", re.S)
THINK_RE = re.compile(r"<think>.*?</think>", re.S)


def _val(v: str):
    try:
        return json.loads(v)
    except ValueError:
        return v.strip()


TOOL_NAMES = [t["function"]["name"] for t in TOOLS] + ["press_button"]
PY_CALL_RE = re.compile(r"\b(" + "|".join(TOOL_NAMES) + r")\s*\(([^()]*)\)")
PY_ARG_RE = re.compile(r"(\w+)\s*=\s*(\"[^\"]*\"|'[^']*'|[^,\s)]+)")
FAKE_CALL_RE = re.compile(r"\b[a-z]+(?:_[a-z]+)+\s*\([^()]*\)|<tool_call>")


def _py_val(v: str):
    v = v.strip()
    if v[:1] in "\"'":
        return v[1:-1]
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    for cast in (int, float):
        try:
            return cast(v)
        except ValueError:
            pass
    return v


def parse_py_calls(text: str) -> list[dict]:
    """Dinh dang goi ham kieu Python ma dong LFM hay dung: set_air_conditioner(power=true, temperature=25)."""
    return [{"id": "call_" + uuid.uuid4().hex[:8], "name": name,
             "args": {k: _py_val(v) for k, v in PY_ARG_RE.findall(body)}}
            for name, body in PY_CALL_RE.findall(text)]


def parse_xml_calls(text: str) -> list[dict]:
    """Du phong khi llama-server khong tach san tool_calls: doc dinh dang XML cua LFM3."""
    calls = []
    for name, body in CALL_RE.findall(text):
        args = {k: _val(v) for k, v in PARAM_RE.findall(body)}
        calls.append({"id": "call_" + uuid.uuid4().hex[:8], "name": name, "args": args})
    return calls


EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")


def clean_reply(text: str) -> str:
    text = THINK_RE.sub("", text or "")
    text = CALL_RE.sub("", text)
    text = PY_CALL_RE.sub("", text).replace("[]", "")
    text = text.replace("<think>", "").replace("</think>", "").replace("**", "")
    text = EMOJI_RE.sub("", text)
    return " ".join(text.split())


def _bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    s = str(v).strip().lower()
    if s in ("true", "1", "on", "yes", "bật", "bat", "mở", "mo"):
        return True
    if s in ("false", "0", "off", "no", "tắt", "tat"):
        return False
    return None


def describe_state(ac: dict | None, room: dict | None) -> str:
    lines = []
    if ac:
        if ac.get("power"):
            lines.append(f"- Máy lạnh: đang BẬT, {MODE_VI.get(ac['mode'], ac['mode'])}, {ac['temp']}°C, "
                         f"quạt {FAN_VI.get(ac['fan'], ac['fan'])}, {'đang' if ac.get('swing') else 'không'} đảo gió.")
        else:
            lines.append(f"- Máy lạnh: đang TẮT (cài đặt đã lưu: {MODE_VI.get(ac['mode'], ac['mode'])}, {ac['temp']}°C).")
    else:
        lines.append("- Máy lạnh: không kết nối được (ESP32 mất mạng?).")
    if room and room.get("ok"):
        lines.append(f"- Trong phòng (cảm biến DHT11): nhiệt độ {room['t']:.0f}°C, độ ẩm {room['h']:.0f}%.")
    return "\n".join(lines)


def now_text() -> str:
    t = time.localtime()
    return f"{t.tm_hour} giờ {t.tm_min:02d}, {WEEKDAYS[t.tm_wday]} ngày {t.tm_mday}/{t.tm_mon}/{t.tm_year}"


NUM_RE = re.compile(r"\d+")
# Cau hoi ("đảo gió có đang bật không", "quạt vừa à"): luat du phong khong duoc tu bien thanh lenh.
QUESTION_RE = re.compile(r"\b(không|chưa|à|hả|hở|chứ|sao|gì|nào|bao nhiêu|là gì)\s*\??$|\?$")
# Hoi trang thai ("đảo gió có đang bật không", "máy lạnh có bật không"): khong bao gio gui lenh,
# du model lo goi set_air_conditioner. Con "bật máy lạnh được không" la nho lam, van gui lenh.
STATE_Q = re.compile(r"(\bđang\b|\b(?:có|còn)\s+(?:bật|tắt|mở|chạy|đảo)\b).*\b(không|chưa)\s*\??$"
                     r"|\b(?:bật|tắt|mở|chạy)\s+(?:rồi\s+)?chưa\s*\??$")
# Hoi nghia ("đảo gió là gì vậy em"): khong phai lenh, du model lo goi tool.
INFO_Q = re.compile(r"\b(?:là gì|là sao|là cái gì|nghĩa là gì|để làm gì|dùng làm gì)\b")
SENT_RE = re.compile(r"[^.!?]+[.!?]*")
OK_END = ["rồi nha", "rồi đó", "rồi nè"]
OPEN = ["Ok, tui", "Tui"]
# Model nho thinh thoang van quen cach xung ho: "Dạ em..." -> "Tui..."
_DA_RE = re.compile(r"^(?:dạ|vâng)\s*[,.!]?\s*", re.I)
_A_RE = re.compile(r"\s+ạ(?=\s*[.!?,]|\s*$)")
_EM_RE = re.compile(r"\b[Ee]m\b")


def casual(text: str) -> str:
    text = _A_RE.sub("", _DA_RE.sub("", text.strip()))
    text = _EM_RE.sub(lambda m: "Tui" if m.group(0) == "Em" else "tui", text)
    return text[:1].upper() + text[1:]


def op() -> str:
    return random.choice(OPEN)
# Cau hoi thi khong bam nut TV/quat; "tắt tivi giúp em được không" van la nho lam.
LEAVING = re.compile(r"\bngủ\b|\b(?:đi|ra)\s+(?:ra\s+)?(?:ngoài|làm|học|chơi|chợ)\b")
PRESS_Q = re.compile(r"(?<!được )\b(?:không|chưa|hả|hở|sao|gì|bao nhiêu|là gì)\s*\??\s*$")
# Cau co nhac may lanh: lenh cho TV/quat di kem khong duoc xoa lenh may lanh.
AC_GENERIC = re.compile(r"(?<!\w)(?:máy lạnh|điều h(?:òa|oà)|đảo gió)(?!\w)")
MAIN_NAMED = re.compile(r"sanyo|máy lạnh chính|(?:máy lạnh|điều h(?:òa|oà)) (?:ở |dưới |trên )?nhà")
# ASR hay nghe "tắt điều hòa" thanh "đặt điều hòa" / "đạt điều hòa": khong co so (nhiet do, gio) thi hoi lai.
VERB_UNSURE = re.compile(r"^(?:\w+\s+)?(?:đặt|đạt|đắt|đất|tặt)\s+(?:cái\s+)?(?:máy lạnh|điều h(?:òa|oà))")
AC_WORDS = re.compile(r"máy lạnh|điều h(?:òa|oà)|đảo gió|\bđộ\b|nóng|lạnh")
PRESS_SAY = {"vol_up": "tăng âm lượng", "vol_down": "giảm âm lượng", "mute": "tắt tiếng",
             "ch_up": "chuyển kênh tiếp trên", "ch_down": "chuyển về kênh trước trên",
             "next": "chuyển bài tiếp trên", "prev": "quay lại bài trước trên",
             "brighter": "chỉnh sáng hơn cho", "dimmer": "chỉnh tối hơn cho", "speed": "đổi tốc độ"}
STEP_KEYS = {"vol_up", "vol_down", "brighter", "dimmer"}


def system_prompt(ac, room, devices: list[dict]) -> str:
    if not devices:
        return SYSTEM.format(status=describe_state(ac, room), other="khác (TV, nhạc, đèn...)", devices="")
    d = next((d for d in devices if d["buttons"]), devices[0])
    names = [b["name"] for b in d["buttons"]]
    ex = ""
    if names:
        pw = next((n for n in names if "nguồn" in norm(n)), names[0])
        other = next((n for n in names if n != pw and not n.isdigit()), None)
        ex = f'\nVí dụ: "tắt {say_device(d)}" -> press_button(device="{d["name"]}", button="{pw}")'
        if other:
            ex += (f'\n"{other.lower()} {say_device(d)} 2 lần" -> '
                   f'press_button(device="{d["name"]}", button="{other}", times=2)')
    block = ("\nThiết bị đã học remote (gọi press_button, button là tên nút trong danh sách):\n"
             + summary_for_llm(devices) + ex)
    return SYSTEM.format(status=describe_state(ac, room), other="chưa có trong danh sách", devices=block)


def ac_line(d: dict) -> str:
    s = d.get("state") or {}
    if s.get("power"):
        return (f"{d['name']} đang bật, {MODE_VI.get(s['mode'], s['mode'])} {s['temp']}°C, "
                f"quạt {FAN_VI.get(s['fan'], s['fan'])}" + (", đảo gió" if s.get("swing") else ""))
    return f"{d['name']} đang tắt"


def remotes_for_chat(devices: list[dict]) -> str:
    acs = [d for d in devices if d.get("ac")]
    devices = [d for d in devices if not d.get("ac")]
    out = ""
    if acs:
        out = (f" Ngoài máy lạnh chính, tui còn điều khiển đầy đủ được {len(acs)} điều hòa khác (trạng thái theo "
               "lệnh tui gửi gần nhất, ai bấm remote thật thì tui không biết): " + "; ".join(map(ac_line, acs)) + ".")
        if not devices:
            return out
    return out + _remotes_for_chat(devices)


def _remotes_for_chat(devices: list[dict]) -> str:
    if not devices:
        return (" Việc khác như TV, nhạc, đèn thì nói là tui chưa làm được; thiết bị nào dùng remote "
                "hồng ngoại thì bạn dạy tui trong mục Remote của app là tui bấm được.")
    lst = "; ".join(line[2:] for line in summary_for_llm(devices, limit=8).splitlines())
    return (f" Tui còn bấm được nút remote đã học của: {lst}. Remote hồng ngoại chỉ gửi lệnh một chiều nên tui "
            "không biết các thiết bị này đang bật hay tắt. Thiết bị hay nút chưa học thì bạn dạy tui trong "
            "mục Remote của app.")


class Agent:
    def __init__(self, llm: LlamaServer, esp: Esp32, remotes: RemoteStore | None = None,
                 irtool: IrTool | None = None):
        self.llm = llm
        self.esp = esp
        self.remotes = remotes
        self.irtool = irtool
        self.timers = None              # timers.Timers, app.py gan vao
        self._ask = None                # vua hoi "hẹn lúc mấy giờ?": (het han, hanh dong, dieu hoa)
        self._small_talk = False
        self._lock = asyncio.Lock()
        self._text = ""
        self.history: collections.deque = collections.deque(maxlen=6)   # (cau nguoi dung, cau tra loi)

    async def _snapshot(self, max_age: float = 0.0):
        """Doc trang thai may lanh + cam bien; dung lai ban vua doc neu chua qua max_age giay."""
        if max_age and time.monotonic() - getattr(self, "_snap_t", 0) < max_age:
            return self._snap
        ac = room = None
        try:
            ac = await self.esp.state()
            room = await self.esp.sensor()
        except Esp32Error:
            pass
        self._snap, self._snap_t = (ac, room), time.monotonic()
        return ac, room

    # ---------------- Tools ----------------
    async def tool_set_air_conditioner(self, args: dict) -> dict:
        dev_ref = args.get("device")
        args = {k: v for k, v in args.items() if v not in (None, "") and k != "device"}
        if "power" in args:
            args["power"] = _bool(args["power"])
        if "swing" in args:
            args["swing"] = _bool(args["swing"])
        args = ground_ac_args(self._text, args)
        if dev_ref:
            dev = self.ac_device(dev_ref)
            if not dev:
                return {"ok": False, "error": "tui chưa nhận diện được điều hòa này"}
            return await self.set_other_ac(dev, args)
        if not self._to_main():               # khong noi ten may nao: may mac dinh chon tren web
            return await self.set_other_ac(self.active_device(), args)
        cur = await self.esp.state()
        power = args.get("power")
        mode = str(args["mode"]).lower() if args.get("mode") else None
        fan = str(args["fan"]).lower() if args.get("fan") else None
        if mode and mode not in MODES:
            return {"ok": False, "error": f"chế độ không hợp lệ: {mode}"}
        if fan and fan not in FANS:
            return {"ok": False, "error": f"mức quạt không hợp lệ: {fan}"}
        temp = None
        if args.get("temperature") not in (None, ""):
            temp = int(args["temperature"])
        elif args.get("temperature_change") not in (None, "", 0):
            temp = int(cur["temp"]) + int(args["temperature_change"])
        clamped = temp is not None and not 16 <= temp <= 30
        if temp is not None:
            temp = max(16, min(30, temp))
        swing = args.get("swing")

        if power is None and mode is None and temp is None and fan is None and swing is None:
            return {"ok": True, "note": "không có gì cần đổi", "state": cur, "before": cur, "asked": args}
        act = None
        if power is True and not cur["power"]:
            act = "on"
        elif power is False:
            if not cur["power"]:
                return {"ok": True, "note": "máy lạnh vốn đã tắt", "state": cur, "before": cur}
            act = "off"
        res = await self.esp.set(mode=mode, temp=temp, fan=fan, swing=swing, act=act)
        out = {"ok": True, "state": res.get("state"), "before": cur, "note": res.get("msg", ""), "asked": args}
        if clamped:
            out["note"] += " (máy chỉ chỉnh được 16-30°C)"
        return out

    active_ac = "main"                  # dieu hoa mac dinh, chon tren web; app.py luu xuong file

    def active_device(self) -> dict | None:
        """Dieu hoa khac dang duoc chon lam mac dinh (None = may lanh chinh / da bi xoa)."""
        if self.active_ac == "main":
            return None
        return next((d for d in self.devices() if d.get("ac") and d["id"] == self.active_ac), None)

    def _to_main(self) -> bool:
        return self.active_device() is None or bool(MAIN_NAMED.search(self._text or ""))

    def ac_device(self, ref) -> dict | None:
        acs = [d for d in self.devices() if d.get("ac")]
        return next((d for d in acs if d["id"] == ref), None) or find_device(acs, ref)

    async def set_other_ac(self, dev: dict, args: dict) -> dict:
        """Dieu hoa khac da nhan dien giao thuc: tinh trang thai moi -> irtool tao day xung -> ESP32 phat.
        Trang thai chi la theo lenh minh gui, nen bat/tat noi ro thi luon gui (khong tin 'von da tat')."""
        cur = dict(dev.get("state") or {"power": False, "mode": "cool", "temp": 25, "fan": "auto", "swing": False})
        base = {"device": dev["name"], "say": say_device(dev), "before": cur, "asked": args, "other": True}
        args = dict(args)
        for k in ("mode", "fan"):
            if args.get(k):
                args[k] = str(args[k]).lower()
        if args.get("mode") and args["mode"] not in MODES:
            return {"ok": False, "error": f"chế độ không hợp lệ: {args['mode']}", **base}
        if args.get("fan") and args["fan"] not in FANS:
            return {"ok": False, "error": f"mức quạt không hợp lệ: {args['fan']}", **base}
        new, clamped = apply_change(cur, args)
        note = " (máy chỉ chỉnh được 16-30°C)" if clamped else ""
        if args.get("power") is None and new == cur:
            return {"ok": True, "note": "không có gì cần đổi", "state": cur, **base}
        if args.get("power") is None and not cur["power"]:
            self.remotes.set_ac_state(dev["id"], new)       # may dang tat: chi luu, bat len moi chay nhu vay
            self._timers_follow(dev["id"])
            return {"ok": True, "note": "đang tắt, chỉ lưu cài đặt" + note, "state": new, **base}
        if not self.irtool:
            return {"ok": False, "error": "server chưa có irtool để tạo lệnh điều hòa", **base}
        enc = await asyncio.to_thread(self.irtool.encode, dev["ac"], new, cur)
        if not enc.get("ok"):
            return {"ok": False, "error": enc.get("msg") or "không tạo được lệnh", **base}
        await self.esp.send_raw(split_raw(enc["raw"]), enc.get("khz", 38))
        self.remotes.set_ac_state(dev["id"], new)
        self._timers_follow(dev["id"])
        return {"ok": True, "state": new, "note": note, "sent": True, **base}

    # ---------------- Hen gio ----------------
    def _timers_follow(self, dev_id: str):
        """Ma hen gio nam tren ESP32 chua ca nhiet do/che do: doi cai dat thi nap lai."""
        if self.timers:
            self._bg = asyncio.create_task(self.timers.refresh_payload(dev_id))

    async def encode_power(self, target: str, power: bool) -> tuple[list[int], int]:
        """Day xung bat/tat dieu hoa khac de ESP32 giu san cho hen gio."""
        d = self.remotes.get(target)
        if not d or not d.get("ac") or not self.irtool:
            raise ValueError("không có điều hòa này")
        st = dict(d.get("state") or {"mode": "cool", "temp": 25, "fan": "auto", "swing": False})
        enc = await asyncio.to_thread(self.irtool.encode, d["ac"], {**st, "power": power}, {**st, "power": not power})
        if not enc.get("ok"):
            raise ValueError(enc.get("msg") or "không tạo được lệnh")
        return enc["raw"], enc.get("khz", 38)

    async def fire_power(self, target: str, power: bool):
        if target == MAIN:
            await self.esp.set(act="on" if power else "off")
            return
        d = self.remotes.get(target)
        res = await self.set_other_ac(d, {"power": power}) if d else {"ok": False}
        if not res.get("ok"):
            raise ValueError(res.get("error") or "không làm được")

    def _say_target(self, target: str) -> str:
        d = self.remotes.get(target) if self.remotes and target != MAIN else None
        return say_device(d) if d else "máy lạnh"

    def _hold_note(self, items: list[dict]) -> str:
        if all(i.get("boot") is not None for i in items):
            return ""
        if self.timers.device == "old":
            return " Mạch chưa có bản tự giữ giờ, nên tới lúc đó máy tính phải còn bật nha."
        return " Tui chưa gửi được xuống mạch ESP32, lát nối lại được tui gửi tiếp nha."

    async def _timer_turn(self, text: str, text_ac: str, ac_dev: dict | None, devices: list[dict], t0: float):
        """Cau hen gio: lam bang luat, khong qua LLM. Khong phai cau hen gio -> None."""
        ask, self._ask = self._ask, None
        self._small_talk = False
        p = parse_timer(text_ac)
        if ask and time.monotonic() < ask[0] and (not p or p["kind"] in ("maybe_unsupported",)):
            whens = find_whens(text_ac, datetime.now())      # tra loi "30 phút" cho cau hoi "hẹn lúc mấy giờ?"
            if whens and not QUESTION_RE.search(text_ac):
                p = {"kind": "set", "timers": [(ask[1], whens[0].at)], "now_text": ""}
                ac_dev = ac_dev or ask[2]
        if not p:
            return None
        kind, actions, pre = p["kind"], [], None
        AC = re.compile(r"máy lạnh|điều h(?:òa|oà)")
        named = [d for d in mentioned(norm(text), devices) if d["kind"] == "ac" or not AC.search(text_ac)]
        if kind == "maybe_unsupported":
            if not named and not ground_ac_args(text_ac, {}) and not AC_WORDS.search(text_ac):
                self._small_talk = True                      # "2 tiếng nữa tui đi ngủ": tro chuyen, khong phai lenh
                return None
            kind = "unsupported"
        if named and kind in ("set", "ask") and not ac_dev:
            kind = "unsupported"
        target = ac_dev["id"] if ac_dev else MAIN
        say = self._say_target(target)
        if kind == "unsupported":
            reply = ("Tui mới hẹn giờ bật hoặc tắt được cho điều hòa thôi, việc khác thì chưa nha."
                     if not (named and named[0]["kind"] == "ac") else
                     f"{say_device(named[0]).capitalize()} tui mới học từng nút nên chưa hẹn giờ được, bạn bấm Nhận dạng "
                     "cho nó trong mục Remote nha.")
        elif kind == "toolong":
            reply = "Tui chỉ hẹn được trong vòng 24 tiếng thôi nha."
        elif kind == "can":
            reply = "Được chứ, bạn nói kiểu “30 phút nữa tắt máy lạnh” hay “11 giờ đêm tắt máy lạnh” là tui hẹn."
        elif kind == "ask":
            self._ask = (time.monotonic() + ASK_TTL, p["action"], ac_dev)
            reply = f"Bạn muốn {'bật' if p['action'] == 'on' else 'tắt'} {say} sau bao lâu, hay lúc mấy giờ?"
        elif kind == "list":
            await self.timers.sync()
            lst = [i for i in self.timers.public() if not ac_dev or i["target"] == target]
            reply = ("Đang hẹn: " + "; ".join(
                f"{say_time(datetime.fromtimestamp(i['at']))} {'bật' if i['action'] == 'on' else 'tắt'} "
                f"{self._say_target(i['target'])}, còn {say_left(i['left'])}" for i in lst) + "."
                if lst else "Chưa có hẹn giờ nào hết nha.")
        elif kind == "cancel":
            await self.timers.sync()
            gone = await self.timers.cancel(lambda i: (not ac_dev or i["target"] == target)
                                            and p["action"] in (None, i["action"]))
            actions.append({"tool": "timer", "args": {"cancel": len(gone)}, "result": {"ok": True}})
            reply = f"{op()} hủy hẹn giờ {random.choice(OK_END)}." if gone else "Có hẹn giờ nào đâu mà hủy nè."
            if self.timers.still_on_device(gone):
                reply = ("Tui chưa báo hủy được cho mạch ESP32 vì đang mất kết nối, nối lại là tui hủy liền. "
                         "Nếu tới giờ mà chưa nối được thì nó vẫn chạy đó.")
        else:
            if p["now_text"]:                                # "bật máy lạnh 26 độ 2 tiếng rồi tắt": lam phan bat truoc
                pre = await self._run(p["now_text"], force_dev=ac_dev or {})
                actions += pre["actions"]
                self.history.pop()
            items = []
            for act, at in p["timers"]:
                it, _ = await self.timers.add(target, act, at.timestamp())
                items.append(it)
                actions.append({"tool": "timer", "args": {"target": target, "action": act, "at": at.strftime("%H:%M")},
                                "result": {"ok": True}})
            parts = [f"{say_time(at)} {'bật' if act == 'on' else 'tắt'}" for act, at in p["timers"]]
            left = p["timers"][0][1].timestamp() - time.time()
            reply = (f"{op()} hẹn {', '.join(parts)} {say} {random.choice(OK_END)}, còn {say_left(left)} nữa."
                     + self._hold_note(items))
            if pre:
                reply = f"{pre['reply']} {reply}"
        self.history.append((text, reply))
        return {"text_norm": text, "reply": reply, "actions": actions, "state": pre["state"] if pre else None,
                "timings": {"total_ms": round((time.perf_counter() - t0) * 1000)}}

    @staticmethod
    def _ac_target(text: str, acs: list[dict]):
        """Cau nhac ten 1 dieu hoa khac -> (thiet bi, cau da thay ten bang "máy lạnh") de LLM va luat
        may lanh hieu nhu binh thuong; khong thi (None, cau goc)."""
        if not acs:
            return None, text
        t = norm(text)
        named = mentioned(t, acs)
        phrases = {d["id"]: device_phrases(d) for d in named}
        if not named and AC_WORDS.search(t):           # "phòng ngủ nóng quá": phan rieng cua ten "Điều hòa phòng ngủ"
            for d in acs:
                n = norm(d["name"])
                rest = next((n[len(w) + 1:] for w in AC_GENERIC_N if n.startswith(w + " ")), None)
                if rest and len(rest) >= 4 and has(t, rest):
                    named.append(d)
                    phrases[d["id"]] = {rest}
        if len(named) != 1:
            return None, text
        d = named[0]
        p = max((p for p in phrases[d["id"]] if has(t, p)), key=len)
        # Ten day du -> "máy lạnh" ("tắt điều hòa phòng ngủ" -> "tắt máy lạnh"); chi ten phong -> bo di
        # ("phòng ngủ lạnh quá" -> "lạnh quá", khong thanh "máy lạnh lạnh quá" lam model hieu nguoc).
        sub = "máy lạnh" if p in device_phrases(d) else " "
        rx = re.compile(r"(?<!\w)" + re.escape(p) + r"(?!\w)")
        out = rx.sub(sub, text, count=1)
        if out == text:                                  # cau goc viet "hoà"/co dau cau: thay tren ban chuan hoa
            out = rx.sub(sub, t, count=1) + ("?" if text.rstrip().endswith("?") else "")
        return d, " ".join(out.split())

    @staticmethod
    def _other_ac_status(d: dict) -> str:
        s = d.get("state") or {}
        if s.get("power"):
            st = (f"đang bật, {MODE_VI.get(s['mode'], s['mode'])} {s['temp']}°C, quạt {FAN_VI.get(s['fan'], s['fan'])}"
                  + (", đảo gió" if s.get("swing") else ""))
        else:
            st = "đang tắt"
        return f"Theo lệnh tui gửi gần nhất thì {say_device(d)} {st}."

    async def tool_get_home_status(self, args: dict) -> dict:
        ac, room = await self._snapshot(max_age=5.0)   # vua doc o dau luot, khong hoi ESP32 lan nua
        return {"ac": ac, "room": room if room and room.get("ok") else None}

    async def tool_press_button(self, args: dict) -> dict:
        devices = self.remotes.devices() if self.remotes else []
        dev = find_device(devices, args.get("device"))
        if not dev:
            return {"ok": False, "error": "tui chưa học remote của thiết bị này"}
        names = args.get("buttons") or [args.get("button")]
        btns = [find_button(dev, n) for n in names]
        if not btns or not all(btns):
            return {"ok": False, "error": "tui chưa học nút này"}
        times = max(1, min(10, int(args.get("times") or 1)))
        for i, b in enumerate(btns):
            if i:
                await asyncio.sleep(0.3)            # bam tung so cua kenh, cach nhau nhu nguoi bam
            await self.esp.send_code(b["code"], times)
        return {"ok": True, "device": dev["name"], "say": say_device(dev), "buttons": [b["name"] for b in btns],
                "keys": [b.get("key") for b in btns], "times": times, "channel": args.get("channel")}

    def devices(self) -> list[dict]:
        return self.remotes.devices() if self.remotes else []

    async def execute(self, name: str, args: dict) -> dict:
        fn = getattr(self, "tool_" + name, None)
        if not fn:
            return {"ok": False, "error": f"không có công cụ {name}"}
        try:
            return await fn(args or {})
        except Esp32Error as e:
            return {"ok": False, "error": str(e)}
        except (ValueError, TypeError, KeyError) as e:
            return {"ok": False, "error": f"tham số sai: {e}"}

    # ---------------- Vong lap hoi thoai ----------------
    async def warmup(self):
        """Chay thu 1 luot luc khoi dong (lan dau llama.cpp/Vulkan cham ~6 s)."""
        devices = [d for d in self.devices() if not d.get("ac")]
        await self.llm.chat([{"role": "system", "content": system_prompt(None, None, devices)},
                             {"role": "user", "content": "xin chào"}],
                            tools=TOOLS + ([press_tool(devices)] if devices else []), max_tokens=8)
        await self.llm.chat([{"role": "system", "content": SYSTEM_CHAT.format(
            now=now_text(), status=describe_state(None, None), facts="", remotes=remotes_for_chat(devices))},
            {"role": "user", "content": "xin chào"}], max_tokens=8)

    async def run(self, text: str) -> dict:
        async with self._lock:          # self._text dung chung: chay lan luot (LLM cung chi 1 luong)
            return await self._run(text)

    async def _run(self, text: str, force_dev: dict | None = None) -> dict:
        t0 = time.perf_counter()
        timings = {}
        text = normalize_numbers(fix_asr(" ".join(unicodedata.normalize("NFC", text).lower().split())))
        all_devices = self.devices()
        devices = [d for d in all_devices if not d.get("ac")]        # thiet bi bam nut da hoc
        # "tắt điều hòa phòng ngủ" -> LLM va luat may lanh thay "tắt máy lạnh", lenh gui sang dieu hoa do
        acs = [d for d in all_devices if d.get("ac")]
        ac_dev, text_ac = self._ac_target(text, acs)
        if not ac_dev and force_dev is None and AC_GENERIC.search(text) and not MAIN_NAMED.search(text):
            ac_dev = self.active_device()          # "tắt điều hòa" -> dieu hoa mac dinh chon tren web
        if force_dev is None and VERB_UNSURE.search(text) and not re.search(r"\d", text):
            nm = say_device(ac_dev) if ac_dev else "máy lạnh"
            return {"reply": f"Tui nghe chưa rõ, bạn muốn bật hay tắt {nm}?", "actions": [],
                    "timings": {"total_ms": round((time.perf_counter() - t0) * 1000)}}
        if force_dev is not None:                  # phan "lam ngay" cua cau hen gio: da biet may nao
            ac_dev, text_ac = force_dev or None, text
        elif self.timers:
            res = await self._timer_turn(text, text_ac, ac_dev, devices, t0)
            if res:
                return res
        self._text = text_ac
        ac, room = await self._snapshot()
        timings["esp32_ms"] = round((time.perf_counter() - t0) * 1000)
        messages = [
            {"role": "system", "content": system_prompt(ac, room, devices)},
            {"role": "user", "content": text_ac},
        ]
        actions = []
        # 1 luot LLM: chon tool (hoac tra loi chuyen phiem). Cau tra loi sau tool do server
        # tu soan tu trang thai that -> nhanh (khong goi LLM lan 2) va khong bia.
        t = time.perf_counter()
        tools = TOOLS + ([press_tool(devices)] if devices else [])
        resp = await self.llm.chat(messages, tools=tools, max_tokens=80)   # loi goi tool < 60 token
        timings["llm_ms"] = round((time.perf_counter() - t) * 1000)
        msg = resp["choices"][0]["message"]
        content = msg.get("content") or ""
        calls = [{"id": c.get("id") or "call_" + uuid.uuid4().hex[:8],
                  "name": c["function"]["name"],
                  "args": json.loads(c["function"].get("arguments") or "{}")
                  if isinstance(c["function"].get("arguments"), str) else (c["function"].get("arguments") or {})}
                 for c in (msg.get("tool_calls") or [])]
        calls = calls or parse_xml_calls(content) or parse_py_calls(content)
        # Thiet bi hoc remote (TV, quat, den...): luat theo ten thiet bi / ten nut trong cau truoc,
        # loi goi press_button cua model chi la du phong va phai khop cau noi.
        press_calls = [c for c in calls if c["name"] == "press_button"]
        calls = [c for c in calls if c["name"] != "press_button"]
        press = missing = None
        info_q = INFO_Q.search(text)
        if devices and not ac_dev and not PRESS_Q.search(text) and not info_q:
            rc = match_command(text, devices)
            if rc and rc["buttons"]:
                press = rc
            elif rc:
                missing = rc
            elif press_calls:
                press = ground_press(text, press_calls[-1]["args"], devices)
        other = press or missing
        if other and (other["device"]["kind"] == "ac" or not AC_WORDS.search(text)):
            # "tăng âm lượng tivi" ma model goi them set_air_conditioner(temperature_change=1): bo
            calls = [c for c in calls if c["name"] != "set_air_conditioner"]
        # Luat chac chan cho may lanh: "bat/mo may lanh" ma model quen goi tool.
        if STATE_Q.search(text_ac) or info_q or self._small_talk:
            calls = [c for c in calls if c["name"] != "set_air_conditioner"]
        elif not calls and not other and ground_ac_args(text_ac, {}) and not QUESTION_RE.search(text_ac):
            calls = [{"id": "call_rule", "name": "set_air_conditioner", "args": {}}]
        if ac_dev:
            calls = [c for c in calls if c["name"] != "get_home_status"]
            for c in calls:
                if c["name"] == "set_air_conditioner":
                    c["args"] = {**(c["args"] or {}), "device": ac_dev["id"]}
        if press:
            pargs = {"device": press["device"]["name"], "buttons": [b["name"] for b in press["buttons"]],
                     "times": press["times"]}
            if press.get("channel"):
                pargs["channel"] = press["channel"]
            calls.append({"id": "call_press", "name": "press_button", "args": pargs})
        seen = set()                                        # model hay goi trung 1 lenh 2 lan
        calls = [c for c in calls if not (k := (c["name"], json.dumps(c["args"], sort_keys=True, ensure_ascii=False)))
                 in seen and not seen.add(k)]
        t = time.perf_counter()
        for c in calls:
            actions.append({"tool": c["name"], "args": c["args"], "result": await self.execute(c["name"], c["args"])})
        if calls:
            timings["tools_ms"] = round((time.perf_counter() - t) * 1000)
        state = None
        for a in reversed(actions):
            if isinstance(a["result"], dict) and a["result"].get("other"):
                continue                                    # trang thai dieu hoa khac khong phai cua may lanh chinh
            st = a["result"].get("state") if isinstance(a["result"], dict) else None
            if st:
                state = st
                break
        # Buoc 2: cau tra loi.
        # - Co dieu khien may lanh: cau mau giong tro chuyen, dung tu trang thai that (model 1.7B
        #   tu dien dat lai hay bia, vd. "lanh qua" -> "em tat lam lanh").
        # - Chao hoi / hoi trang thai / do am / gio / viec chua lam duoc: LLM tra loi tu nhien.
        if missing or any(a["tool"] in ("set_air_conditioner", "press_button") for a in actions):
            reply = self._compose_reply(actions, missing)
        elif ac_dev and (STATE_Q.search(text_ac) or QUESTION_RE.search(text_ac)):
            reply = self._other_ac_status(self.ac_device(ac_dev["id"]) or ac_dev)
        elif self._small_talk and LEAVING.search(text):
            reply = "Ok bạn. Muốn tui hẹn giờ tắt máy lạnh thì nói kiểu “2 tiếng nữa tắt máy lạnh” nha."
        else:
            t = time.perf_counter()
            reply = await self._chat_reply(text, state or ac, room, all_devices)
            timings["chat_ms"] = round((time.perf_counter() - t) * 1000)
        self.history.append((text, reply))
        timings["total_ms"] = round((time.perf_counter() - t0) * 1000)
        return {"text_norm": text, "reply": reply, "actions": actions, "state": state or ac, "timings": timings}

    async def _chat_reply(self, text: str, ac: dict | None, room: dict | None, devices: list | None = None) -> str:
        status = describe_state(ac, room).replace("đang BẬT", "đang bật (đang chạy)").replace(
            "đang TẮT", "đang tắt (không chạy)")
        now = now_text()
        messages = [{"role": "system", "content": SYSTEM_CHAT.format(
            now=now, status=status, facts="", remotes=remotes_for_chat(devices or []))}]
        for u, a in list(self.history)[-3:]:
            messages += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
        messages.append({"role": "user", "content": text})
        try:
            resp = await self.llm.chat(messages, max_tokens=90)
            reply = clean_reply(resp["choices"][0]["message"].get("content") or "")
        except Exception:
            reply = ""
        sents = []
        for s in SENT_RE.findall(reply):
            s = s.strip()
            if s and s not in sents:      # model nho hay lap lai nguyen cau
                sents.append(s)
        reply = casual(" ".join(sents[:2]) or reply)   # toi da 2 cau; xung "tui"
        # Chan bia so: moi con so phai co trong trang thai / cau hoi / gio.
        allowed = set(NUM_RE.findall(status + " " + text + " " + now))
        if not reply or FAKE_CALL_RE.search(reply) or any(n not in allowed for n in NUM_RE.findall(reply)):
            reply = self._status_reply({"ac": ac, "room": room}) if ac or room else "Bạn nói lại giúp tui nha."
        return reply

    def reset(self):
        self.history.clear()

    def _compose_reply(self, actions: list, missing: dict | None = None) -> str:
        parts = []
        ac_results = [a["result"] for a in actions if a["tool"] == "set_air_conditioner"]
        if ac_results:
            parts.append(self._ac_reply(ac_results))
        for a in actions:
            if a["tool"] == "get_home_status":
                parts.append(self._status_reply(a["result"]))
            elif a["tool"] == "press_button":
                parts.append(self._press_reply(a["result"]))
            elif a["tool"] not in ("set_air_conditioner",):
                r = a["result"]
                parts.append("Xong." if r.get("ok", True) else "Không làm được: " + str(r.get("error")))
        if missing:
            d = missing["device"]
            parts.append(f"Tui chưa học nút {missing['wanted']} của {say_device(d)}. Bạn mở mục Remote trong app, "
                         f"chọn {d['name']} rồi bấm Học nút để dạy tui nha.")
        return " ".join(parts)

    @staticmethod
    def _press_reply(r: dict) -> str:
        if not r.get("ok"):
            return f"Tui chưa bấm được: {r.get('error', 'lỗi không rõ')}."
        end, dev, n = random.choice(OK_END), r["say"], r["times"]
        if r.get("channel"):
            return f"{op()} chuyển {dev} sang kênh {r['channel']} {end}."
        key, name = r["keys"][0], r["buttons"][0]
        nm = norm(name)
        if key == "on" or nm == "bật":
            return f"{op()} bật {dev} {end}."
        if key == "off" or nm == "tắt":
            return f"{op()} tắt {dev} {end}."
        if key == "power" or "nguồn" in nm:
            return f"{op()} bấm nút nguồn {dev} {end}."
        if key in PRESS_SAY:
            unit = "nấc" if key in STEP_KEYS else "lần"
            return f"{op()} {PRESS_SAY[key]} {dev}{f' {n} {unit}' if n > 1 else ''} {end}."
        return f"{op()} bấm nút {name} trên {dev}{f' {n} lần' if n > 1 else ''} {end}."

    @staticmethod
    def _status_reply(r: dict) -> str:
        ac, room = r.get("ac"), r.get("room")
        if not ac and not room:
            return "Tui chưa lấy được thông tin, mạch ESP32 đang mất kết nối."
        out = []
        if room and room.get("ok", True):
            out.append(f"Trong phòng đang {room['t']:.0f}°C, độ ẩm {room['h']:.0f}%.")
        if ac:
            out.append(f"Máy lạnh đang bật, {MODE_VI.get(ac['mode'], ac['mode'])} {ac['temp']}°C."
                       if ac.get("power") else "Máy lạnh đang tắt.")
        return " ".join(out)

    @staticmethod
    def _ac_reply(results: list) -> str:
        bad = [r for r in results if not r.get("ok")]
        if bad:
            return "Tui chưa làm được: " + str(bad[-1].get("error", "lỗi không rõ"))
        b = results[0].get("before") or {}
        s = results[-1].get("state") or {}
        if not s:
            return "Xong rồi nha."
        r = results[-1]
        other = bool(r.get("other"))                    # dieu hoa khac: goi ten, va lenh bat/tat luon duoc gui
        nm = r.get("say") or "máy lạnh"
        Nm = nm[:1].upper() + nm[1:]
        asked0 = r.get("asked") or {}
        end = random.choice(OK_END)
        changes = []
        if s.get("temp") != b.get("temp"):
            if b.get("temp") and b.get("power") and s.get("power"):
                changes.append(f"{'giảm xuống' if s['temp'] < b['temp'] else 'tăng lên'} {s['temp']}°C")
            else:
                changes.append(f"để {s['temp']}°C")
        if s.get("mode") != b.get("mode"):
            changes.append(f"chuyển sang {MODE_VI.get(s['mode'], s['mode'])}")
        if s.get("fan") != b.get("fan"):
            changes.append(f"chỉnh quạt {FAN_VI.get(s['fan'], s['fan'])}")
        if bool(s.get("swing")) != bool(b.get("swing")):
            changes.append("bật đảo gió" if s.get("swing") else "tắt đảo gió")
        extra = " Máy chỉ chỉnh được từ 16 đến 30°C thôi nha." if any(
            "16-30" in r.get("note", "") for r in results) else ""
        desc = (f"{MODE_VI.get(s['mode'], s['mode'])} {s['temp']}°C, quạt {FAN_VI.get(s['fan'], s['fan'])}"
                + (", đảo gió" if s.get("swing") else ""))
        if not s.get("power") and (b.get("power") or (other and asked0.get("power") is False)):
            return f"{op()} tắt {nm} {end}."
        if not s.get("power"):
            if changes:
                known = " (theo lệnh tui gửi gần nhất)" if other else ""
                return (f"{Nm} đang tắt{known} nên tui lưu sẵn {', '.join(changes)}, "
                        f"khi nào bạn bật là chạy như vậy.")
            return f"{Nm} đang tắt sẵn rồi nha."
        if not b.get("power") or (other and asked0.get("power") is True and not changes):
            return f"{op()} bật {nm} {end}, đang {desc}." + extra
        if not changes:
            # Dieu duoc yeu cau da dung san: noi ro dieu do (vd. "đang đảo gió sẵn rồi"), khong chi doc trang thai.
            asked = results[-1].get("asked") or {}
            same = []
            if asked.get("power") is True:
                same.append("bật")
            if asked.get("mode"):
                same.append(MODE_VI.get(s["mode"], s["mode"]))
            if asked.get("temperature") is not None or asked.get("temperature_change"):
                same.append(f"{s['temp']}°C")
            if asked.get("fan"):
                same.append(f"quạt {FAN_VI.get(s['fan'], s['fan'])}")
            if asked.get("swing") is not None:
                same.append("đảo gió" if s.get("swing") else "không đảo gió")
            if same == ["bật"]:                    # hay gap: ASR nghe "tắt" thanh "bật"
                return f"{Nm} đang bật sẵn rồi nha. Muốn tắt thì bạn nói “tắt {nm}” nha." + extra
            if same:
                return f"{Nm} đang {', '.join(same)} sẵn rồi nha." + extra
            return f"{Nm} vẫn đang {desc} nha." + extra
        who = f" cho {nm}" if other else ""            # "Ok, tui cho điều hòa phòng ngủ giảm xuống 25°C rồi nha"
        return f"{op()}{who} {', '.join(changes)} {end}." + extra

    @staticmethod
    def _fallback_reply(actions: list) -> str:
        last = actions[-1]["result"]
        if not last.get("ok"):
            return "Không làm được: " + str(last.get("error", "lỗi không rõ"))
        st = last.get("state") or {}
        if st and not st.get("power"):
            return "Máy lạnh đang tắt."
        if st:
            return (f"Xong, máy lạnh đang {MODE_VI.get(st['mode'], st['mode'])} {st['temp']}°C, "
                    f"quạt {FAN_VI.get(st['fan'], st['fan'])}.")
        return "Xong."

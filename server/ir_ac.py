"""Dieu khien DAY DU dieu hoa khac (Daikin, Panasonic, LG, Gree, Midea...) khong can nap them gi vao ESP32.

Thu vien IRremoteESP8266 duoc build thanh tools/irtool/irtool.exe chay tren PC (che do UNIT_TEST):
  - luc hoc: ESP32 bat 1 lan bam bat ky tren remote that -> irtool nhan ra giao thuc, model, trang thai
  - luc dieu khien: irtool tao day xung cho trang thai moi (moi to hop bat/tat, che do, nhiet do,
    quat, dao gio) -> ESP32 phat day xung tho qua /send (khong can thu vien IRac tren ESP32).
Remote dieu hoa gui ca trang thai moi lan bam, nen phat 1 lenh la dieu hoa ve dung trang thai do.
Server chi biet trang thai theo lenh minh gui (ai bam remote that thi khong biet).
"""
import json
import logging
import os
import subprocess
import threading
from pathlib import Path

log = logging.getLogger("ir_ac")

IRTOOL = Path(__file__).resolve().parent.parent / "tools" / "irtool" / "irtool.exe"
MODES = ["cool", "heat", "dry", "fan", "auto"]
FAN_TO_STD = {"auto": "auto", "low": "low", "normal": "medium", "high": "high"}
STD_TO_FAN = {"auto": "auto", "min": "low", "low": "low", "medium": "normal", "mediumhigh": "high",
              "high": "high", "max": "high"}
# Cai dat phu giu nguyen nhu luc hoc (den man hinh, tieng bip, dao gio ngang...).
KEEP = ("swingh", "quiet", "turbo", "econo", "light", "filter", "clean", "beep", "celsius")
MAX_RAW = 1000          # ESP32 nhan toi da 1024 nhip moi lan /send


class IrTool:
    """irtool.exe chay nen; moi lenh 1 dong, tra 1 dong JSON (~1 ms)."""

    def __init__(self, exe: Path = IRTOOL):
        self.exe = Path(exe)
        self._p = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        return self.exe.exists()

    def _start(self):
        self._p = subprocess.Popen([str(self.exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def close(self):
        p, self._p = self._p, None
        if p and p.poll() is None:
            try:
                p.stdin.write("quit\n")
                p.stdin.flush()
                p.wait(1)
            except (OSError, subprocess.TimeoutExpired):
                p.kill()

    def call(self, line: str) -> dict:
        if not self.available():
            return {"ok": False, "msg": "Chưa build tools/irtool/irtool.exe"}
        with self._lock:
            for _ in range(2):
                try:
                    if not self._p or self._p.poll() is not None:
                        self._start()
                    self._p.stdin.write(line + "\n")
                    self._p.stdin.flush()
                    out = self._p.stdout.readline()
                    if out:
                        return json.loads(out)
                except (OSError, ValueError) as e:
                    log.warning("irtool loi: %s", e)
                if self._p:
                    self._p.kill()
                self._p = None
            return {"ok": False, "msg": "irtool không chạy được"}

    def protocols(self) -> list[str]:
        return self.call("protocols").get("protocols", [])

    def decode(self, raw: list[int]) -> dict:
        return self.call("decode " + ",".join(str(int(x)) for x in raw))

    def decode_capture(self, r: dict) -> dict:
        """Ket qua /learn/result cua ESP32 -> giao thuc + trang thai dieu hoa (neu thu vien biet)."""
        proto = r.get("proto") or "UNKNOWN"
        d = {"ok": False}
        if proto != "UNKNOWN" and (r.get("state") or r.get("value")):
            kind = f"hex={r['state']}" if r.get("state") else f"value={r['value']}"
            d = self.call(f"state proto={proto} bits={int(r.get('bits') or 0)} {kind}")
        if not d.get("ok") and r.get("raw"):
            d = self.decode(r["raw"])
        return d

    def encode(self, cfg: dict, state: dict, prev: dict | None = None) -> dict:
        args = [f"proto={cfg['proto']}", f"model={cfg.get('model', -1)}", *_kv(cfg, state)]
        if prev:
            args += ["p." + a for a in _kv(cfg, prev)]
        return self.call("encode " + " ".join(args))


def _kv(cfg: dict, s: dict) -> list[str]:
    extra = cfg.get("extra") or {}
    out = [f"power={int(bool(s['power']))}", f"mode={s['mode']}", f"temp={s['temp']}",
           f"fan={FAN_TO_STD.get(s['fan'], 'auto')}",
           f"swingv={'auto' if s.get('swing') else extra.get('swingv_off', 'off')}"]
    for k in KEEP:
        if k in extra:
            v = extra[k]
            out.append(f"{k}={int(v) if isinstance(v, bool) else v}")
    return out


def swing_off_value(tool: IrTool, cfg: dict) -> str:
    """Vi tri cua gio khi "tat dao gio": giao thuc co trang thai tat thi "off"; giao thuc chi co vi tri co dinh
    (vd. Panasonic, thu vien doi "off" thanh "auto") thi lay vi tri giua."""
    st = {"power": True, "mode": "cool", "temp": 25, "fan": "auto", "swing": False}
    for v in ("off", "middle", "highest"):
        e = tool.encode({**cfg, "extra": {**cfg.get("extra", {}), "swingv_off": v}}, st)
        if e.get("ok") and (e.get("check") or {}).get("swingv", "off") != "auto":
            return v
    return "off"


def from_decoded(d: dict, tool: IrTool | None = None) -> tuple[dict, dict]:
    """Ket qua irtool (ac=true) -> (cau hinh luu lai, trang thai theo kieu may lanh chinh)."""
    mode = d.get("mode") if d.get("mode") in MODES else "cool"
    temp = int(round(float(d.get("temp") or 25)))
    if not d.get("celsius", True):
        temp = round((temp - 32) * 5 / 9)
    sv = d.get("swingv") or "off"
    extra = {k: d[k] for k in KEEP if k in d}
    if sv not in ("off", "auto"):
        extra["swingv_off"] = sv                    # cua gio dung yen o vi tri nay khi tat dao gio
    cfg = {"proto": d["proto"], "model": int(d.get("model", -1)), "model_name": d.get("model_name") or "",
           "extra": extra}
    if tool and "swingv_off" not in extra:
        extra["swingv_off"] = swing_off_value(tool, cfg)
    state = {"power": bool(d.get("power")), "mode": mode, "temp": max(16, min(30, temp)),
             "fan": STD_TO_FAN.get(d.get("fan"), "auto"), "swing": sv == "auto"}
    return cfg, state


def describe(cfg: dict) -> str:
    m = cfg.get("model_name") or ""
    show = m and m not in ("-1", "UNKNOWN") and not m.lstrip("-").isdigit()
    return cfg["proto"] + (f" · {m}" if show else "")


def split_raw(raw: list[int]) -> list[list[int]]:
    """Day qua dai cho 1 lan /send: cat o khoang lang giua cac khung (>= 15 ms)."""
    if len(raw) <= MAX_RAW:
        return [raw]
    parts, start = [], 0
    while len(raw) - start > MAX_RAW:
        cut = max((i for i in range(start + 1, start + MAX_RAW, 2) if raw[i] >= 15000), default=None)
        if cut is None:
            raise ValueError("Mã quá dài, mạch không phát được")
        parts.append(raw[start:cut])
        start = cut + 1
    parts.append(raw[start:])
    return parts


def apply_change(cur: dict, args: dict) -> tuple[dict, bool]:
    """args kieu tool set_air_conditioner (power, mode, temperature, temperature_change, fan, swing)
    -> (trang thai moi, co bi kep 16-30 khong). Doi cai dat khi may tat thi chi luu, khong bat may."""
    new = dict(cur)
    if args.get("mode") in MODES:
        new["mode"] = args["mode"]
    if args.get("fan") in FAN_TO_STD:
        new["fan"] = args["fan"]
    if args.get("swing") is not None:
        new["swing"] = bool(args["swing"])
    temp = None
    if args.get("temperature") not in (None, ""):
        temp = int(args["temperature"])
    elif args.get("temperature_change") not in (None, "", 0):
        temp = int(cur["temp"]) + int(args["temperature_change"])
    clamped = temp is not None and not 16 <= temp <= 30
    if temp is not None:
        new["temp"] = max(16, min(30, temp))
    if args.get("power") is not None:
        new["power"] = bool(args["power"])
    return new, clamped

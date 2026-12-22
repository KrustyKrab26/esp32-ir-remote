"""Tao tests/remotes_test.json (Tivi, Quạt đứng, Điều hòa phòng ngủ voi ma gia) cho eval_agent.py.
Chay lai truoc moi lan eval neu da thu hoc nut tren server thu (file bi doi).
Chay: .venv313\\Scripts\\python.exe tests\\make_remotes_test.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from remotes import PRESETS, RemoteStore  # noqa: E402

P = Path(__file__).resolve().parent / "remotes_test.json"


def nec(v: str) -> dict:
    return {"proto": "NEC", "bits": 32, "value": v, "raw": [9000, 4500, 560], "khz": 38}


if P.exists():
    os.remove(P)
s = RemoteStore(P)
tv = s.add_device("Tivi", "tv")
for i, (key, name) in enumerate(PRESETS["tv"]):
    if key in ("power", "vol_up", "vol_down", "mute", "ch_up", "ch_down", "ok", "up", "down", "left", "right", "back", "home") or key.startswith("d"):
        s.set_button(tv["id"], name, key, nec(f"20DF{i:04X}"))
s.set_button(tv["id"], "Netflix", None, nec("20DFAAAA"))
fan = s.add_device("Quạt đứng", "fan")
for i, (key, name) in enumerate(PRESETS["fan"][:3]):
    s.set_button(fan["id"], name, key, nec(f"FF00{i:04X}"))
# Ma ho Kaseikyo bia ra: server phai phat 3 khung lien nhau (esp32.held_frames)
mc = s.add_device("Máy chiếu", "other")
s.set_button(mc["id"], "Nguồn", "power", {"proto": "UNKNOWN", "bits": 56, "khz": 38,
                                          "raw": [3530, 1728] + [464, 413, 464, 1277] * 28 + [464]})
ac2 = s.add_device("Điều hòa phòng ngủ", "ac")
s.set_button(ac2["id"], "Bật", "on", {"proto": "DAIKIN", "bits": 280, "state": "11DA27", "raw": [1], "khz": 38})
s.set_button(ac2["id"], "Tắt", "off", {"proto": "DAIKIN", "bits": 280, "state": "11DA28", "raw": [1], "khz": 38})
# Dieu hoa nhan dien duoc giao thuc (dieu khien day du qua irtool): lay cau hinh nhu khi hoc tu remote that
from ir_ac import IrTool, from_decoded  # noqa: E402
t = IrTool()
enc = t.encode({"proto": "PANASONIC_AC", "model": -1}, {"power": False, "mode": "cool", "temp": 26, "fan": "auto",
                                                         "swing": False})
cfg, st = from_decoded(t.decode(enc["raw"]), t)
st["swing"] = False                   # Panasonic khong co 'tat dao gio' trong ma; bat dau tu cua gio dung yen
t.close()
ac3 = s.add_device("Điều hòa phòng khách", "ac")
s.set_ac(ac3["id"], cfg, st)
print(P, [(d["name"], len(d["buttons"]), d.get("ac", {}).get("proto")) for d in s.devices()])

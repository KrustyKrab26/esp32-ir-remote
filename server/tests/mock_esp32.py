"""ESP32 gia lap (cung API voi ac_remote.ino) de thu server khi chua co board.
Chay: .venv313\\Scripts\\python.exe tests\\mock_esp32.py  -> http://127.0.0.1:8790
Hoc ma: /learn xong 1,2 s sau tu "bat duoc" 1 ma NEC gia (hoac ma dat truoc qua POST /mock/next).
/sent: cac ma da phat (de kiem tra; raw_full = nguyen day xung).
"""
import random
import time
from urllib.parse import parse_qs

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()
S = {"power": False, "mode": "cool", "temp": 26, "fan": "auto", "swing": False}
MODES = ["fan", "heat", "cool", "dry", "auto"]
FANS = ["auto", "high", "low", "normal"]
L = {"seq": 0, "on": False, "t": 0.0, "until": 0.0}
SENT: list[dict] = []
NEXT: dict = {}                 # lan bat ma ke tiep tra ve cai nay (vd. day xung remote Daikin)


@app.get("/state")
def state():
    tick()
    return S


@app.get("/sensor")
def sensor():
    return {"ok": True, "t": 29.0, "h": 62.0, "age": 1}


@app.get("/info")
def info():
    return {"hostname": "mock", "sta": {"state": "connected"}}


@app.get("/ac")
def ac(mode: str | None = None, temp: int | None = None, fan: str | None = None,
       swing: str | None = None, act: str | None = None):
    if mode in MODES:
        S["mode"] = mode
    if fan in FANS:
        S["fan"] = fan
    if temp is not None and 16 <= temp <= 30:
        S["temp"] = temp
    if swing is not None:
        S["swing"] = swing == "1"
    if act == "on":
        S["power"] = True
    if act == "off":
        S["power"] = False
    if not S["power"] and act is None:
        msg = "Máy đang tắt: đã lưu cài đặt, bấm BẬT để gửi"
    elif act == "off":
        msg = "Đã tắt máy lạnh"
    else:
        msg = "Đã gửi"
    print("[mock] /ac", dict(mode=mode, temp=temp, fan=fan, swing=swing, act=act), "->", S)
    return {"msg": msg, "state": S}


def nec_raw(value: int) -> list[int]:
    raw = [9000, 4500]
    for i in range(32):
        raw += [560, 1690 if value >> (31 - i) & 1 else 560]
    return raw + [560]


@app.get("/learn")
def learn(ms: int = 15000):
    L.update(seq=L["seq"] + 1, on=True, t=time.time(), until=time.time() + ms / 1000)
    return {"ok": True, "seq": L["seq"]}


@app.get("/learn/stop")
def learn_stop():
    L["on"] = False
    return {"ok": True}


@app.get("/learn/result")
def learn_result():
    now = time.time()
    if L["on"] and now - L["t"] >= 1.2:          # "nguoi dung bam nut" sau 1,2 s
        L["on"] = False
        if NEXT:
            L["res"] = {"status": "done", "seq": L["seq"], "proto": "UNKNOWN", "bits": 0, "overflow": False,
                        **NEXT}
            L["res"]["raw"] = [x + random.randint(-40, 40) for x in L["res"]["raw"]]
            NEXT.clear()
        else:
            v = random.getrandbits(32)
            L["res"] = {"status": "done", "seq": L["seq"], "proto": "NEC", "bits": 32, "value": f"{v:X}",
                        "overflow": False, "raw": [x + random.randint(-40, 40) for x in nec_raw(v)]}
    if L.get("res", {}).get("seq") == L["seq"]:
        return L["res"]
    if L["on"] and now > L["until"]:
        L["on"] = False
    return {"status": "waiting" if L["on"] else "timeout", "seq": L["seq"]}


@app.post("/send")
async def send(request: Request):
    f = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
    SENT.append({k: (v if k != "raw" else f"{len(v.split(','))} xung") for k, v in f.items()})
    if "raw" in f:
        if len(f["raw"].split(",")) > 1024:
            SENT.pop()
            return JSONResponse({"ok": False, "msg": "Mã quá dài"}, status_code=400)
        SENT[-1]["raw_full"] = f["raw"]
    print("[mock] /send", SENT[-1])
    return {"ok": True, "ms": 70}


@app.post("/mock/next")
async def mock_next(request: Request):
    NEXT.clear()
    NEXT.update(await request.json())
    return {"ok": True}


# Hen gio nhu firmware that. POST /mock/cfg {"timers": false}: firmware cu; {"reboot": true}: mat dien, mat het hen.
TM: dict = {}
FIRED: list[str] = []
CFG = {"timers": True, "boot": 1}


def tick():
    for tid, t in sorted(TM.items(), key=lambda x: x[1]["at"]):
        if time.time() >= t["at"]:
            TM.pop(tid)
            FIRED.append(tid)
            if t["raw"]:
                SENT.append({"timer": tid, "raw_full": t["raw"]})
            else:
                S["power"] = t["act"] == "on"
                SENT.append({"timer": tid, "act": t["act"]})


@app.post("/mock/cfg")
async def mock_cfg(request: Request):
    c = await request.json()
    if c.pop("reboot", False):
        TM.clear()
        FIRED.clear()
        CFG["boot"] += 1
    CFG.update(c)
    return CFG


@app.post("/timer")
async def timer(request: Request):
    if not CFG["timers"]:
        return JSONResponse({}, status_code=404)
    f = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
    if f.get("act") not in ("on", "off") and not f.get("raw") or len(f["id"]) > 11 or not 0 <= int(f["in"]) <= 86400:
        return JSONResponse({"ok": False, "msg": "Hẹn giờ không hợp lệ"}, status_code=400)
    TM[f["id"]] = {"at": time.time() + int(f["in"]), "act": f.get("act"), "raw": f.get("raw")}
    print("[mock] /timer", f["id"], f["in"], f.get("act") or f"{len(f['raw'].split(','))} xung")
    return {"ok": True}


@app.get("/timer/del")
def timer_del(id: str):
    if not CFG["timers"]:
        return JSONResponse({}, status_code=404)
    TM.pop(id, None)
    return {"ok": True}


@app.get("/timers")
def timer_list():
    if not CFG["timers"]:
        return JSONResponse({}, status_code=404)
    tick()
    return {"ok": True, "boot": CFG["boot"], "fired": FIRED[-8:],
            "timers": [{"id": k, "act": t["act"] or "raw", "left": int(t["at"] - time.time())} for k, t in TM.items()]}


@app.get("/sent")
def sent(clear: int = 0):
    out = list(SENT)
    if clear:
        SENT.clear()
    return out


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8790, log_level="warning")

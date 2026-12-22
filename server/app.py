"""Server tro ly nha tren PC.

- App web (static/index.html): nut dieu khien may lanh + noi bang giong + chat.
- /api/ac     : dieu khien truc tiep (khong can LLM).
- /api/chat   : cau lenh dang chu -> LLM LFM3-1.7B goi tool.
- /api/voice  : WAV 16 kHz -> Zipformer (ASR) -> nhu /api/chat.
- /api/tts    : doc cau tra loi bang VieNeu-TTS (giong nu), phat dan PCM 24 kHz.
- /api/timers : hen gio bat/tat dieu hoa (ESP32 tu giu gio, PC tat van chay).
- /api/remotes: thiet bi hoc remote (TV, quat, den...): them, hoc nut, bam nut.
  Dieu hoa khac: bam 1 nut tren remote -> irtool (thu vien IR chay tren PC) nhan giao thuc -> dieu khien day du.
Chi nghe 127.0.0.1; ra ngoai nha thi di qua Tailscale (tailscale serve) de co HTTPS.
"""
import asyncio
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import sys
import time
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agent import Agent
from asr import Asr
from ble_link import BleLink
from esp32 import Esp32, Esp32Error
from ir_ac import IrTool, describe as describe_ac, from_decoded
from llm import LlamaServer
from remotes import KINDS, RemoteStore, code_from_capture, describe_code, norm, presets_public
from timers import MAIN, Timers
from tts import TtsService

HERE = Path(__file__).resolve().parent
if not (HERE / "config.json").exists():
    sys.exit("Chua co config.json: chep config.example.json thanh config.json roi sua lai (xem README)")
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
(HERE / "logs").mkdir(exist_ok=True)
# Ban thu ghi file rieng: 2 server cung mo 1 file thi Windows khong cho xoay file
LOG_NAME = "server-test.log" if any(a.startswith(("--esp32=", "--port=")) for a in sys.argv[1:]) else "server.log"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%d/%m %H:%M:%S",
                    handlers=[logging.StreamHandler(),
                              RotatingFileHandler(HERE / "logs" / LOG_NAME, maxBytes=1_000_000, backupCount=3,
                                                  encoding="utf-8")])
log = logging.getLogger("home")
logging.getLogger("httpx").setLevel(logging.WARNING)

# --esp32=URL hoac bien ESP32_URL: de thu voi tests/mock_esp32.py
_arg = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--esp32=")), None)
_url = _arg or os.environ.get("ESP32_URL")
# Bluetooth: duong chinh khi ESP32 cam rieng (o dien, sac du phong) va khong chung WiFi. Ban thu (mock) khong dung.
ble = BleLink(CFG["ble_key"]) if CFG.get("ble_key") and not _url else None
esp = Esp32(_url or CFG["esp32_url"], ble)
llm = LlamaServer(str((HERE / CFG["llama_server"]).resolve()), str(HERE / CFG["llm_model"]), CFG["llm_port"],
                  CFG.get("llm_device", ""), CFG.get("llm_ctx", 8192), str(HERE / "logs" / "llama-server.log"))
# --remotes=FILE: ban thu dung file rieng, khong dung vao remote that da hoc
_rfile = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--remotes=")), None)
remotes = RemoteStore(_rfile or HERE / CFG.get("remotes_file", "data/remotes.json"))
irtool = IrTool()
agent = Agent(llm, esp, remotes, irtool)
timers = Timers(HERE / ("tests/timers_test.json" if _url or _rfile else "data/timers.json"), esp, remotes,
                agent.encode_power, agent.fire_power)
agent.timers = timers
tts = TtsService(CFG.get("tts_python", ""), str(HERE / "tts_service.py"), CFG.get("tts_port", 8767),
                 str(HERE / "logs" / "tts.log"))
asr: Asr | None = None


def on_loop_error(loop: asyncio.AbstractEventLoop, ctx: dict):
    """Dien thoai ngat ket noi dot ngot: asyncio tren Windows in ca traceback du khong co gi hong. Loi khac van ghi."""
    if isinstance(ctx.get("exception"), ConnectionResetError) and "_call_connection_lost" in str(ctx.get("handle")):
        return
    loop.default_exception_handler(ctx)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global asr
    asyncio.get_running_loop().set_exception_handler(on_loop_error)
    t = time.perf_counter()
    asr = await asyncio.to_thread(Asr, str(HERE / CFG["asr_dir"]), CFG.get("asr_threads", 8),
                                  CFG.get("asr_device", "cpu"))
    log.info("ASR san sang (%.1f s)", time.perf_counter() - t)
    task = asyncio.create_task(start_llm())
    asyncio.create_task(find_esp32())   # phan giai ir-remote.local ngay (lan dau mat ~7 s)
    tts_task = asyncio.create_task(start_tts())
    bg = [asyncio.create_task(timers.run())] + ([asyncio.create_task(ble.keep())] if ble else [])
    yield
    for t in (task, tts_task, *bg):
        t.cancel()
    llm.stop()
    tts.stop()
    irtool.close()
    await esp.close()


async def start_tts():
    t = time.perf_counter()
    await tts.start()
    if tts.ready:
        log.info("TTS san sang (%.1f s, %d giong nu)", time.perf_counter() - t, len(tts.voices))
    else:
        log.error("TTS loi: %s", tts.error)


async def find_esp32():
    t = time.perf_counter()
    try:
        await esp.state()
        log.info("Thay ESP32 o %s (%.1f s)", esp.address, time.perf_counter() - t)
    except Esp32Error as e:
        log.warning("Chua thay ESP32: %s", e)


async def start_llm():
    t = time.perf_counter()
    await llm.start()
    if llm.ready:
        try:
            await agent.warmup()
        except Exception as e:
            log.warning("Warmup LLM loi: %s", e)
        log.info("LLM san sang (%.1f s)", time.perf_counter() - t)
    else:
        log.error("LLM loi: %s", llm.error)


app = FastAPI(lifespan=lifespan)


class FreshStatic(StaticFiles):
    """Trinh duyet phai hoi lai moi lan (ETag -> 304), de sua giao dien xong la dien thoai thay ngay."""

    def file_response(self, *args, **kwargs):
        r = super().file_response(*args, **kwargs)
        r.headers["Cache-Control"] = "no-cache"
        return r


app.mount("/static", FreshStatic(directory=HERE / "static"), name="static")


@app.get("/")
async def index():
    return FileResponse(HERE / "static" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(HERE / "static" / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/api/status")
async def status():
    out = {"llm": "ready" if llm.ready else (llm.error or "starting"), "asr": asr is not None,
           "tts": "ready" if tts.ready else (tts.error or "starting"),
           "esp32": None, "ac": None, "room": None}
    try:
        out["ac"] = await esp.state()
        out["room"] = await esp.sensor()
        out["esp32"] = esp.address
        await timers.sync(max_age=300 if timers.device == "old" else 15)
    except Esp32Error as e:
        out["esp32_error"] = str(e)
    out.update(timers=timers.public(), timer_device=timers.device, active=_active_public())
    return out


# ---------------- Hen gio bat/tat dieu hoa ----------------
class TimerReq(BaseModel):
    target: str = MAIN
    action: str = "off"
    minutes: float | None = None
    at: str | None = None               # "HH:MM", lan toi gan nhat


@app.get("/api/timers")
async def timers_list(fresh: bool = False):
    if fresh:
        await timers.sync()
    return {"timers": timers.public(), "device": timers.device}


@app.post("/api/timers")
async def timers_add(req: TimerReq):
    if req.action not in ("on", "off") or not timers.name(req.target):
        raise HTTPException(400, "Hẹn giờ không hợp lệ")
    now = datetime.now()
    if req.minutes is not None:
        at = now + timedelta(minutes=req.minutes)
    else:
        try:
            hm = datetime.strptime(req.at or "", "%H:%M")
        except ValueError:
            raise HTTPException(400, "Giờ không hợp lệ")
        at = now.replace(hour=hm.hour, minute=hm.minute, second=0, microsecond=0)
        at += timedelta(days=1) if at <= now else timedelta()
    if not 0 < (at - now).total_seconds() <= 86400:
        raise HTTPException(400, "Chỉ hẹn được trong vòng 24 tiếng")
    await timers.add(req.target, req.action, at.timestamp())
    return {"timers": timers.public(), "device": timers.device}


@app.delete("/api/timers/{tid}")
async def timers_cancel(tid: str):
    gone = await timers.cancel(lambda i: i["id"] == tid)
    return {"timers": timers.public(), "device": timers.device, "pending": timers.still_on_device(gone)}


class AcReq(BaseModel):
    mode: str | None = None
    temp: int | None = None
    fan: str | None = None
    swing: bool | None = None
    act: str | None = None


@app.post("/api/ac")
async def set_ac(req: AcReq):
    try:
        res = await esp.set(**req.model_dump())
    except Esp32Error as e:
        raise HTTPException(502, str(e))
    log.info("[app] %s -> %s", req.model_dump(exclude_none=True), res.get("msg"))
    return res


# ---------------- Dieu hoa mac dinh (o tren cung trang web; tro ly nghe "tắt điều hòa" la may nay) ----------------
SETTINGS = HERE / ("tests/settings_test.json" if _url or _rfile else "data/settings.json")


def _load_settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


agent.active_ac = _load_settings().get("active_ac") or MAIN


def _active_public() -> dict:
    d = agent.active_device()
    if not d:
        return {"id": MAIN, "name": "Máy lạnh"}
    return {"id": d["id"], "name": d["name"], "state": d.get("state")}


class ActiveReq(BaseModel):
    id: str


@app.post("/api/active_ac")
async def set_active_ac(req: ActiveReq):
    if req.id != MAIN and not (remotes.get(req.id) or {}).get("ac"):
        raise HTTPException(404, "Không thấy điều hòa này")
    agent.active_ac = req.id
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps({**_load_settings(), "active_ac": req.id}, ensure_ascii=False), encoding="utf-8")
    log.info("[app] dieu hoa mac dinh: %s", _active_public()["name"])
    return _active_public()


class ChatReq(BaseModel):
    text: str


async def run_agent(text: str) -> dict:
    if not llm.ready:
        raise HTTPException(503, "LLM chưa sẵn sàng: " + (llm.error or "đang khởi động"))
    res = await agent.run(text)
    log.info("[chat] %r -> %r %s %s", text, res["reply"],
             [(a["tool"], a["args"]) for a in res["actions"]], res["timings"])
    return res


@app.post("/api/chat")
async def chat(req: ChatReq):
    text = req.text.strip()
    if not text:
        raise HTTPException(400, "Câu trống")
    return await run_agent(text)


@app.post("/api/voice")
async def voice(request: Request):
    data = await request.body()
    if not data or len(data) > 10 * 1024 * 1024:
        raise HTTPException(400, "Âm thanh trống hoặc quá dài")
    t = time.perf_counter()
    try:
        text = await asyncio.to_thread(asr.transcribe_wav, data)
    except (ValueError, EOFError) as e:
        raise HTTPException(400, f"File âm thanh lỗi: {e}")
    asr_ms = round((time.perf_counter() - t) * 1000)
    log.info("[asr] %r (%d ms)", text, asr_ms)
    if not text:
        return {"text": "", "reply": "Tui chưa nghe rõ, bạn nói lại giúp tui nha.", "actions": [],
                "timings": {"asr_ms": asr_ms}}
    res = await run_agent(text)
    res["text"] = text
    res["timings"] = {"asr_ms": asr_ms, **res["timings"]}
    return res


@app.post("/api/reset")
async def reset_chat():
    agent.reset()
    return {"ok": True}


@app.get("/api/voices")
async def voices():
    return {"voices": tts.voices, "default": CFG.get("tts_voice") or (tts.voices[0]["id"] if tts.voices else None)}


class TtsReq(BaseModel):
    text: str
    voice: str | None = None


@app.post("/api/clientlog")
async def client_log(request: Request):
    """App bao ve vi sao khong doc to duoc (loi chi xay ra tren trinh duyet, server khong thay)."""
    try:
        d = json.loads((await request.body())[:2000])
        log.warning("[app] khong doc to: %s | %s", str(d.get("why"))[:200], str(d.get("ua"))[:120])
    except ValueError:
        pass
    return {"ok": True}


@app.post("/api/tts")
async def speak(req: TtsReq):
    """Doc cau tra loi: tra ve PCM 16-bit mono 24 kHz, phat dan de nghe duoc tieng dau sau ~0,3 s."""
    log.info("[tts] %r (giong %s)", req.text[:50], req.voice or "mac dinh")
    if not tts.ready:
        raise HTTPException(503, "Giọng nói chưa sẵn sàng: " + (tts.error or "đang khởi động"))
    voice = req.voice or CFG.get("tts_voice")
    if voice and tts.voices and voice not in {v.get("id") for v in tts.voices}:
        log.warning("[tts] giong la %r: dung giong mac dinh", voice)   # app luu nham (21/12: "(chưa sẵn sàng)")
        voice = None
    gen = tts.stream(req.text, voice)
    try:
        first = await gen.__anext__()          # bao loi som (sai giong...) truoc khi gui header 200
    except StopAsyncIteration:
        first = b""
    except RuntimeError as e:
        raise HTTPException(502, str(e))

    async def body():
        yield first
        async for chunk in gen:
            yield chunk

    return StreamingResponse(body(), media_type="audio/L16;rate=24000;channels=1",
                             headers={"X-Sample-Rate": "24000", "Cache-Control": "no-store"})


# ---------------- Remote hoc duoc (TV, quat, den...) ----------------
LEARN_S = 15
learn_lock = asyncio.Lock()
learn_cancel = False


class DeviceReq(BaseModel):
    name: str
    kind: str = "other"


class DevicePatch(BaseModel):
    name: str | None = None
    kind: str | None = None


class LearnReq(BaseModel):
    name: str
    key: str | None = None


class PressReq(BaseModel):
    times: int = 1


class ButtonPatch(BaseModel):
    name: str


def _clean_name(name: str, what: str) -> str:
    name = " ".join((name or "").split())
    if not name or len(name) > 40:
        raise HTTPException(400, f"Tên {what} cần 1-40 ký tự")
    return name


def _device(dev_id: str) -> dict:
    d = remotes.get(dev_id)
    if not d:
        raise HTTPException(404, "Không có thiết bị này")
    return d


@app.get("/api/remotes")
async def remotes_list():
    return {"devices": remotes.public(), "kinds": KINDS, "presets": presets_public(), "learn_s": LEARN_S,
            "ac_full": irtool.available()}


@app.post("/api/remotes")
async def remotes_add(req: DeviceReq):
    name = _clean_name(req.name, "thiết bị")
    if req.kind not in KINDS:
        raise HTTPException(400, "Loại thiết bị không hợp lệ")
    if any(norm(d["name"]) == norm(name) for d in remotes.devices()):
        raise HTTPException(400, "Đã có thiết bị tên này")
    d = remotes.add_device(name, req.kind)
    log.info("[remote] them thiet bi %r (%s)", name, req.kind)
    return remotes.public_device(d)


@app.patch("/api/remotes/{dev_id}")
async def remotes_edit(dev_id: str, req: DevicePatch):
    _device(dev_id)
    name = _clean_name(req.name, "thiết bị") if req.name is not None else None
    if req.kind is not None and req.kind not in KINDS:
        raise HTTPException(400, "Loại thiết bị không hợp lệ")
    return remotes.public_device(remotes.update_device(dev_id, name, req.kind))


@app.delete("/api/remotes/{dev_id}")
async def remotes_delete(dev_id: str):
    d = _device(dev_id)
    await timers.cancel(lambda i: i["target"] == dev_id)
    remotes.delete_device(dev_id)
    log.info("[remote] xoa thiet bi %r", d["name"])
    return {"ok": True}


async def capture_once() -> tuple[str | None, dict]:
    """Cho nguoi dung bam 1 nut tren remote that (toi da LEARN_S giay). -> (ly do that bai | None, ket qua ESP32)."""
    global learn_cancel
    if learn_lock.locked():
        raise HTTPException(409, "Đang học một nút khác")
    async with learn_lock:
        learn_cancel = False
        try:
            seq = (await esp.learn_start(LEARN_S * 1000)).get("seq")
        except Esp32Error as e:
            raise HTTPException(502, str(e))
        r = {}
        deadline = time.monotonic() + LEARN_S + 2
        while time.monotonic() < deadline and not learn_cancel:
            await asyncio.sleep(0.25)
            try:
                r = await esp.learn_result()
            except Esp32Error:
                continue                                    # hoi hut 1 lan thi hoi tiep
            if r.get("seq") != seq or r.get("status") != "waiting":
                break
        if learn_cancel or r.get("seq") != seq:
            return "cancelled", r
        if r.get("status") != "done":
            try:
                await esp.learn_stop()
            except Esp32Error:
                pass
            return "timeout", r
        return None, r


@app.post("/api/remotes/{dev_id}/learn")
async def remotes_learn(dev_id: str, req: LearnReq):
    """Hoc 1 nut: bat ma roi luu vao nut do."""
    d = _device(dev_id)
    name = _clean_name(req.name, "nút")
    reason, r = await capture_once()
    if reason:
        return {"ok": False, "reason": reason}
    code = code_from_capture(r)
    if code["proto"] == "UNKNOWN" and len(code["raw"]) < 12:
        return {"ok": False, "reason": "noise"}
    b = remotes.set_button(dev_id, name, req.key, code)
    log.info("[remote] hoc nut %r cua %r: %s", name, d["name"], describe_code(code))
    return {"ok": True, "button": remotes.public_button(b), "info": describe_code(code),
            "overflow": bool(r.get("overflow"))}


class AcReqOther(BaseModel):
    power: bool | None = None
    mode: str | None = None
    temp: int | None = None
    temp_change: int | None = None
    fan: str | None = None
    swing: bool | None = None


@app.post("/api/remotes/{dev_id}/learn_ac")
async def remotes_learn_ac(dev_id: str):
    """Dieu hoa khac: bam 1 nut bat ky tren remote -> nhan giao thuc/model/trang thai -> dieu khien day du."""
    d = _device(dev_id)
    if not irtool.available():
        raise HTTPException(500, "Server chưa build tools/irtool/irtool.exe")
    reason, r = await capture_once()
    if reason:
        return {"ok": False, "reason": reason}
    dec = await asyncio.to_thread(irtool.decode_capture, r)
    proto = dec.get("proto") or r.get("proto") or "UNKNOWN"
    if not dec.get("ok") or not dec.get("ac"):
        if proto == "UNKNOWN" and len(r.get("raw") or []) < 12:
            return {"ok": False, "reason": "noise"}
        log.info("[remote] %r: ma %s chua dieu khien day du duoc", d["name"], proto)
        return {"ok": False, "reason": "unsupported", "proto": proto}
    cfg, state = await asyncio.to_thread(from_decoded, dec, irtool)
    remotes.set_ac(dev_id, cfg, state)
    log.info("[remote] %r nhan dien %s (%s): %s", d["name"], describe_ac(cfg), dec.get("desc"), state)
    return {"ok": True, "info": describe_ac(cfg), "device": remotes.public_device(remotes.get(dev_id))}


@app.delete("/api/remotes/{dev_id}/ac")
async def remotes_forget_ac(dev_id: str):
    _device(dev_id)
    await timers.cancel(lambda i: i["target"] == dev_id)
    return remotes.public_device(remotes.set_ac(dev_id, None))


@app.post("/api/remotes/{dev_id}/ac")
async def remotes_set_ac(dev_id: str, req: AcReqOther):
    d = _device(dev_id)
    if not d.get("ac"):
        raise HTTPException(400, "Thiết bị này chưa nhận diện giao thức điều hòa")
    args = {"power": req.power, "mode": req.mode, "temperature": req.temp, "temperature_change": req.temp_change,
            "fan": req.fan, "swing": req.swing}
    t = time.perf_counter()
    try:
        res = await agent.set_other_ac(d, {k: v for k, v in args.items() if v is not None})
    except (Esp32Error, ValueError) as e:
        raise HTTPException(502, str(e))
    if not res.get("ok"):
        raise HTTPException(400, res.get("error") or "Không làm được")
    ms = round((time.perf_counter() - t) * 1000)
    log.info("[remote] %r -> %s%s (%d ms)", d["name"], res["state"], "" if res.get("sent") else " (chi luu)", ms)
    return {"ok": True, "state": res["state"], "sent": bool(res.get("sent")), "note": res.get("note", ""), "ms": ms}


@app.post("/api/learn/cancel")
async def learn_cancel_req():
    global learn_cancel
    learn_cancel = True
    try:
        await esp.learn_stop()
    except Esp32Error:
        pass
    return {"ok": True}


@app.post("/api/remotes/{dev_id}/buttons/{btn_id}/press")
async def remotes_press(dev_id: str, btn_id: str, req: PressReq):
    d, b = remotes.button(dev_id, btn_id)
    if not b:
        raise HTTPException(404, "Không có nút này")
    t = time.perf_counter()
    try:
        await esp.send_code(b["code"], req.times)
    except Esp32Error as e:
        raise HTTPException(502, str(e))
    ms = round((time.perf_counter() - t) * 1000)
    log.info("[remote] bam %r / %r x%d (%d ms)", d["name"], b["name"], req.times, ms)
    return {"ok": True, "msg": f"Đã bấm {b['name']}", "ms": ms}


@app.patch("/api/remotes/{dev_id}/buttons/{btn_id}")
async def remotes_rename_button(dev_id: str, btn_id: str, req: ButtonPatch):
    b = remotes.rename_button(dev_id, btn_id, _clean_name(req.name, "nút"))
    if not b:
        raise HTTPException(404, "Không có nút này")
    return remotes.public_button(b)


@app.delete("/api/remotes/{dev_id}/buttons/{btn_id}")
async def remotes_delete_button(dev_id: str, btn_id: str):
    if not remotes.delete_button(dev_id, btn_id):
        raise HTTPException(404, "Không có nút này")
    return {"ok": True}


@app.exception_handler(Exception)
async def on_error(request: Request, exc: Exception):
    log.exception("Loi xu ly %s", request.url.path)
    return JSONResponse({"detail": f"Lỗi server: {exc}"}, status_code=500)


if __name__ == "__main__":
    # --port=8769: chay ban thu ben canh server that (dung chung llama-server va TTS dang chay)
    port = next((int(a.split("=", 1)[1]) for a in sys.argv[1:] if a.startswith("--port=")), CFG["port"])
    uvicorn.run(app, host=CFG["host"], port=port, log_level="warning")

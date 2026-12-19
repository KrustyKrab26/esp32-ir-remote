"""Dich vu doc tieng Viet bang VieNeu-TTS v3 Turbo (ONNX/CPU).

Chay bang Python miniconda (noi da cai san goi vieneu), khong dung .venv cua server:
    C:\\Users\\<ban>\\miniconda3\\python.exe tts_service.py --port 8767
API (chi nghe 127.0.0.1, server chinh app.py chuyen tiep):
    GET  /health
    GET  /voices            -> giong nu co san
    POST /tts {text, voice} -> am thanh PCM 16-bit mono 24 kHz, phat dan (chunked)
"""
import argparse
import logging
import os
import re
import threading
import time

os.environ.setdefault("HF_HUB_OFFLINE", "1")   # model da co trong cache, khong can mang

import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from vieneu import Vieneu

log = logging.getLogger("tts")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [tts] %(message)s", datefmt="%H:%M:%S")

OUT_RATE = 24000          # 48 kHz -> 24 kHz: giam nua bang thong khi nghe qua 4G, giong noi van ro
t0 = time.time()
tts = Vieneu()
VOICES = [{"id": vid, "label": label.replace("⭐ ", "")}
          for label, vid in tts.list_preset_voices() if "— Nữ" in label]
log.info("VieNeu san sang (%.1f s, backend=%s, %d giong nu)", time.time() - t0, tts.backend, len(VOICES))
_lock = threading.Lock()   # engine ONNX chi chay 1 cau mot luc
_voice_cache: dict = {}

app = FastAPI()


def tts_text(text: str) -> str:
    """Cho de doc: °C -> độ, % -> phần trăm, bo ky tu la."""
    text = re.sub(r"\s*°\s*C\b", " độ", text)
    text = text.replace("%", " phần trăm").replace("°", " độ")
    text = re.sub(r"[*_#`~<>\[\]{}|]", " ", text)
    return " ".join(text.split())


def get_voice(name: str | None):
    name = name or VOICES[0]["id"]
    if name not in _voice_cache:
        _voice_cache[name] = tts.get_preset_voice(name)
    return _voice_cache[name]


@app.get("/health")
def health():
    return {"ok": True, "backend": tts.backend}


@app.get("/voices")
def voices():
    return VOICES


class Req(BaseModel):
    text: str
    voice: str | None = None


@app.post("/tts")
def synth(req: Req):
    text = tts_text(req.text)[:600]
    if not text:
        raise HTTPException(400, "Câu trống")
    try:
        voice = get_voice(req.voice)
    except ValueError as e:
        raise HTTPException(400, str(e))

    def gen():
        started = time.time()
        first = None
        carry = np.zeros(0, dtype=np.float32)
        with _lock:
            for ch in tts.infer_stream(text=text, voice=voice):
                a = np.concatenate([carry, np.asarray(ch, dtype=np.float32).reshape(-1)])
                even = len(a) // 2 * 2
                carry = a[even:]
                a = a[:even].reshape(-1, 2).mean(axis=1)          # 48 kHz -> 24 kHz
                if first is None:
                    first = time.time() - started
                yield (np.clip(a, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        log.info("%r: tieng dau sau %.2f s, xong sau %.2f s", text[:60], first or 0, time.time() - started)

    return StreamingResponse(gen(), media_type=f"audio/L16;rate={OUT_RATE};channels=1",
                             headers={"X-Sample-Rate": str(OUT_RATE), "Cache-Control": "no-store"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8767)
    uvicorn.run(app, host="127.0.0.1", port=ap.parse_args().port, log_level="warning")

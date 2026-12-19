"""Tao bo WAV 16 kHz de thu ASR: VieNeu-TTS (dich vu cong 8767) doc cac cau lenh, tron them nhieu nhe.

    .venv313\\Scripts\\python.exe tests\\make_asr_wavs.py
Ket qua: tests/asr_wavs/<so>_<giong>.wav va tests/asr_wavs/labels.tsv
"""
import sys
import wave
from pathlib import Path

import httpx
import numpy as np

SENTS = [
    "bật máy lạnh", "tắt điều hòa giúp mình", "máy lạnh có đang bật không", "giảm một độ",
    "tăng lên hai mươi sáu độ", "cho quạt mạnh lên", "tắt đảo gió đi", "độ ẩm trong phòng bao nhiêu",
    "phòng đang bao nhiêu độ", "hê lô em", "xin chào", "nóng quá", "chuyển sang chế độ hút ẩm",
    "mấy giờ rồi em",
]
VOICES = ["Trúc Ly", "Thùy Dung", "Ngọc Trân"]
OUT = Path(__file__).parent / "asr_wavs"


def main():
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(0)
    rows = []
    with httpx.Client(timeout=120) as c:
        for i, text in enumerate(SENTS):
            for v in VOICES:
                r = c.post("http://127.0.0.1:8767/tts", json={"text": text, "voice": v})
                r.raise_for_status()
                x = np.frombuffer(r.content, dtype="<i2").astype(np.float32) / 32768     # 24 kHz
                n = int(len(x) * 16000 / 24000)
                x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)       # -> 16 kHz
                x = np.concatenate([np.zeros(4000), x * 0.6, np.zeros(4000)])           # 0,25 s im lang 2 dau
                x = x + rng.normal(0, 0.004, len(x))                                     # nhieu nen nhe
                name = f"{i:02d}_{v.replace(' ', '')}.wav"
                with wave.open(str(OUT / name), "wb") as w:
                    w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
                    w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
                rows.append(f"{name}\t{text}")
                print(name, text, flush=True)
    (OUT / "labels.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

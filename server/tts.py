"""Chay tts_service.py (VieNeu-TTS, Python miniconda) nhu tien trinh con va goi toi no."""
import asyncio
import os
import subprocess
from pathlib import Path

import httpx


class TtsService:
    def __init__(self, python: str, script: str, port: int, log_path: str = ""):
        self.python, self.script, self.port, self.log_path = python, script, port, log_path
        self.base = f"http://127.0.0.1:{port}"
        self.proc: subprocess.Popen | None = None
        self.ready = False
        self.error = ""
        self.voices: list = []
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=2.0))

    async def _healthy(self) -> bool:
        try:
            return (await self.client.get(self.base + "/health", timeout=2.0)).status_code == 200
        except httpx.HTTPError:
            return False

    async def start(self, wait_s: float = 120.0):
        if not await self._healthy():
            if not Path(self.python).exists():
                self.error = f"Không thấy Python có VieNeu: {self.python}"
                return
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", HF_HUB_OFFLINE="1")
            log = open(self.log_path, "ab") if self.log_path else subprocess.DEVNULL
            self.proc = subprocess.Popen([self.python, self.script, "--port", str(self.port)],
                                         stdout=log, stderr=subprocess.STDOUT, env=env,
                                         cwd=str(Path(self.script).parent),
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            loop = asyncio.get_running_loop()
            deadline = loop.time() + wait_s
            while not await self._healthy():
                if self.proc.poll() is not None:
                    self.error = f"Dịch vụ giọng nói thoát (mã {self.proc.returncode}), xem {self.log_path}"
                    return
                if loop.time() > deadline:
                    self.error = "Dịch vụ giọng nói khởi động quá lâu"
                    return
                await asyncio.sleep(0.5)
        self.voices = (await self.client.get(self.base + "/voices")).json()
        self.ready = True

    async def stream(self, text: str, voice: str | None):
        """Sinh tung khuc PCM 16-bit 24 kHz."""
        async with self.client.stream("POST", self.base + "/tts", json={"text": text, "voice": voice}) as r:
            if r.status_code != 200:
                raise RuntimeError(f"TTS lỗi {r.status_code}: {(await r.aread())[:200]!r}")
            async for chunk in r.aiter_raw():
                yield chunk

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

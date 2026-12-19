"""Chay llama-server (llama.cpp) voi LiquidAI/LFM3-1.7B va goi API kieu OpenAI."""
import asyncio
import logging
import re
import subprocess
from pathlib import Path

import httpx


log = logging.getLogger("home")


def pick_device(exe: str, want: str) -> str:
    """Ten card ("NVIDIA") -> ma llama.cpp ("Vulkan1"). So thu tu Vulkan doi sau khi khoi dong lai may
    (co lan Vulkan0 la AMD tich hop, cham gap may chuc lan) nen khong ghi cung so."""
    if not want or re.fullmatch(r"[A-Za-z]+\d+", want):
        return want
    out = subprocess.run([exe, "--list-devices"], capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for dev, name in re.findall(r"^\s*(\w+\d+):\s*(.+)$", out.stdout + out.stderr, re.M):
        if want.lower() in name.lower():
            log.info("LLM chay tren %s: %s", dev, name.strip())
            return dev
    log.warning("Khong thay card %r, de llama.cpp tu chon", want)
    return ""


class LlamaServer:
    def __init__(self, exe: str, model: str, port: int, device: str = "", ctx: int = 8192, log_path: str = ""):
        self.exe, self.model, self.port, self.device, self.ctx = exe, model, port, device, ctx
        self.log_path = log_path
        self.base = f"http://127.0.0.1:{port}"
        self.proc: subprocess.Popen | None = None
        self.ready = False
        self.error = ""
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=2.0))

    async def _healthy(self) -> bool:
        try:
            r = await self.client.get(self.base + "/health", timeout=2.0)
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def start(self, wait_s: float = 120.0):
        if await self._healthy():          # da chay san (vd. lan truoc chua tat)
            self.ready = True
            return
        if not Path(self.model).exists():
            self.error = f"Chưa có file model {self.model}"
            return
        args = [self.exe, "-m", self.model, "--host", "127.0.0.1", "--port", str(self.port),
                "-ngl", "99", "-c", str(self.ctx), "-np", "1", "--jinja",
                "--temp", "0.1", "--top-k", "50", "--repeat-penalty", "1.1"]
        device = await asyncio.to_thread(pick_device, self.exe, self.device)
        if device:
            args += ["--device", device]
        out = open(self.log_path, "ab") if self.log_path else subprocess.DEVNULL
        self.proc = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + wait_s
        while loop.time() < deadline:
            if self.proc.poll() is not None:
                self.error = f"llama-server thoát (mã {self.proc.returncode}), xem {self.log_path}"
                return
            if await self._healthy():
                self.ready = True
                return
            await asyncio.sleep(0.5)
        self.error = "llama-server khởi động quá lâu"

    async def chat(self, messages: list, tools: list | None = None, max_tokens: int = 300) -> dict:
        body = {
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.1,
            "top_k": 50,
            "repeat_penalty": 1.1,
            "chat_template_kwargs": {"enable_thinking": False},   # tat "suy nghi" cho nhanh
        }
        if tools:
            body["tools"] = tools
        r = await self.client.post(self.base + "/v1/chat/completions", json=body)
        if r.status_code != 200:
            raise RuntimeError(f"LLM lỗi {r.status_code}: {r.text[:300]}")
        return r.json()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

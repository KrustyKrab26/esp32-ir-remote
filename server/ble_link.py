"""Noi ESP32 qua Bluetooth (BLE) khi khong chung WiFi. Cung bo lenh voi HTTP, xem muc Bluetooth trong ac_remote.ino.

Gui "<so> <duong dan>?<tham so>\\n", nhan "<so> <ma> <so byte> <json>\\n".
"""
import asyncio
import hashlib
import hmac
import json
import logging
import time

log = logging.getLogger("esp32")

SERVICE = "7e1d0001-5c1a-4b8e-9a53-2f6d1c0a52e1"
RX = "7e1d0002-5c1a-4b8e-9a53-2f6d1c0a52e1"
TX = "7e1d0003-5c1a-4b8e-9a53-2f6d1c0a52e1"


class BleError(Exception):
    """sent=True: lenh da gui di (co the da chay) nhung khong nhan duoc tra loi."""

    def __init__(self, msg: str, sent: bool = False):
        super().__init__(msg)
        self.sent = sent


class FrameReader:
    """Ghep cac goi notify thanh tung dong tra loi, bo dong thieu byte."""

    def __init__(self):
        self.buf = b""

    def feed(self, data: bytes) -> list[tuple[int, int, bytes]]:
        self.buf += bytes(data)
        out = []
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            try:
                rid, code, size, body = line.split(b" ", 3)
                if len(body) == int(size):
                    out.append((int(rid), int(code), body))
            except ValueError:
                pass
        return out


class BleLink:
    def __init__(self, key: str, retry_s: float = 20.0):
        self.key = key
        self.retry_s = retry_s
        self.client = None
        self.ready = False
        self.error = ""
        self._reader = FrameReader()
        self._wait: dict[int, asyncio.Future] = {}
        self._id = 0
        self._req_lock = asyncio.Lock()
        self._conn_lock = asyncio.Lock()
        self._tried = -1e9

    @property
    def connected(self) -> bool:
        return self.ready and self.client is not None and self.client.is_connected

    def _on_notify(self, _ch, data: bytearray):
        for rid, code, body in self._reader.feed(bytes(data)):
            f = self._wait.pop(rid, None)
            if f and not f.done():
                f.set_result((code, body))

    def _on_lost(self, _client):
        if self.ready:
            log.info("Bluetooth: ESP32 da ngat")
        self.ready = False
        for f in self._wait.values():
            if not f.done():
                f.set_exception(BleError("Bluetooth bị ngắt", sent=True))
        self._wait.clear()

    async def connect(self, max_age: float = 0.0) -> bool:
        """Tim va noi. Vua thu hut trong max_age giay thi khong thu lai (khoi bat nguoi dung cho)."""
        async with self._conn_lock:
            if self.connected:
                return True
            if time.monotonic() - self._tried < max_age:
                return False
            try:
                from bleak import BleakClient, BleakScanner
                dev = await BleakScanner.find_device_by_filter(
                    lambda d, ad: SERVICE in [u.lower() for u in ad.service_uuids], timeout=5.0)
                if not dev:
                    self.error = "không thấy ESP32 trong tầm Bluetooth"
                    return False
                self._reader = FrameReader()
                self.client = BleakClient(dev, disconnected_callback=self._on_lost, timeout=10.0)
                await self.client.connect()
                await self.client.start_notify(TX, self._on_notify)
                _, hello = await self._exchange("hello", {}, 3.0)
                mac = hmac.new(self.key.encode(), hello["nonce"].encode(), hashlib.sha256).hexdigest()
                code, _ = await self._exchange("auth", {"h": mac}, 3.0)
                if code != 200:
                    raise BleError("ESP32 không nhận mật khẩu Bluetooth")
                self.ready, self.error = True, ""
                log.info("Bluetooth: da noi ESP32 (%s, MTU %d)", dev.address, self.client.mtu_size)
                return True
            except Exception as e:                       # bleak nem nhieu kieu loi tuy trang thai Windows
                old, self.error = self.error, self._say(e)
                if self.error != old:                    # thu lai lien tuc: chi ghi log khi ly do doi
                    log.info("Bluetooth: chua noi duoc (%s)", self.error)
                await self._drop()
                return False
            finally:
                self._tried = time.monotonic()

    @staticmethod
    def _say(e: Exception) -> str:
        if "not powered on" in str(e):
            return "Bluetooth trên máy tính đang tắt"
        return str(e) or type(e).__name__

    async def _drop(self):
        c, self.client, self.ready = self.client, None, False
        if c:
            try:
                await c.disconnect()
            except Exception:
                pass

    async def _exchange(self, path: str, args: dict, timeout: float) -> tuple[int, dict]:
        async with self._req_lock:
            self._id += 1
            rid = self._id
            q = "&".join(f"{k}={v}" for k, v in args.items())
            if "\n" in q or "%" in q:
                raise BleError("tham số không hợp lệ")
            msg = f"{rid} {path}{'?' + q if q else ''}\n".encode()
            fut = asyncio.get_running_loop().create_future()
            self._wait[rid] = fut
            sent = False
            try:
                n = max(20, min(500, self.client.mtu_size - 3))
                for i in range(0, len(msg), n):
                    sent = i + n >= len(msg)             # ESP32 chi chay lenh khi nhan du ca dong
                    await self.client.write_gatt_char(RX, msg[i:i + n], response=True)
                code, body = await asyncio.wait_for(fut, timeout)
                return code, json.loads(body)
            except BleError:
                raise
            except asyncio.TimeoutError:
                raise BleError("ESP32 không trả lời qua Bluetooth", sent=True)
            except Exception as e:
                if not sent:                             # dong do dang lam lech lenh sau: noi lai tu dau
                    await self._drop()
                raise BleError(str(e) or type(e).__name__, sent=sent)
            finally:
                self._wait.pop(rid, None)
                if fut.done() and not fut.cancelled():
                    fut.exception()                      # dut ket noi luc dang ghi: danh dau da doc, khoi rac log

    async def request(self, path: str, args: dict | None = None, timeout: float = 3.0) -> tuple[int, dict]:
        if not self.connected:
            raise BleError("Bluetooth chưa nối")
        return await self._exchange(path, args or {}, timeout)

    async def keep(self):
        """Chay nen: giu ket noi, thua dan khi khong thay ESP32 (toi da 60 s/lan)."""
        gap = self.retry_s
        while True:
            gap = self.retry_s if await self.connect() else min(60.0, gap * 1.5)
            await asyncio.sleep(gap)

    async def close(self):
        await self._drop()

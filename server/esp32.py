"""Client goi API HTTP cua ESP32 (firmware ac_remote.ino)."""
import asyncio
import logging
import socket
import time
from urllib.parse import urlsplit

import httpx

from ble_link import BleError, BleLink

log = logging.getLogger("esp32")

class Esp32Error(Exception):
    pass


class Esp32Offline(Esp32Error):
    """Lenh chua toi duoc ESP32 (khac voi da toi ma khong thay tra loi)."""


class Esp32NoFeature(Esp32Error):
    """Firmware cu, chua co duong dan nay."""


class Esp32Rejected(Esp32Error):
    """ESP32 nhan lenh nhung tu choi (vd. giao thuc khong phat duoc)."""


# Chi co WiFi thi ESP32 tra loi trong 20-60 ms (toi da ~250 ms khi dang phat khung IR). Thinh thoang WiFi
# rot 1 goi tin: ESP32 (lwIP core 2.0.17) doi 1,5-3 s moi gui lai, Windows doi 1 s moi gui lai goi mo
# ket noi. Nen cho ngan roi mo ket noi moi gui lai ngay, thay vi doi TCP tu gui lai.
# /ac dat trang thai tuyet doi (che do, nhiet do, bat/tat) nen gui lai 2 lan cung khong sai.
# Tu khi ESP32 chay ca Bluetooth (chung anten, WiFi phai ngu xen ke): giua ~100 ms, 90% duoi ~340 ms.
ATTEMPTS = (httpx.Timeout(0.9, connect=0.6), httpx.Timeout(1.6, connect=1.0), httpx.Timeout(4.0, connect=3.0))


def held_frames(raw: list[int], frames: int = 3, period_us: int = 130_000) -> list[int]:
    """Ho Kaseikyo (Panasonic, JVC, Denon... khung dau ~3,5/1,7 ms): remote that lap ca khung moi 130 ms khi giu nut,
    mot cu bam binh thuong la 2-4 khung. May chieu Panasonic hay bo qua khung le, nen phat 3 khung lien nhau.
    Ho khac giu nguyen: NEC lap ca khung thi TV hieu la bam nhieu lan."""
    if not (len(raw) % 2 and len(raw) > 60 and 3000 <= raw[0] <= 4000 and 1400 <= raw[1] <= 2000):
        return raw
    gap = period_us - sum(raw)
    if not 20_000 <= gap <= 65_000 or len(raw) * frames + frames > 1024:       # ESP32: uint16, toi da 1024 xung
        return raw
    return (raw + [gap]) * (frames - 1) + raw


class Esp32:
    def __init__(self, base_url: str, ble: BleLink | None = None):
        self.ble = ble                  # None: chi dung WiFi
        self.via = ""                   # "Bluetooth" / "WiFi": duong vua dung
        self._no_dns_until = 0.0
        u = urlsplit(base_url)
        self.scheme = u.scheme or "http"
        self.host = u.hostname
        self.port = u.port or 80
        self._ip = None
        self._ip_time = 0.0
        # WebServer cua ESP32 dong ket noi sau moi cau tra loi. De httpx giu ket noi (mac dinh) thi
        # thinh thoang no gui lenh moi vao dung ket noi dang dong -> tre 0,3-2 s (do: 11/100 lan).
        # Bao truoc "Connection: close" va khong giu ket noi: 0/100 lan cham, toi da 63 ms.
        self.client = httpx.AsyncClient(timeout=ATTEMPTS[-1], headers={"Connection": "close"},
                                        limits=httpx.Limits(max_keepalive_connections=0))

    async def _base(self, refresh: bool) -> str:
        # Ten .local (mDNS) tren Windows phan giai rat cham (~7 s): phan giai 1 lan roi nho IP,
        # chi phan giai lai khi goi IP cu bi loi (ESP32 doi IP).
        host = self.host
        if host.endswith(".local"):
            if refresh or not self._ip:
                if time.monotonic() < self._no_dns_until:      # vua tim hut (moi lan ~7 s): khoi cho nua
                    raise OSError(f"không thấy {host} trong mạng")
                loop = asyncio.get_running_loop()
                try:
                    infos = await loop.getaddrinfo(host, self.port, family=socket.AF_INET, type=socket.SOCK_STREAM)
                except OSError:
                    self._no_dns_until = time.monotonic() + 30
                    raise
                self._ip = infos[0][4][0]
                self._ip_time = time.time()
            host = self._ip
        return f"{self.scheme}://{host}:{self.port}"

    @staticmethod
    def _check(code: int, msg: str | None):
        if code == 404:
            raise Esp32NoFeature("Firmware ESP32 chưa có tính năng này, cần nạp bản mới")
        if code != 200:
            raise Esp32Rejected(msg or "ESP32 từ chối lệnh")

    async def _via_ble(self, path: str, args: dict | None, read: float | None) -> dict:
        code, out = await self.ble.request(path, args, timeout=max(3.0, read or 0))
        self._check(code, out.get("msg"))
        self.via = "Bluetooth"
        return out

    async def _get(self, path: str, params: dict | None = None, data: dict | None = None,
                   idempotent: bool = True, read: float | None = None) -> dict:
        """Goi ESP32: Bluetooth neu dang noi, khong thi WiFi, WiFi hut thi thu noi Bluetooth.
        Lenh khong lap lai duoc (bam nut nguon TV) ma da gui di roi thi khong gui lai duong khac."""
        args = data if data is not None else params
        if self.ble and self.ble.connected:
            try:
                return await self._via_ble(path, args, read)
            except BleError as e:
                if e.sent and not idempotent:
                    raise Esp32Error(f"{e}, lệnh có thể đã phát") from e
        try:
            out = await self._wifi(path, params, data, idempotent, read)
            self.via = "WiFi"
            return out
        except Esp32Offline as e:
            if not self.ble or not await self.ble.connect(max_age=15):
                raise Esp32Offline(f"{e}" + (f"; Bluetooth: {self.ble.error}" if self.ble else "")) from e
        try:
            return await self._via_ble(path, args, read)
        except BleError as e:
            raise Esp32Error(str(e)) from e

    async def _wifi(self, path: str, params: dict | None = None, data: dict | None = None,
                   idempotent: bool = True, read: float | None = None) -> dict:
        """GET (hoac POST form khi co data). idempotent=False (bam nut TV: nguon la bat/tat xoay vong):
        chi gui lai khi chua ket noi duoc, khong gui lai khi ESP32 da nhan lenh ma tra loi cham."""
        last: Exception | None = None
        for i, timeout in enumerate(ATTEMPTS):
            last_try = i == len(ATTEMPTS) - 1
            if read:
                timeout = httpx.Timeout(read, connect=timeout.connect)
            try:
                # Lan cuoi: phan giai lai ten .local (ESP32 co the da doi IP).
                base = await self._base(refresh=last_try and self._ip is not None)
                if data is None:
                    r = await self.client.get(base + path, params=params, timeout=timeout)
                else:
                    r = await self.client.post(base + path, data=data, timeout=timeout)
            except (httpx.ConnectError, httpx.ConnectTimeout, OSError) as e:
                last = e                                  # lenh chua toi ESP32: gui lai an toan
                continue
            except httpx.HTTPError as e:
                last = e
                if idempotent:
                    continue
                raise Esp32Error(f"ESP32 trả lời chậm ({type(e).__name__}), lệnh có thể đã phát") from e
            if r.status_code in (400, 404):
                try:
                    msg = r.json().get("msg")
                except ValueError:
                    msg = None
                self._check(r.status_code, msg)
            try:
                r.raise_for_status()
                out = r.json()
            except (httpx.HTTPError, ValueError) as e:
                last = e
                if idempotent:
                    continue
                raise Esp32Error(f"ESP32 trả lời lỗi: {e}") from e
            if i:
                log.info("ESP32 %s: lan %d moi duoc (lan truoc: %s)", path, i + 1, type(last).__name__)
            return out
        raise Esp32Offline(f"Không kết nối được ESP32 ({self.host}): {last}")

    @property
    def address(self) -> str:
        return "Bluetooth" if self.via == "Bluetooth" else (self._ip or self.host)

    async def state(self) -> dict:
        return await self._get("/state")

    async def sensor(self) -> dict:
        return await self._get("/sensor")

    async def info(self) -> dict:
        return await self._get("/info")

    async def set(self, mode=None, temp=None, fan=None, swing=None, act=None) -> dict:
        """Doi cai dat. act = 'on' / 'off' de bam nut nguon. Tra ve {'msg':..., 'state':...}."""
        params = {"mode": mode, "temp": temp, "fan": fan, "act": act}
        params = {k: v for k, v in params.items() if v is not None}
        if swing is not None:
            params["swing"] = "1" if swing else "0"
        return await self._get("/ac", params)

    # ---- Hen gio (ESP32 tu giu gio, PC tat van chay) ----
    async def timer_set(self, tid: str, seconds: float, act: str | None = None,
                        raw: list[int] | None = None, khz: int = 38) -> dict:
        data = {"id": tid, "in": max(0, round(seconds))}
        data.update({"raw": ",".join(str(int(x)) for x in raw), "khz": khz} if raw else {"act": act})
        return await self._get("/timer", data=data, read=2.0)      # cung id thi thay cai cu: gui lai an toan

    async def timer_del(self, tid: str) -> dict:
        return await self._get("/timer/del", {"id": tid})

    async def timers(self) -> dict:
        return await self._get("/timers")

    # ---- Hoc / phat ma remote khac ----
    async def learn_start(self, ms: int = 15000) -> dict:
        return await self._get("/learn", {"ms": ms})

    async def learn_result(self) -> dict:
        return await self._get("/learn/result", read=2.0)   # ket qua co day xung tho (~5 KB)

    async def learn_stop(self) -> dict:
        return await self._get("/learn/stop")

    async def send_code(self, code: dict, times: int = 1, echo: bool = False) -> dict:
        """Phat ma da hoc: theo giao thuc neu thu vien biet (dung thoi gian chuan, tu lap khung nhu
        remote that), khong thi phat day xung tho da do."""
        times = max(1, min(10, int(times)))
        read = 1.5 + times * 0.4                  # ESP32 phat xong moi tra loi
        extra = {"times": times, **({"echo": 1} if echo else {})}
        if code.get("proto") not in (None, "", "UNKNOWN") and (code.get("value") or code.get("state")):
            data = {"proto": code["proto"], **extra}
            if code.get("state"):
                data["state"] = code["state"]
            else:
                data.update(value=code["value"], bits=code.get("bits") or 0)
            try:
                return await self._get("/send", data=data, idempotent=False, read=read)
            except Esp32Rejected:
                if not code.get("raw"):
                    raise
                log.info("ESP32 khong phat duoc %s, phat day xung tho", code["proto"])
        if not code.get("raw"):
            raise Esp32Error("Nút này chưa có mã")
        raw = held_frames([int(x) for x in code["raw"]])
        data = {"raw": ",".join(map(str, raw)), "khz": code.get("khz", 38), **extra}
        return await self._get("/send", data=data, idempotent=False, read=read)

    async def send_raw(self, parts: list[list[int]], khz: int = 38) -> dict:
        """Phat day xung tho do PC tao (lenh dieu hoa tu irtool); day dai thi phat tung khung lien nhau."""
        res = {}
        for raw in parts:
            data = {"raw": ",".join(str(int(x)) for x in raw), "khz": khz}
            res = await self._get("/send", data=data, idempotent=False, read=2.0)
        return res

    async def close(self):
        if self.ble:
            await self.ble.close()
        await self.client.aclose()

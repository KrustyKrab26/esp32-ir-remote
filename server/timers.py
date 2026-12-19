"""Hen gio bat/tat dieu hoa. ESP32 la ben chay lenh (tu giu gio, PC ngu hay tat may cung khong sao);
PC giu ban sao trong data/timers.json de: nap lai khi ESP32 vua mat dien, va tu phat neu ESP32 chua giu duoc
(firmware cu, hoac dang mat ket noi luc hen). Moi hen gio chi chay 1 lan.
"""
import asyncio
import json
import logging
import os
import time
import uuid
from pathlib import Path

from esp32 import Esp32Error, Esp32NoFeature, Esp32Rejected

log = logging.getLogger("timers")

MAIN = "main"                   # may lanh chinh; dieu hoa khac thi target = id trong remotes.json
SYNC_S = 30
LATE_S = 600                    # tre qua 10 phut thi thoi, khong tu nhien tat/bat nua
GRACE_S = 5                     # ESP32 giu hen: cho no chay xong roi moi hoi ket qua


class Timers:
    def __init__(self, path, esp, remotes, encode, fire):
        """encode(dev, power) -> (raw, khz); fire(target, power): phat lenh ngay tu PC."""
        self.path = Path(path)
        self.esp, self.remotes, self._encode, self._fire = esp, remotes, encode, fire
        self.items: list[dict] = []
        self.foreign: list[dict] = []       # hen dat tu trang web cua ESP32 (192.168.4.1)
        self.device = ""                    # ok | old (firmware chua co hen gio) | offline
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._synced = -1e9
        self._zombies: set[str] = set()     # da huy o PC nhung chua xoa duoc tren ESP32
        try:
            self.items = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def name(self, target: str) -> str | None:
        if target == MAIN:
            return "Máy lạnh"
        d = self.remotes.get(target)
        return d["name"] if d and d.get("ac") else None

    def public(self) -> list[dict]:
        now = time.time()
        out = [{"id": i["id"], "target": i["target"], "name": self.name(i["target"]), "action": i["action"],
                "at": i["at"], "left": max(0, round(i["at"] - now)), "on_device": i.get("boot") is not None}
               for i in self.items + self.foreign if self.name(i["target"])]
        return sorted(out, key=lambda x: x["at"])

    # ---- Dat / huy ----
    async def add(self, target: str, action: str, at: float) -> tuple[dict, bool]:
        """Moi may chi 1 hen tat + 1 hen bat: hen moi thay hen cu. -> (hen gio, co thay cai cu khong)"""
        async with self._lock:
            old = [i for i in self.items + self.foreign if i["target"] == target and i["action"] == action]
            it = {"id": uuid.uuid4().hex[:8], "target": target, "action": action, "at": at, "boot": None}
            self.items = [i for i in self.items if i not in old] + [it]
            self.foreign = [i for i in self.foreign if i not in old]
            self._save()
            await self._drop(old)
            await self._sync()
        self._wake.set()
        log.info("[hen gio] %s %s luc %s (%s)", action, self.name(target), time.strftime("%H:%M:%S", time.localtime(at)),
                 "ESP32 giu" if it["boot"] is not None else "PC giu")
        return it, bool(old)

    async def cancel(self, match) -> list[dict]:
        async with self._lock:
            gone = [i for i in self.items + self.foreign if match(i)]
            self.items = [i for i in self.items if i not in gone]
            self.foreign = [i for i in self.foreign if i not in gone]
            self._save()
            await self._drop(gone)
        if gone:
            log.info("[hen gio] huy %d cai", len(gone))
        return gone

    async def _drop(self, items: list[dict]):
        """Xoa tren ESP32. Khong goi duoc thi ghi lai, lan doi chieu sau xoa tiep."""
        for i in items:
            if i.get("boot") is None and not i.get("foreign"):
                continue
            try:
                await self.esp.timer_del(i["id"])
            except Esp32Error:
                self._zombies.add(i["id"])

    def still_on_device(self, items: list[dict]) -> bool:
        return any(i["id"] in self._zombies for i in items)

    async def refresh_payload(self, target: str):
        """Dieu hoa khac vua doi nhiet do/che do: ma hen "bat" tren ESP32 phai theo cai dat moi."""
        async with self._lock:
            hit = [i for i in self.items if i["target"] == target and i.get("boot") is not None]
            for i in hit:
                i["stale"] = True
            if hit:
                await self._sync()

    # ---- Doi chieu voi ESP32 ----
    async def sync(self, max_age: float = 0.0):
        if time.monotonic() - self._synced < max_age:
            return
        async with self._lock:
            await self._sync()

    async def _sync(self):
        self._synced = time.monotonic()
        try:
            dev = await self.esp.timers()
            self.device = "ok"
        except Esp32NoFeature:
            self.device, dev = "old", None
            for it in self.items:                   # nap nham ban cu: khong ai giu gio nua, PC lo
                it["boot"] = None
        except Esp32Error:
            self.device, dev = "offline", None
        before = json.dumps(self.items)
        if dev:
            await self._reconcile(dev)
        for it in list(self.items):
            late = time.time() - it["at"]
            if it.get("boot") is not None:          # ESP32 dang giu: no se tu chay
                if late > LATE_S:
                    self._done(it, "qua gio, khong hoi duoc ESP32")
            elif late >= 0:
                await self._fire_here(it, late)
        if json.dumps(self.items) != before:
            self._save()

    async def _reconcile(self, dev: dict):
        boot, fired = dev.get("boot"), set(dev.get("fired") or [])
        there = {t["id"]: t for t in dev.get("timers") or []}
        for zid in list(self._zombies):
            try:
                if zid in there:
                    await self.esp.timer_del(zid)
                    there.pop(zid)
                self._zombies.discard(zid)
            except Esp32Error:
                pass
        for it in list(self.items):
            if it["id"] in fired:
                self._done(it, "ESP32 da phat")
            elif it["id"] in there:
                it["boot"] = boot
            elif it.get("boot") == boot and boot is not None:
                self._done(it, "da huy tren ESP32", ran=False)
            else:
                it["boot"] = None                   # ESP32 vua khoi dong lai / chua nap lan nao
        now = time.time()
        mine = {i["id"] for i in self.items}
        self.foreign = [{"id": t["id"], "target": MAIN, "action": t["act"], "at": now + t["left"], "boot": boot,
                         "foreign": True} for t in there.values() if t["id"] not in mine and t.get("act") in ("on", "off")]
        for it in self.items:
            if it["at"] > now and (it.get("boot") is None or it.get("stale")):
                await self._push(it, boot)

    async def _push(self, it: dict, boot):
        try:
            if it["target"] == MAIN:
                await self.esp.timer_set(it["id"], it["at"] - time.time(), act=it["action"])
            else:
                raw, khz = await self._encode(it["target"], it["action"] == "on")
                await self.esp.timer_set(it["id"], it["at"] - time.time(), raw=raw, khz=khz)
            it["boot"] = boot
            it.pop("stale", None)
        except (Esp32Rejected, ValueError) as e:
            log.warning("[hen gio] ESP32 khong nhan: %s", e)
        except Esp32Error as e:
            log.info("[hen gio] chua nap duoc xuong ESP32: %s", e)

    def _done(self, it: dict, why: str, ran: bool = True):
        if it in self.items:
            self.items.remove(it)
        if ran and it["target"] != MAIN:            # dieu hoa khac: PC phai tu nho trang thai
            d = self.remotes.get(it["target"])
            if d and d.get("ac") and d.get("state"):
                self.remotes.set_ac_state(it["target"], {**d["state"], "power": it["action"] == "on"})
        log.info("[hen gio] %s %s: %s", it["action"], self.name(it["target"]), why)

    async def _fire_here(self, it: dict, late: float):
        if late > LATE_S or not self.name(it["target"]):
            self._done(it, "bo qua (tre qua 10 phut)", ran=False)
            return
        try:
            await self._fire(it["target"], it["action"] == "on")
            self._done(it, f"PC phat (tre {late:.0f} s)", ran=False)     # _fire da cap nhat trang thai
        except (Esp32Error, ValueError) as e:
            log.warning("[hen gio] PC chua phat duoc, thu lai: %s", e)

    async def run(self):
        while True:
            wait = SYNC_S
            if self.items or self._zombies:
                try:
                    await self.sync()
                except Exception:
                    log.exception("[hen gio] loi")
                now = time.time()
                for i in self.items:
                    due = i["at"] + (GRACE_S if i.get("boot") is not None else 0) - now
                    wait = min(wait, max(0.05, due) if due > 0 else 5)
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), wait)
            except asyncio.TimeoutError:
                pass

"""Thu bo hen gio + khung goi Bluetooth voi ESP32 gia trong bo nho (khong can server).
Chay: .venv313\\Scripts\\python.exe tests\\test_timers.py"""
import asyncio
import hashlib
import hmac
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ble_link  # noqa: E402
import timers as T  # noqa: E402
from esp32 import Esp32, Esp32Error, Esp32NoFeature, Esp32Offline  # noqa: E402


class Esp:
    def __init__(self):
        self.tm, self.fired, self.boot, self.mode, self.acts = {}, [], 1, "ok", []

    def _up(self):
        if self.mode == "offline":
            raise Esp32Offline("x")
        if self.mode == "old":
            raise Esp32NoFeature("x")

    def tick(self):
        for k, (at, act) in list(self.tm.items()):
            if time.time() >= at:
                del self.tm[k]
                self.fired.append(k)
                self.acts.append(act)

    async def timers(self):
        self._up()
        self.tick()
        return {"boot": self.boot, "fired": list(self.fired),
                "timers": [{"id": k, "act": a, "left": at - time.time()} for k, (at, a) in self.tm.items()]}

    async def timer_set(self, tid, sec, act=None, raw=None, khz=38):
        self._up()
        self.tm[tid] = (time.time() + sec, act or "raw")

    async def timer_del(self, tid):
        self._up()
        self.tm.pop(tid, None)


class Rem:
    d = {"id": "pk", "name": "Điều hòa phòng khách", "ac": {"proto": "X"}, "state": {"power": True, "temp": 25}}

    def get(self, i):
        return self.d if i == "pk" else None

    def set_ac_state(self, i, s):
        self.d["state"] = s


def make(esp, path=None):
    pc = []

    async def enc(target, power):
        return [1, 2, 3], 38

    async def fire(target, power):
        if esp.mode == "offline":
            raise Esp32Error("x")
        pc.append((target, power))
    return T.Timers(path or Path(tempfile.mkdtemp()) / "t.json", esp, Rem(), enc, fire), pc


async def main():
    # ESP32 giu gio va tu chay, PC khong phat them
    e = Esp(); t, pc = make(e)
    it, rep = await t.add("main", "off", time.time() + 0.2)
    assert it["boot"] == 1 and not rep and len(e.tm) == 1
    await asyncio.sleep(0.3); await t.sync()
    assert e.acts == ["off"] and not pc and not t.items
    # hen moi thay hen cu, huy xoa ca tren ESP32
    await t.add("main", "off", time.time() + 100)
    _, rep = await t.add("main", "off", time.time() + 200)
    assert rep and len(e.tm) == 1 and len(t.items) == 1
    await t.add("main", "on", time.time() + 50); assert len(e.tm) == 2
    await t.cancel(lambda i: True); assert not e.tm and not t.items
    # ESP32 mat dien: nap lai; PC khoi dong lai: van nho
    it, _ = await t.add("main", "off", time.time() + 100)
    e.tm.clear(); e.boot = 2
    t2, pc2 = make(e, t.path); await t2.sync()
    assert it["id"] in e.tm and t2.items[0]["boot"] == 2
    # huy ngay tren trang web cua ESP32: PC khong nap lai
    e.tm.clear(); await t2.sync(); assert not t2.items and not e.tm
    # hen dat tu trang web ESP32 hien tren app va huy duoc tu app
    await e.timer_set("web", 60, act="off"); await t2.sync()
    assert [i["id"] for i in t2.public()] == ["web"]
    await t2.cancel(lambda i: i["id"] == "web"); assert not e.tm
    # ESP32 mat dien dung luc den gio, noi lai sau 1 phut: PC phat bu; qua 10 phut: bo
    it, _ = await t2.add("main", "off", time.time() + 100)
    e.tm.clear(); e.boot = 3; it["at"] = time.time() - 60
    await t2.sync(); assert not t2.items and pc2 == [("main", False)]
    e4 = Esp(); t4, pc4 = make(e4); it, _ = await t4.add("main", "off", time.time() + 100)
    e4.tm.clear(); e4.boot = 9; it["at"] = time.time() - 700; await t4.sync(); assert not pc4 and not t4.items
    # firmware cu: PC tu phat dung gio
    e = Esp(); e.mode = "old"; t, pc = make(e); run = asyncio.create_task(t.run())
    it, _ = await t.add("main", "off", time.time() + 0.4); assert it["boot"] is None and t.device == "old"
    await asyncio.sleep(0.8); assert pc == [("main", False)] and not t.items, pc
    run.cancel()
    # nap nham firmware cu khi dang co hen: PC nhan lai viec
    e = Esp(); t, pc = make(e); it, _ = await t.add("main", "off", time.time() + 0.2)
    e.mode = "old"; await t.sync(); assert it["boot"] is None
    await asyncio.sleep(0.3); await t.sync(); assert pc == [("main", False)]
    # mat ket noi luc hen, noi lai thi nap xuong; huy luc mat ket noi: xoa khi noi lai
    e = Esp(); e.mode = "offline"; t, pc = make(e)
    it, _ = await t.add("main", "off", time.time() + 50); assert it["boot"] is None
    e.mode = "ok"; await t.sync(); assert it["id"] in e.tm
    e.mode = "offline"; gone = await t.cancel(lambda i: True); assert t.still_on_device(gone)
    e.mode = "ok"; await t.sync(); assert not e.tm and not t.still_on_device(gone)
    # dieu hoa khac: ESP32 phat xong thi PC ghi trang thai tat
    t, pc = make(e); await t.add("pk", "off", time.time() + 0.1)
    await asyncio.sleep(0.2); await t.sync(); assert Rem.d["state"] == {"power": False, "temp": 25} and not pc

    # ---- Bluetooth: gia lap phia ESP32 theo dung giao thuc trong ac_remote.ino ----
    class Fake:
        mtu_size = 23; is_connected = True; buf = b""; nonce = "ab" * 16; authed = False; mute = False; log = []

        async def write_gatt_char(self, ch, data, response):
            assert len(data) <= 20
            self.buf += data
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                rid, rest = line.decode().split(" ", 1)
                path, _, q = rest.partition("?")
                self.log.append(path)
                if path == "hello":
                    code, out = 200, {"nonce": self.nonce}
                elif path == "auth":
                    self.authed = q[2:] == hmac.new(b"pw", self.nonce.encode(), hashlib.sha256).hexdigest()
                    code, out = (200 if self.authed else 401), {}
                elif not self.authed:
                    code, out = 401, {}
                elif path == "/cu":
                    code, out = 404, {}
                else:
                    code, out = 200, {"q": q, "msg": "Đã tắt máy lạnh"}
                body = json.dumps(out, ensure_ascii=False).encode()
                f = b"%s %d %d %s\n" % (rid.encode(), code, len(body), body)
                if not self.mute:
                    for i in range(0, len(f), 7):
                        link._on_notify(None, bytearray(f[i:i + 7]))

        async def disconnect(self):
            pass
    link = ble_link.BleLink("pw"); link.client = Fake()
    _, h = await link._exchange("hello", {}, 1)
    assert (await link._exchange("/state", {}, 1))[0] == 401
    mac = hmac.new(b"pw", h["nonce"].encode(), hashlib.sha256).hexdigest()
    assert (await link._exchange("auth", {"h": mac}, 1))[0] == 200
    link.ready = True
    raw = ",".join(["560"] * 600)
    code, out = await link.request("/send", {"raw": raw, "khz": 38})
    assert code == 200 and out["q"] == f"raw={raw}&khz=38"
    esp = Esp32("http://127.0.0.1:9", link)            # WiFi khong co: moi lenh di qua Bluetooth
    assert (await esp.set(act="off"))["msg"] == "Đã tắt máy lạnh" and esp.address == "Bluetooth"
    try:
        await esp._get("/cu"); raise SystemExit("phai bao firmware cu")
    except Esp32NoFeature:
        pass
    link.client.mute = True; n = len(link.client.log)  # da gui ma khong thay tra loi: nut nguon TV khong duoc gui lai
    try:
        await esp.send_raw([[1, 2]]); raise SystemExit("phai bao loi")
    except Esp32Error as ex:
        assert "có thể đã phát" in str(ex) and len(link.client.log) == n + 1
    print("OK het")


asyncio.run(main())

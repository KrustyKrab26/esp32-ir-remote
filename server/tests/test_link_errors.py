"""Loi tung lam ban log / may chieu khong nhan. Chay: .venv313\\Scripts\\python.exe tests\\test_link_errors.py"""
import asyncio
import gc
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ble_link import BleError, BleLink          # noqa: E402
from esp32 import held_frames                   # noqa: E402

# Khung Kaseikyo 56 bit (gia tri bat ky, khong phai ma that cua thiet bi nao)
KASEIKYO = [3530, 1728] + [464, 413, 464, 1277] * 28 + [464]
NEC = [9000, 4500] + [560, 560, 560, 1690] * 16 + [560]


def test_frames():
    out = held_frames(KASEIKYO)
    n = len(KASEIKYO)
    assert len(out) == 3 * n + 2 and out[:n] == out[n + 1:2 * n + 1] == out[2 * n + 2:] == KASEIKYO
    assert sum(KASEIKYO) + out[n] == 130_000 and max(out) < 65536
    assert held_frames(NEC) is NEC              # TV: khong lap, keo thanh bam nhieu lan
    assert held_frames(KASEIKYO[:40] + [464]) != []


async def test_lost_while_writing():
    seen = []
    asyncio.get_running_loop().set_exception_handler(lambda _l, ctx: seen.append(ctx["message"]))
    link = BleLink("x")

    class Client:
        mtu_size, is_connected = 517, True

        async def write_gatt_char(self, *_a, **_k):
            link._on_lost(self)                 # dut dung luc dang ghi
            raise OSError("Unreachable")

        async def disconnect(self):
            pass

    link.client, link.ready = Client(), True
    try:
        await link.request("state")
        raise AssertionError("phai bao loi")
    except BleError:
        pass
    gc.collect()
    await asyncio.sleep(0)
    assert not seen, seen


test_frames()
asyncio.run(test_lost_while_writing())
print("OK het")

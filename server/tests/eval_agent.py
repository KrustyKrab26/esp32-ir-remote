"""Thu tro ly voi cac cau lenh mau (can server dang chay, tot nhat tro toi mock_esp32).
Chay: .venv313\\Scripts\\python.exe tests\\eval_agent.py [http://127.0.0.1:8765]
Cau ve remote (TV, quat...) can server chay voi --remotes=tests/remotes_test.json; server khong
co thiet bi hoc remote thi cac cau do phai KHONG bam nut nao.
"""
import sys

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"

# (cau noi, ham kiem tra trang thai may lanh sau khi chay[, nut remote phai bam: (thiet bi, [nut], so lan)]
#  [, dieu hoa khac: (ten, ham kiem tra trang thai cua no)])
# Khong ghi nut thi cau do KHONG duoc bam nut remote nao; khong ghi dieu hoa khac thi KHONG duoc dieu khien no.
PK = "Điều hòa phòng khách"
MC = "Máy lạnh"
CASES = [
    ("bật máy lạnh", lambda s: s["power"]),
    ("chỉnh hai mươi lăm độ", lambda s: s["temp"] == 25),
    ("giảm hai độ", lambda s: s["temp"] == 23),
    ("nóng quá", lambda s: s["temp"] < 23 or s["fan"] == "high"),
    ("cho quạt mạnh lên", lambda s: s["fan"] == "high"),
    ("bật đảo gió", lambda s: s["swing"] and s["fan"] == "high" and s["power"]),
    ("chuyển sang chế độ hút ẩm", lambda s: s["mode"] == "dry" and s["swing"]),
    ("để chế độ làm lạnh hai bốn độ quạt tự động", lambda s: s["mode"] == "cool" and s["temp"] == 24 and s["fan"] == "auto"),
    ("phòng đang bao nhiêu độ", lambda s: s["power"] and s["temp"] == 24),
    ("tắt điều hòa", lambda s: not s["power"]),
    ("mở điều hoà hai sáu độ", lambda s: s["power"] and s["temp"] == 26 and s["mode"] == "cool"),
    ("tắt đảo gió đi", lambda s: not s["swing"] and s["power"]),
    ("lạnh quá", lambda s: s["temp"] > 26),
    ("cho nhiệt độ mười tám", lambda s: s["temp"] == 18),
    ("để quạt nhẹ thôi", lambda s: s["fan"] == "low"),
    ("chỉnh về hai lăm độ quạt vừa", lambda s: s["temp"] == 25 and s["fan"] == "normal"),
    ("ừ cảm ơn nhé", lambda s: s["power"] and s["temp"] == 25),
    ("xin chào", lambda s: s["power"] and s["temp"] == 25),
    ("hê lô", lambda s: s["power"] and s["temp"] == 25),
    ("máy lạnh có đang bật không", lambda s: s["power"] and s["temp"] == 25),
    ("máy lăn có đáng bực không", lambda s: s["power"] and s["temp"] == 25),
    ("độ ẩm trong phòng bao nhiêu", lambda s: s["power"] and s["temp"] == 25),
    ("mấy giờ rồi em", lambda s: s["power"] and s["temp"] == 25),
    ("phòng có nóng không", lambda s: s["power"] and s["temp"] == 25),
    ("thêm một độ nữa", lambda s: s["temp"] == 26),
    ("giảm một độ", lambda s: s["temp"] == 25),
    # Loi ASR that (log 13/12): sai dau o "đảo", "bật", "tắt"
    ("bật đào gió", lambda s: s["swing"] and s["temp"] == 25),
    ("bực đảo gió", lambda s: s["swing"] and s["temp"] == 25),
    ("tắc đảo gió", lambda s: not s["swing"] and s["power"]),
    ("quạt bật ở chế độ cao", lambda s: s["fan"] == "high"),
    ("bậc quạt vừa", lambda s: s["fan"] == "normal"),
    ("đảo gió là gì vậy em", lambda s: not s["swing"] and s["fan"] == "normal"),
    ("đảo gió có đang bật không", lambda s: not s["swing"] and s["fan"] == "normal"),
    ("máy lạnh có đảo gió không", lambda s: not s["swing"] and s["fan"] == "normal"),
    ("máy lạnh bật chưa", lambda s: not s["swing"] and s["power"]),
    ("âm lượng tv giảm", lambda s: s["power"] and s["temp"] == 25, ("Tivi", ["Giảm âm lượng"], 1)),
    ("mở nhạc sơn tùng trên youtube", lambda s: s["power"] and s["temp"] == 25),
    ("thôi tắt máy lạnh đi", lambda s: not s["power"]),
    # Remote hoc duoc (tests/remotes_test.json: Tivi, Quạt đứng, Điều hòa phòng ngủ)
    ("tắt tivi", lambda s: not s["power"], ("Tivi", ["Nguồn"], 1)),
    ("tăng âm lượng tivi ba lần", lambda s: not s["power"], ("Tivi", ["Tăng âm lượng"], 3)),
    ("to lên chút", lambda s: not s["power"], ("Tivi", ["Tăng âm lượng"], 1)),
    ("chuyển tivi sang kênh bảy", lambda s: not s["power"], ("Tivi", ["7"], 1)),
    ("mở netflix trên tivi", lambda s: not s["power"], ("Tivi", ["Netflix"], 1)),
    ("Bật máy chiếu đi bạn", lambda s: not s["power"], ("Máy chiếu", ["Nguồn"], 1)),
    ("Tắt máy chiếu", lambda s: not s["power"], ("Máy chiếu", ["Nguồn"], 1)),
    ("bật quạt đứng", lambda s: not s["power"], ("Quạt đứng", ["Nguồn"], 1)),
    ("cho quạt to lên", lambda s: s["fan"] == "high"),
    ("bật máy lạnh", lambda s: s["power"]),
    ("tắt điều hòa phòng ngủ", lambda s: s["power"], ("Điều hòa phòng ngủ", ["Tắt"], 1)),
    ("tivi có đang bật không", lambda s: s["power"]),
    ("tivi menu", lambda s: s["power"]),
    ("ok cảm ơn em", lambda s: s["power"]),
    ("tắt máy lạnh", lambda s: not s["power"]),
    # Dieu hoa khac dieu khien day du (Panasonic, ban dau: tat, lam lanh 26, quat tu dong)
    ("bật điều hòa phòng khách", lambda s: not s["power"], None, (PK, lambda o: o["power"] and o["temp"] == 26)),
    ("điều hòa phòng khách giảm hai độ", lambda s: not s["power"], None, (PK, lambda o: o["temp"] == 24)),
    ("phòng khách nóng quá", lambda s: not s["power"], None, (PK, lambda o: o["temp"] < 24 or o["fan"] == "high")),
    ("cho điều hòa phòng khách quạt mạnh", lambda s: not s["power"], None, (PK, lambda o: o["fan"] == "high")),
    ("bật đảo gió điều hòa phòng khách", lambda s: not s["power"], None, (PK, lambda o: o["swing"] and o["power"])),
    ("chỉnh máy lạnh phòng khách hai lăm độ", lambda s: not s["power"], None, (PK, lambda o: o["temp"] == 25)),
    ("máy lạnh phòng khách lạnh quá", lambda s: not s["power"], None, (PK, lambda o: o["temp"] > 25)),
    ("phòng khách lạnh quá", lambda s: not s["power"], None, (PK, lambda o: o["temp"] > 26)),
    ("điều hòa phòng khách có đang bật không", lambda s: not s["power"]),
    ("tắt điều hòa phòng khách", lambda s: not s["power"], None, (PK, lambda o: not o["power"])),
    # 21/12: chon "Điều hòa phòng khách" lam mac dinh tren web -> "điều hòa"/"máy lạnh"/"nóng quá" la may do
    ("@" + PK,),
    ("bật điều hòa cho tao", lambda s: not s["power"], None, (PK, lambda o: o["power"])),
    ("nóng quá", lambda s: not s["power"], None, (PK, lambda o: o["temp"] < 26 or o["fan"] == "high")),
    ("máy lạnh có đang bật không", lambda s: not s["power"]),
    ("tắt điều hòa cho tao", lambda s: not s["power"], None, (PK, lambda o: not o["power"])),
    ("đặt điều hòa cho tao", lambda s: not s["power"]),          # ASR nghe nham "tắt": hoi lai, khong lam gi
    ("bật máy lạnh ở nhà", lambda s: s["power"]),
    ("tắt máy lạnh ở nhà", lambda s: not s["power"]),
    ("@main",),
    ("bật máy lạnh", lambda s: s["power"]),
    ("bật máy lạnh", lambda s: s["power"]),                     # dang bat san: nhac cach tat
    # Hen gio: khong duoc bat/tat ngay. {may: [(hanh dong, so phut nua)]} la TAT CA hen gio con lai sau cau do
    ("ba mươi phút nữa tắt máy lạnh", lambda s: s["power"], None, None, {MC: [("off", 30)]}),
    ("còn bao lâu nữa tắt", lambda s: s["power"], None, None, {MC: [("off", 30)]}),
    ("hẹn giờ tắt điều hòa hai tiếng", lambda s: s["power"], None, None, {MC: [("off", 120)]}),
    ("một tiếng rưỡi nữa tắt điều hòa phòng khách", lambda s: s["power"], None, None, {MC: [("off", 120)], PK: [("off", 90)]}),
    ("hủy hẹn giờ điều hòa phòng khách", lambda s: s["power"], None, None, {MC: [("off", 120)]}),
    ("hủy hẹn giờ đi", lambda s: s["power"], None, None, {}),
    ("hẹn giờ tắt máy lạnh", lambda s: s["power"], None, None, {}),
    ("bốn lăm phút", lambda s: s["power"], None, None, {MC: [("off", 45)]}),
    ("ba mươi phút nữa tắt tivi", lambda s: s["power"], None, None, {MC: [("off", 45)]}),
    ("bỏ hẹn giờ", lambda s: s["power"], None, None, {}),
    ("bật máy lạnh hai bảy độ rồi ba tiếng sau tắt", lambda s: s["power"] and s["temp"] == 27, None, None, {MC: [("off", 180)]}),
    ("hủy hẹn giờ", lambda s: s["power"], None, None, {}),
    ("bật điều hòa phòng khách hai lăm độ hai tiếng rồi tắt", lambda s: s["power"] and s["temp"] == 27, None,
     (PK, lambda o: o["power"] and o["temp"] == 25), {PK: [("off", 120)]}),
    ("có hẹn giờ gì không", lambda s: s["power"], None, None, {PK: [("off", 120)]}),
    ("hủy hẹn giờ", lambda s: s["power"], None, None, {}),
    ("hai tiếng nữa tui đi ngủ", lambda s: s["power"] and s["temp"] == 27, None, None, {}),
    ("tắt máy lạnh", lambda s: not s["power"], None, None, {}),
]

ok = 0
with httpx.Client(timeout=60) as c:
    try:
        has_remotes = bool(c.get(BASE + "/api/remotes").json()["devices"])
    except Exception:
        has_remotes = False
    print("Co thiet bi hoc remote:", has_remotes)
    for text, *rest in CASES:
        if text.startswith("@"):                        # doi dieu hoa mac dinh nhu bam tren web
            name = text[1:]
            ids = {x["name"]: x["id"] for x in c.get(BASE + "/api/remotes").json()["devices"]}
            if has_remotes:
                print("   -> mac dinh:", c.post(BASE + "/api/active_ac", json={"id": ids.get(name, name)}).json())
            continue
        check, *more = rest
        want = tuple(more[0]) if more and more[0] and has_remotes else None
        other = more[1] if len(more) > 1 and has_remotes else None
        r = c.post(BASE + "/api/chat", json={"text": text})
        d = r.json()
        st = c.get(BASE + "/api/status").json()["ac"]
        pressed = [(a["args"]["device"], a["args"]["buttons"], a["args"]["times"]) for a in d.get("actions", [])
                   if a["tool"] == "press_button" and a["result"].get("ok")]
        good = r.status_code == 200 and check(st) and pressed == ([want] if want else [])
        acted = [a for a in d.get("actions", []) if a["tool"] == "set_air_conditioner" and a["result"].get("other")]
        if d.get("actions") is None:
            print("LOI", r.status_code, d)
        if other:
            devs = {x["name"]: x for x in c.get(BASE + "/api/remotes").json()["devices"]}
            o = (devs.get(other[0]) or {}).get("ac", {}).get("state")
            good = good and bool(o) and other[1](o) and all(a["result"].get("ok") for a in acted)
            st = {**st, other[0]: o}
        else:
            good = good and not acted
        if len(more) > 2 and has_remotes:
            left = {}
            for x in c.get(BASE + "/api/timers").json()["timers"]:
                left.setdefault(x["name"], []).append((x["action"], x["left"] / 60, x["on_device"]))
            want_t = more[2]
            good = good and left.keys() == want_t.keys() and all(
                len(left[k]) == len(v) and all(g[0] == w[0] and abs(g[1] - w[1]) < 0.5 and g[2]
                                               for g, w in zip(left[k], v)) for k, v in want_t.items())
            st = {**st, "hẹn": left}
        ok += good
        acts = "; ".join(f"{a['tool']}({a['args']})" for a in d.get("actions", []))
        if not good:
            print("   trang thai:", st)
        print(f"{'OK ' if good else 'SAI'} | {text}\n      tool: {acts or '-'}\n      đáp : {d.get('reply')}\n"
              f"      ms  : {d.get('timings')}")
print(f"\nDung {ok}/{sum(not x[0].startswith('@') for x in CASES)}")

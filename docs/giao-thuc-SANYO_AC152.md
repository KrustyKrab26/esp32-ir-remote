# Giao thức máy lạnh SANYO_AC152 (máy lạnh Sanyo/Aqua nhà mình)

Giải mã ngày 01/12/2026 từ remote thật, kiểm chứng khớp 13/13 mã bắt được.
Firmware dùng: `firmware/ac_remote/ac_remote.ino`.

## Khung tín hiệu

- Sóng mang 38 kHz. Header: mark ~3300 µs, space ~1725 µs.
- Mỗi bit: mark ~440 µs, space ~405 µs (bit 0) hoặc ~1290 µs (bit 1).
- 19 byte (152 bit), **gửi bit thấp trước** trong mỗi byte.
- Thư viện IRremoteESP8266 gửi được (`sendSanyoAc152`) nhưng thường từ chối giải mã
  khi ESP32 bật WiFi (lệch thời gian). Firmware tự giải mã: space > 850 µs là bit 1.

## Ý nghĩa từng byte

| Byte | Giá trị | Ý nghĩa |
|---|---|---|
| 0–4 | `40 00 14 80 4B` | Cố định |
| 5 | bit 7–6 | Chế độ: 0 = Quạt (hoặc Tự động, xem byte 6), 1 = Sưởi, 2 = Làm lạnh, 3 = Hút ẩm |
| 5 | bit 3–2 | Quạt: 0 = Tự động, 1 = Cao, 2 = Thấp, 3 = Vừa |
| 5 | bit 1–0 | Nút nguồn vừa bấm: 0 = không bấm, 1 = TẮT, 2 = BẬT |
| 6 | bit 6–0 | Nhiệt độ = (°C − 4) × 2. Ví dụ 26°C → `2C` |
| 6 | bit 7 | 1 = chế độ Tự động |
| 7 | `68` | Chưa rõ, giữ nguyên |
| 8 | `23` / `03` | Đang bật / đang tắt (bit `0x20`) |
| 9–12 | `00 68 00 00` | Chưa rõ, giữ nguyên |
| 13 | `08` / `0F` | Cánh gió: `08` đảo gió, `0F` dừng; `04`, `07` là vị trí cố định |
| 14–17 | `00 00 20 30` | Chưa rõ, giữ nguyên |
| 18 | | Byte kiểm tra = (tổng tất cả nibble của byte 0–17) − 8, lấy 8 bit thấp |

## Mã mẫu

| Trạng thái | 19 byte |
|---|---|
| Bật (nút nguồn), Làm lạnh 26°C, quạt Tự động, dừng gió | `40 00 14 80 4B 82 2C 68 23 00 68 00 00 0F 00 00 20 30 65` |
| Làm lạnh 26°C, quạt Tự động (đổi cài đặt) | `40 00 14 80 4B 80 2C 68 23 00 68 00 00 07 00 00 20 30 5B` |
| Sưởi 20°C | `40 00 14 80 4B 40 20 68 23 00 68 00 00 07 00 00 20 30 4B` |
| Tự động 24°C | `40 00 14 80 4B 00 A8 68 23 00 68 00 00 07 00 00 20 30 57` |
| Tắt (nút nguồn), quạt Cao | `40 00 14 80 4B 85 2C 68 03 00 68 00 00 04 00 00 20 30 5B` |

## Chưa giải mã

Hẹn giờ, chế độ ngủ, turbo/mạnh, các vị trí cánh gió cố định. Muốn thêm thì bắt mã
từng nút như cách đã làm (đổi một cài đặt mỗi lần) rồi so byte thay đổi.

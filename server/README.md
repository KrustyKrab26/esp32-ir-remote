# Trợ lý nhà (server trên PC)

```
Điện thoại (ở đâu cũng được) ──Tailscale (HTTPS)──► PC: app.py (FastAPI, cổng 8765)
                                                      ├─ App web: nút bấm + nút "Nói" + ô chat
                                                      ├─ ASR: khanhld/chunkformer-rnnt-large-vie (PyTorch CUDA, RTX 5060,
                                                      │       ~70 ms/câu: encoder GPU, tìm chữ RNN-T trên CPU)
                                                      ├─ LLM: LiquidAI/LFM3-1.7B Q8_0 (llama.cpp Vulkan, RTX 5060, ~0,2 s/câu)
                                                      ├─ TTS: VieNeu-TTS v3 Turbo, giọng nữ (tts_service.py, cổng 8767,
                                                      │       chạy bằng Python miniconda có sẵn gói vieneu, ONNX/CPU)
                                                      └─► ESP32 qua Bluetooth hoặc WiFi nhà ──IR──► máy lạnh,
                                                          TV, quạt, đèn... (remote đã học, mã lưu ở data/remotes.json)
```

Mỗi câu đi qua 2 bước:
1. LLM chọn lệnh (bật/tắt, nhiệt độ, quạt, đảo gió, bấm nút remote đã học...). Có lệnh → ESP32 phát IR →
   trả lời bằng câu mẫu kiểu "Ok, tui giảm xuống 25°C rồi nha" (lấy từ trạng thái thật, không để model 1.7B tự bịa).
2. Không có lệnh (chào hỏi, hỏi máy lạnh có bật không, độ ẩm, giờ, cảm ơn, nhờ việc chưa làm được) →
   LLM trả lời kiểu trò chuyện, xưng "tui", gọi "bạn", dựa trên trạng thái nhà + 3 lượt chat gần nhất. Câu nào có số
   không khớp số liệu thật thì bị thay bằng câu mẫu.

Câu trả lời được đọc bằng VieNeu-TTS và phát dần về điện thoại (PCM 24 kHz, tiếng đầu sau khoảng 0,3–0,5 s).
Đổi giọng hoặc tắt đọc trong phần Cài đặt của app; giọng mặc định đặt ở `tts_voice` trong `config.json`.

## Chạy

```powershell
.\start.ps1
```

Mở `http://127.0.0.1:8765` trên PC. Lần đầu mất khoảng 10 giây để nạp LLM lên GPU (dòng dưới chữ "Nhà mình" hết báo "Trợ lý đang khởi động").

- Nút bấm điều khiển máy lạnh không cần LLM: server gửi thẳng lệnh sang ESP32.
- Nút micro: chạm, nói, ngừng nói khoảng 1 giây là tự gửi (chạm lần nữa để gửi ngay, tối đa 12 giây).
  Hoặc gõ vào ô chat, hoặc chạm các gợi ý ngay trên ô chat.
- Server chỉ nghe ở `127.0.0.1`, máy khác không vào thẳng được. Ra ngoài nhà thì đi qua Tailscale.

## Bước 1: cho ESP32 vào WiFi nhà (làm 1 lần)

1. Điện thoại kết nối WiFi `IR-Remote` (mật khẩu bạn đặt trong `firmware/ac_remote/secrets.h`).
2. Mở `http://192.168.4.1/wifi`, bấm **Quét WiFi xung quanh**, chọn WiFi nhà (loại 2.4 GHz), nhập mật khẩu, bấm **Lưu và kết nối**.
3. Trang sẽ hiện địa chỉ IP trong mạng nhà. Từ giờ PC gọi ESP32 qua `http://ir-remote.local`.

Nếu PC không tìm thấy `ir-remote.local`, sửa `esp32_url` trong `config.json` thành IP mà trang `/wifi` hiện ra. Nên đặt IP cố định cho ESP32 trong trang quản lý router.

## Bước 2: gọi về nhà khi ra ngoài (Tailscale)

Tailscale là VPN riêng, miễn phí cho cá nhân. Không cần mở cổng router, vẫn chạy được khi nhà mạng dùng CGNAT, và chỉ thiết bị của bạn vào được.

1. Cài Tailscale trên PC (https://tailscale.com/download/windows) và đăng nhập.
2. Cài app Tailscale trên điện thoại, đăng nhập **cùng tài khoản**.
3. Trên trang quản trị https://login.tailscale.com/admin/dns: bật **MagicDNS** và **HTTPS Certificates**.
4. Trên PC chạy:
   ```powershell
   tailscale serve --bg 8765
   ```
   Lệnh này in ra địa chỉ dạng `https://ten-may.ten-tailnet.ts.net`.
5. Trên điện thoại (Tailscale đang bật), mở địa chỉ đó → menu trình duyệt → **Thêm vào màn hình chính**.
   Phải dùng HTTPS thì trình duyệt mới cho dùng micro.

## Lưu ý

- PC phải luôn bật: tắt chế độ Sleep khi cắm sạc (Settings → System → Power).
- Môi trường Python: `.venv313` (Python 3.13 từ miniconda; torch 2.11 bản CUDA 12.8 cho RTX 50xx,
  chunkformer cài `--no-deps` vì không cần deepspeed, thêm `audioop-lts` cho pydub trên Python 3.13).
- Model ASR có giấy phép CC BY 4.0. Không có GPU thì đặt `"asr_device": "cpu"` trong `config.json` (~110 ms/câu).
- Thử trợ lý mà không cần ESP32 thật:
  ```powershell
  .venv313\Scripts\python.exe tests\mock_esp32.py
  .venv313\Scripts\python.exe app.py --esp32=http://127.0.0.1:8790
  .venv313\Scripts\python.exe tests\eval_agent.py
  ```
  Câu về remote cần thêm `--remotes=tests\remotes_test.json` (tạo bằng `tests\make_remotes_test.py`) để không
  đụng vào remote thật đã học.
- Thử ASR: `tests\make_asr_wavs.py` tạo 42 câu lệnh bằng VieNeu (3 giọng, có nhiễu), `tests\eval_asr.py` chấm.
  ChunkFormer RNNT sai 13,0% số từ, model cũ (Zipformer 30M) sai 18,6%.

## ESP32 chạy độc lập và Bluetooth

ESP32 chỉ cần nguồn 5V (củ sạc, sạc dự phòng), không cần cắm vào PC. Những việc này chạy được khi PC tắt:
hẹn giờ đã đặt, nút BOOT (bật/tắt), theo dõi remote thật, và trang điều khiển `http://192.168.4.1`
(điện thoại vào WiFi `IR-Remote`), có cả hẹn giờ tắt.

PC chỉ cần khi dùng trợ lý hoặc remote của thiết bị khác. Server tự tìm và nối ESP32 qua Bluetooth LE (`ble_link.py`), không cần
ghép đôi trong Windows, chỉ cần **bật Bluetooth trên PC**. Thứ tự: Bluetooth nếu đang nối, không thì WiFi nhà.
Nối lại tự động (thử lại sau 20-60 giây). Mỗi lần nối, PC phải chứng minh biết mật khẩu (`ble_key` trong `config.json`, giống
`kApPass` trong firmware) bằng HMAC nên mật khẩu không bị gửi đi; dữ liệu lệnh thì không mã hóa.
Xóa `ble_key` thì server chỉ dùng WiFi.

Sạc dự phòng: nhiều cục tự ngắt khi dòng quá nhỏ. Nếu ESP32 tắt sau vài chục giây thì dùng củ sạc, hoặc cục có chế độ dòng nhỏ.

Biên dịch/nạp: FQBN `esp32:esp32:esp32:UploadSpeed=115200,PartitionScheme=min_spiffs`, thư viện NimBLE-Arduino 2.3.9.

## Nhật ký và kiểm tra

- `logs/server.log` (tự xoay, giữ 4 file 1 MB). Server chạy thử với `--esp32=` hoặc `--port=` ghi riêng vào `logs/server-test.log`.
- Kiểm tra nhanh, không cần mạch: `tests\test_link_errors.py` (Bluetooth lỗi giữa chừng, phát lặp khung), `tests\test_timers.py`,
  `tests\test_timer_text.py`. `tests\eval_agent.py` chấm trợ lý trên server chạy thử.

## Hẹn giờ bật/tắt điều hòa

- App: chọn điều hòa ở đầu thẻ rồi bấm nút **Hẹn giờ**.
- Trợ lý: "30 phút nữa tắt máy lạnh", "11 giờ rưỡi đêm tắt điều hòa phòng ngủ", "bật máy lạnh 26 độ 2 tiếng rồi tắt",
  "6 giờ sáng bật, 8 giờ tắt", "còn bao lâu nữa tắt", "hủy hẹn giờ". Câu hẹn giờ xử lý bằng luật (`timer_text.py`), không qua LLM.
- Mỗi máy giữ 1 hẹn tắt và 1 hẹn bật, trong vòng 24 tiếng; hẹn mới thay hẹn cũ. Chạy 1 lần, không lặp hằng ngày.
- ESP32 giữ giờ (tối đa 8 hẹn, trong RAM). Mất điện thì ESP32 quên, server thấy `boot` đổi sẽ nạp lại; nếu lúc đó PC
  cũng tắt thì hẹn giờ không chạy. Bản sao ở `data/timers.json`. Trễ quá 10 phút thì bỏ.
- Thử: `tests\test_timer_text.py` (45 câu), `tests\test_timers.py` (đồng bộ, mất điện, Bluetooth giả lập).

## Học remote TV, quạt, đèn... (mục Thiết bị khác trong app)

1. Bấm **Thêm** ở mục Thiết bị khác, chọn loại và đặt tên (trợ lý hiểu theo tên này: "tắt tivi",
   "tăng âm lượng tivi 3 lần", "chuyển tivi sang kênh 7", "bật quạt đứng").
2. Chọn nút cần học (hoặc tự đặt tên), chĩa remote thật vào mắt thu của mạch ESP32 (5–30 cm), bấm 1 lần.
3. Bấm thử. Nút đã học hiện thành bàn phím ảo, bấm trên điện thoại là ESP32 phát.

ESP32 giải mã được giao thức (NEC, Samsung, Sony, LG, Daikin...) thì phát lại đúng chuẩn; không thì phát lại
dãy xung đo được (đã lọc rung do WiFi). Remote họ Kaseikyo/Panasonic (nhiều máy chiếu) được phát 3 khung liền nhau
như khi bấm remote thật, vì 1 khung lẻ thì máy hay bỏ qua. Remote điều hòa gửi cả trạng thái mỗi lần bấm, nên mỗi nút học được là
một trạng thái cố định (đặt tên kiểu "Lạnh 26 độ"). Đèn LED phát IR phải nhìn thấy thiết bị đó.
Tivi không báo lại trạng thái (IR một chiều), nên "tắt tivi" chỉ là bấm nút nguồn.

## Điều hòa khác: điều khiển đầy đủ (không cần nạp lại ESP32)

Chọn loại **Điều hòa khác**, đặt tên riêng (vd. "Điều hòa phòng ngủ"), rồi bấm **1 nút bất kỳ** trên remote.
Nếu là 1 trong ~63 giao thức mà thư viện IRremoteESP8266 tạo được lệnh (Daikin, Panasonic, LG, Samsung, Toshiba,
Mitsubishi, Gree, Midea/Coolix, Sharp, Hitachi, Fujitsu, Carrier, Haier, TCL...), app thêm máy đó vào thẻ điều hòa, điều khiển đầy đủ
(bật tắt, 16–30°C, chế độ, quạt, đảo gió) và trợ lý hiểu "tắt điều hòa phòng ngủ", "điều hòa phòng ngủ 25 độ",
"phòng ngủ lạnh quá". Giao thức khác (vd. SANYO_AC152 của máy chính) thì quay về học từng nút.

Cách làm: thư viện IR được build thành `..\tools\irtool\irtool.exe` chạy trên PC (chế độ UNIT_TEST, bộ ghi
xung thay ở `tools\irtool\shim\IRsend_test.h`). Lúc học, irtool nhận giao thức/model/trạng thái từ dãy xung
ESP32 bắt được; lúc điều khiển, irtool tạo dãy xung cho trạng thái mới và ESP32 chỉ phát xung thô qua `/send`
(tối đa 1024 nhịp, lệnh dài nhất ~850). Build lại: `pwsh -File ..\tools\irtool\build.ps1` (g++ MSYS2 ucrt64, ~6 s).
Trạng thái của điều hòa khác là theo lệnh server gửi gần nhất; ai bấm remote thật thì server không biết.

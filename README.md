# IR-Remote: remote hồng ngoại ESP32 + trợ lý nhà nói tiếng Việt

Điều khiển máy lạnh, TV, quạt... bằng điện thoại, giọng nói hoặc chat. ESP32 phát tín hiệu hồng ngoại; PC Windows chạy trợ lý
(nhận giọng nói, LLM, đọc câu trả lời) ngay trên máy, không dùng API trả phí hay dịch vụ đám mây nào.

- Điều khiển máy lạnh Sanyo/Aqua (giao thức SANYO_AC152 tự giải mã), đồng bộ khi bấm remote thật.
- Nhận ra và điều khiển đầy đủ khoảng 60 loại điều hòa khác (Daikin, Panasonic, LG, Gree, Midea...) sau 1 lần bấm remote.
- Học từng nút remote TV, quạt, đèn.
- Hẹn giờ bật/tắt: "30 phút nữa tắt máy lạnh". ESP32 tự giữ giờ, tắt PC vẫn chạy.
- ESP32 chạy bằng củ sạc, nối PC qua Bluetooth LE hoặc WiFi nhà. Dùng từ xa qua Tailscale.

## Thư mục

| Thư mục | Nội dung |
|---|---|
| `ac_remote/` | Firmware chính cho ESP32 |
| `ir_test/` | Firmware thử mạch thu/phát |
| `server/` | Trợ lý trên PC và app web, xem [server/README.md](server/README.md) |
| `tools/irtool/` | Thư viện IRremoteESP8266 chạy trên PC để tạo lệnh cho điều hòa khác |
| `docs/` | [Hướng dẫn lắp mạch (PDF)](docs/Huong-dan-lap-rap-ESP32-IR-Remote.pdf), [giao thức SANYO_AC152](docs/giao-thuc-SANYO_AC152.md) |

## Cài đặt

Mật khẩu và cấu hình riêng không nằm trong repo. Chép các file mẫu rồi tự điền:

```powershell
copy ac_remote\secrets.example.h ac_remote\secrets.h
copy ir_test\secrets.example.h ir_test\secrets.h
copy server\config.example.json server\config.json
copy tools\arduino-cli.example.yaml tools\arduino-cli.yaml
```

- `secrets.h`: mật khẩu WiFi `IR-Remote` của mạch. Nên đổi, ai biết mật khẩu này và ở gần là điều khiển được mạch.
- `config.json`: đặt `ble_key` giống `kApPass` để dùng Bluetooth (để trống thì chỉ dùng WiFi), `tts_python` là Python có gói `vieneu`.

**Firmware:** board ESP32 DevKit, gói `esp32:esp32` **2.0.17** (IRremoteESP8266 2.8.6 chưa biên dịch được với 3.x). Thư viện:
IRremoteESP8266 2.8.6, DHT sensor library 1.4.7, Adafruit Unified Sensor, NimBLE-Arduino 2.3.9.

```powershell
arduino-cli compile --config-file tools\arduino-cli.yaml --fqbn esp32:esp32:esp32:PartitionScheme=min_spiffs --build-path build-ac ac_remote
arduino-cli upload --config-file tools\arduino-cli.yaml --fqbn esp32:esp32:esp32:UploadSpeed=115200,PartitionScheme=min_spiffs -p COM5 --input-dir build-ac
```

**Server** (Python 3.13, nên có GPU NVIDIA):

1. Tạo môi trường `server\.venv313`, cài theo `server\requirements.txt`.
2. Tải llama.cpp (bản Vulkan) vào `tools\llama.cpp\`, model `LFM3-1.7B-Q8_0.gguf` (LiquidAI) vào `server\models\llm\`,
   model `khanhld/chunkformer-rnnt-large-vie` vào `server\models\asr-chunkformer\`.
3. Build irtool: `pwsh -File tools\irtool\build.ps1` (cần g++ của MSYS2 ucrt64).
4. Chạy `server\start.ps1`, mở `http://127.0.0.1:8765`.

Server không có đăng nhập và chỉ nghe ở `127.0.0.1`. Dùng từ xa thì đi qua Tailscale, đừng mở cổng ra Internet.

## Giấy phép

Mã nguồn trong repo này theo [giấy phép MIT](LICENSE). Thư viện và model tải về riêng (IRremoteESP8266, NimBLE-Arduino, DHT sensor
library, llama.cpp, LFM3, ChunkFormer, VieNeu-TTS...) có giấy phép riêng của từng dự án.

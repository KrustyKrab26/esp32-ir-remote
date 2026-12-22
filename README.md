# IR-Remote

Biến một con ESP32 thành remote cho cả nhà: bấm trên điện thoại, nói hoặc nhắn tin tiếng Việt là điều hòa, TV, quạt, máy chiếu nghe theo.
Trợ lý chạy hết trên PC Windows của bạn, không cần API trả phí hay dịch vụ đám mây.

<p>
  <img src="docs/images/dien-thoai.jpg" width="230" alt="Màn hình điều khiển điều hòa trên điện thoại">
  <img src="docs/images/tro-chuyen.jpg" width="230" alt="Nhắn cho trợ lý trên điện thoại">
  <img src="docs/images/remote-tv.jpg" width="230" alt="Remote TV đã học trên điện thoại">
</p>

## Làm được gì

- **Điều hòa Sanyo/Aqua** (giao thức SANYO_AC152 tự giải mã): điều khiển đầy đủ, bấm remote thật thì app cũng biết.
- **Khoảng 60 loại điều hòa khác** (Daikin, Panasonic, LG, Gree, Midea...): bấm 1 nút trên remote là nhận ra loại.
- **TV, quạt, đèn, máy chiếu**: học từng nút từ remote thật.
- **Hẹn giờ**: "30 phút nữa tắt điều hòa". ESP32 tự giữ giờ nên tắt PC vẫn chạy.
- **Đi đâu cũng dùng được**: PC nối ESP32 qua Bluetooth hoặc WiFi nhà, điện thoại vào PC qua Tailscale.

## Cách hoạt động

```mermaid
flowchart LR
  phone["Điện thoại"] -- "Tailscale (HTTPS)" --> pc
  subgraph pc["PC Windows"]
    app["app.py: app web, trợ lý"] --- ai["Nghe, hiểu, đọc: ChunkFormer, LFM3, VieNeu-TTS"]
    app --- irtool["irtool: tạo lệnh cho điều hòa khác"]
  end
  pc -- "Bluetooth LE / WiFi" --> esp["ESP32"]
  esp -- "Hồng ngoại" --> home["Điều hòa, TV, quạt, máy chiếu"]
  remote["Remote thật"] -. "ESP32 học mã" .-> esp
```

| Thư mục | Nội dung |
|---|---|
| `firmware/ac_remote/` | Firmware chính cho ESP32 |
| `firmware/ir_test/` | Firmware thử mạch thu/phát |
| `server/` | Trợ lý trên PC và app web, xem [server/README.md](server/README.md) |
| `tools/irtool/` | Thư viện IRremoteESP8266 chạy trên PC |
| `docs/` | [Hướng dẫn lắp mạch (PDF)](docs/Huong-dan-lap-rap-ESP32-IR-Remote.pdf), [giao thức SANYO_AC152](docs/giao-thuc-SANYO_AC152.md) |

## Cài đặt

### 1. Lắp mạch

Cần ESP32 DevKit, module phát IR, mắt thu IR và DHT11. Sơ đồ nối dây nằm trong [hướng dẫn PDF](docs/Huong-dan-lap-rap-ESP32-IR-Remote.pdf).

### 2. Điền cấu hình riêng

Mật khẩu không nằm trong repo. Chép các file mẫu rồi tự điền:

```powershell
copy firmware\ac_remote\secrets.example.h firmware\ac_remote\secrets.h
copy firmware\ir_test\secrets.example.h firmware\ir_test\secrets.h
copy server\config.example.json server\config.json
copy tools\arduino-cli.example.yaml tools\arduino-cli.yaml
```

- `secrets.h`: mật khẩu WiFi `IR-Remote` của mạch. Nhớ đổi: ai biết mật khẩu này và ở gần là điều khiển được mạch.
- `config.json`: đặt `ble_key` giống `kApPass` để dùng Bluetooth (để trống thì chỉ dùng WiFi), `tts_python` là Python có gói `vieneu`.

### 3. Nạp firmware

Gói `esp32:esp32` **2.0.17** (IRremoteESP8266 2.8.6 chưa biên dịch được với 3.x). Thư viện: IRremoteESP8266 2.8.6,
DHT sensor library 1.4.7, Adafruit Unified Sensor, NimBLE-Arduino 2.3.9.

```powershell
arduino-cli compile --config-file tools\arduino-cli.yaml --fqbn esp32:esp32:esp32:PartitionScheme=min_spiffs --build-path build-ac firmware\ac_remote
arduino-cli upload --config-file tools\arduino-cli.yaml --fqbn esp32:esp32:esp32:UploadSpeed=115200,PartitionScheme=min_spiffs -p COM5 --input-dir build-ac
```

### 4. Chạy server

Cần Python 3.13, nên có GPU NVIDIA.

1. Tạo môi trường `server\.venv313`, cài theo `server\requirements.txt`.
2. Tải llama.cpp (bản Vulkan) vào `tools\llama.cpp\`, model `LFM3-1.7B-Q8_0.gguf` (LiquidAI) vào `server\models\llm\`,
   model `khanhld/chunkformer-rnnt-large-vie` vào `server\models\asr-chunkformer\`.
3. Build irtool: `pwsh -File tools\irtool\build.ps1` (cần g++ của MSYS2 ucrt64).
4. Chạy `server\start.ps1`, mở `http://127.0.0.1:8765`.

Server không có đăng nhập và chỉ nghe ở `127.0.0.1`. Dùng từ xa thì đi qua Tailscale, đừng mở cổng ra Internet.

## Giấy phép

Mã nguồn trong repo này theo [giấy phép MIT](LICENSE). Thư viện và model tải về riêng (IRremoteESP8266, NimBLE-Arduino, DHT sensor
library, llama.cpp, LFM3, ChunkFormer, VieNeu-TTS...) có giấy phép riêng của từng dự án.

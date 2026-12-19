/*
 * ir_test.ino - ESP32 IR Remote: module thu IR, mach phat IR, cam bien DHT11
 *
 * Noi day:
 *   Module thu  : OUT -> D4,  VCC -> 3V3, GND -> GND
 *   Mach phat   : D13 -> R2 1k -> chan B cua S8050 (hoac chan S cua module V1221)
 *   DHT11       : DATA -> D27, VCC -> 3V3, GND -> GND
 *
 * DHT11 duoc doc moi 5 giay. Xem tren trang web (tu cap nhat) hoac go 't' trong Serial.
 *
 * Lenh qua Serial (115200):
 *   s : phat lai ma vua hoc (theo giao thuc da giai ma)
 *   r : phat lai ma vua hoc duoi dang RAW (y nguyen xung da bat)
 *   a : phat ma A da hoc san (SANYO_AC152)
 *   b : phat ma B da hoc san (SANYO_AC152)
 *   k : test vong ma A (bo thu van bat -> xem giai ma co trung ma A khong)
 *   l : test vong ma NEC ngan
 *   t : in nhiet do, do am DHT11
 *   1-5 : so lan phat lap moi lenh may lanh (mac dinh 3)
 * Dieu khien bang dien thoai (khong can may tinh):
 *   Ket noi WiFi "IR-Remote" (mat khau trong secrets.h), mo http://192.168.4.1
 *
 * Nut BOOT tren board ESP32 (neu board co): phat luan phien ma A, B, A, B...
 *   LED xanh tren board nhay 1 lan = vua phat A, nhay 2 lan = vua phat B.
 *
 * Thu vien: IRremoteESP8266 2.8.6, DHT sensor library (Adafruit) 1.4.7.
 * Board: "ESP32 Dev Module", goi esp32 2.0.17
 * (thu vien nay chua bien dich duoc voi goi esp32 3.x).
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <IRremoteESP8266.h>
#include <IRrecv.h>
#include <IRsend.h>
#include <IRac.h>
#include <IRutils.h>
#include <DHT.h>

const uint16_t kRecvPin   = 4;    // OUT cua module thu
const uint16_t kIrLedPin  = 13;   // S cua module phat
const uint8_t  kBootPin   = 0;    // nut BOOT tren board
const uint8_t  kLedPin    = 2;    // LED xanh tren board (neu co)
const uint8_t  kDhtPin    = 27;   // DATA cua DHT11

// Cam bien nhiet do, do am DHT11. Doc moi 5 giay (DHT11 can toi thieu 1-2 giay).
DHT dht(kDhtPin, DHT11);
const uint32_t kDhtIntervalMs = 5000;
float    dhtTemp      = NAN;      // do C
float    dhtHum       = NAN;      // %
uint32_t dhtLastOkMs  = 0;        // lan doc thanh cong gan nhat (millis)
uint32_t dhtLastTryMs = 0;
uint16_t dhtFailCount = 0;        // so lan doc loi lien tiep
bool     dhtEverOk    = false;

// Bo dem lon + timeout dai de bat duoc ma may lanh (rat dai).
const uint16_t kCaptureBufferSize = 1024;
const uint8_t  kTimeout           = 50;
const uint16_t kMinUnknownSize    = 12;
const uint16_t kMaxRawLen         = 1024;

// Hai ma da hoc tu remote may lanh nha ban (SANYO_AC152, 19 byte).
const uint8_t kCodeA[kSanyoAc152StateLength] = {
  0x40, 0x00, 0x14, 0x80, 0x4B, 0x86, 0x2C, 0x68, 0x23, 0x00,
  0x68, 0x00, 0x00, 0x04, 0x00, 0x00, 0x20, 0x30, 0x5E};
const uint8_t kCodeB[kSanyoAc152StateLength] = {
  0x40, 0x00, 0x14, 0x80, 0x4B, 0x85, 0x2C, 0x68, 0x03, 0x00,
  0x68, 0x00, 0x00, 0x04, 0x00, 0x00, 0x20, 0x30, 0x5B};

// WiFi do ESP32 tu phat ra (khong can WiFi nha ban).
const char *kApSsid = "IR-Remote";
#if __has_include("secrets.h")
#include "secrets.h"             // kApPass: mat khau WiFi cua mach (chep tu secrets.example.h, khong dua len git)
#else
#error "Chep secrets.example.h thanh secrets.h (cung thu muc) roi dat mat khau rieng"
#endif
WebServer server(80);
uint32_t webSendCount = 0;

const char kPage[] = R"HTML(<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>IR Remote</title>
<style>
body{font-family:sans-serif;max-width:420px;margin:16px auto;padding:0 14px;text-align:center}
button{display:block;width:100%;margin:12px 0;padding:20px;font-size:20px;border-radius:12px;border:1px solid #888;background:#eee}
button:active{background:#ccc}
#st{margin-top:16px;font-size:17px;min-height:1.5em}
#env{border:1px solid #bbb;border-radius:12px;padding:12px;margin:8px 0 16px;background:#f6f8fa}
#env .v{font-size:30px;font-weight:bold}
#envst{font-size:14px;color:#666;margin-top:4px}
</style></head><body>
<h2>IR Remote</h2>
<div id="env">
<span class="v" id="t">--</span> °C &nbsp;·&nbsp; <span class="v" id="h">--</span> %
<div id="envst">Đang đọc cảm biến...</div>
</div>
<label>Phát lặp mỗi lệnh:
<select id="n" style="font-size:18px;padding:6px">
<option value="1">1 lần</option><option value="2">2 lần</option>
<option value="3" selected>3 lần</option><option value="5">5 lần</option>
</select></label>
<button onclick="go('a')">Phát mã A</button>
<button onclick="go('b')">Phát mã B</button>
<button onclick="go('s')">Phát lại mã vừa học</button>
<button onclick="go('r')">Phát lại RAW</button>
<div id="st">Sẵn sàng</div>
<script>
function go(c){var s=document.getElementById('st');s.textContent='Đang phát...';
fetch('/send?c='+c+'&n='+document.getElementById('n').value).then(function(r){return r.text()}).then(function(t){s.textContent=t})
.catch(function(e){s.textContent='Lỗi kết nối: '+e})}
function env(){fetch('/sensor').then(function(r){return r.json()}).then(function(d){
var st=document.getElementById('envst');
if(d.ok){document.getElementById('t').textContent=d.t.toFixed(0);
document.getElementById('h').textContent=d.h.toFixed(0);
st.textContent=d.age>30?('Số cũ, '+d.age+' giây trước. Kiểm tra dây DHT11'):'Nhiệt độ, độ ẩm phòng (DHT11)';}
else{st.textContent='Chưa đọc được DHT11. Kiểm tra dây: DATA→D27, VCC→3V3, GND→GND';}
}).catch(function(){document.getElementById('envst').textContent='Mất kết nối với ESP32';})}
env();setInterval(env,5000);
</script></body></html>)HTML";

IRrecv irrecv(kRecvPin, kCaptureBufferSize, kTimeout, true);
IRsend irsend(kIrLedPin);
decode_results results;

// Tin hieu da bat duoc gan nhat, de phat lai.
bool          haveLast   = false;
decode_type_t lastProto  = decode_type_t::UNKNOWN;
uint16_t      lastBits   = 0;
uint64_t      lastValue  = 0;
uint8_t       lastState[kStateSizeMax];
uint16_t      lastRaw[kMaxRawLen];
uint16_t      lastRawLen = 0;

void blinkLed(uint16_t ms) {
  digitalWrite(kLedPin, HIGH);
  delay(ms);
  digitalWrite(kLedPin, LOW);
}

void saveLast(const decode_results &r) {
  lastProto = r.decode_type;
  lastBits  = r.bits;
  lastValue = r.value;
  if (hasACState(lastProto)) {
    memcpy(lastState, r.state, sizeof(lastState));
  }

  uint16_t *raw = resultToRawArray(&r);
  uint16_t len  = getCorrectedRawLength(&r);
  if (len > kMaxRawLen) len = kMaxRawLen;
  memcpy(lastRaw, raw, len * sizeof(uint16_t));
  lastRawLen = len;
  delete[] raw;

  haveLast = true;
}

// Tat bo thu trong luc phat de no khong tu bat lai tin hieu cua chinh minh.
void rxOff() { irrecv.disableIRIn(); digitalWrite(kLedPin, HIGH); }
void rxOn()  { digitalWrite(kLedPin, LOW); delay(100); irrecv.enableIRIn(); }

// So lan phat lap moi lenh may lanh. Ma may lanh chua TOAN BO trang thai
// (bat/tat, nhiet do...) nen nhan 1 hay 3 lan ket qua nhu nhau; lap lai giup
// tang kha nang lot vao mat nhan khi tia phat yeu.
// Ma don gian (TV, quat - kieu NEC) chi phat 1 lan vi co the la lenh bat/tat dao.
uint8_t sendRepeats = 3;
const uint16_t kRepeatGapMs = 100;

void sendLast(bool asRaw) {
  if (!haveLast) {
    Serial.println(F(">> Chua hoc duoc ma nao. Bam remote vao module thu truoc."));
    return;
  }
  rxOff();
  bool isAc = hasACState(lastProto);
  uint8_t times = isAc ? sendRepeats : 1;
  if (asRaw || lastProto == decode_type_t::UNKNOWN) {
    Serial.printf(">> Phat lai RAW (%u xung, 38kHz) x%u...\n", lastRawLen, times);
    for (uint8_t i = 0; i < times; i++) {
      if (i) delay(kRepeatGapMs);
      irsend.sendRaw(lastRaw, lastRawLen, 38);
    }
  } else if (isAc) {
    Serial.printf(">> Phat lai lenh may lanh %s x%u...\n",
                  typeToString(lastProto).c_str(), times);
    for (uint8_t i = 0; i < times; i++) {
      if (i) delay(kRepeatGapMs);
      irsend.send(lastProto, lastState, lastBits / 8);
    }
  } else {
    Serial.printf(">> Phat lai %s, ma 0x%s...\n",
                  typeToString(lastProto).c_str(),
                  uint64ToString(lastValue, 16).c_str());
    irsend.send(lastProto, lastValue, lastBits);
  }
  rxOn();
  Serial.println(F(">> Da gui xong."));
}

void sendCode(const uint8_t *code, const char *name, bool keepRx) {
  if (!keepRx) rxOff();
  Serial.printf(">> Phat ma %s (SANYO_AC152) x%u%s...\n", name, sendRepeats,
                keepRx ? " - bo thu van bat (test vong)" : "");
  // Tham so repeat = so lan phat THEM (cach nhau ~100ms).
  irsend.sendSanyoAc152(code, kSanyoAc152StateLength, sendRepeats - 1);
  if (!keepRx) rxOn();
  Serial.println(F(">> Da gui xong."));
}

// Nut BOOT: phat luan phien ma A, B. LED nhay 1 lan = A, 2 lan = B.
bool bootNextIsA = true;

void bootSend() {
  if (bootNextIsA) sendCode(kCodeA, "A", false);
  else             sendCode(kCodeB, "B", false);
  uint8_t blinks = bootNextIsA ? 1 : 2;
  for (uint8_t i = 0; i < blinks; i++) { delay(250); blinkLed(250); }
  bootNextIsA = !bootNextIsA;
}

// Test vong: phat 1 ma NEC trong khi bo thu VAN bat.
void loopbackTest() {
  Serial.println(F(">> Loopback: gui ma NEC 0x00FFA25D, bo thu van dang bat..."));
  digitalWrite(kLedPin, HIGH);
  irsend.sendNEC(0x00FFA25D);
  digitalWrite(kLedPin, LOW);
  Serial.println(F(">> Da gui. Neu ngay sau day in ra NEC 0xFFA25D la OK."));
}

// ---------------- DHT11 ----------------
void printDht() {
  if (dhtEverOk) {
    Serial.printf("[DHT11] %.0f C, %.0f %% (doc cach day %lu giay)%s\n", dhtTemp, dhtHum,
                  (unsigned long)((millis() - dhtLastOkMs) / 1000),
                  dhtFailCount ? " - lan doc gan nhat bi loi" : "");
  } else {
    Serial.printf("[DHT11] Chua doc duoc (%u lan loi). Kiem tra DATA->D27, VCC->3V3, GND->GND\n",
                  dhtFailCount);
  }
}

void readDht() {
  dhtLastTryMs = millis();
  float h = dht.readHumidity();
  float t = dht.readTemperature();
  if (isnan(h) || isnan(t)) {
    dhtFailCount++;
    if (dhtFailCount == 3) printDht();      // bao loi 1 lan, khong spam Serial
    return;
  }
  bool first = !dhtEverOk || dhtFailCount >= 3;
  dhtTemp = t;
  dhtHum = h;
  dhtLastOkMs = dhtLastTryMs;
  dhtFailCount = 0;
  dhtEverOk = true;
  if (first) printDht();                    // bao khi bat dau doc duoc
}

void handleSensor() {
  String json;
  if (dhtEverOk) {
    json = "{\"ok\":true,\"t\":" + String(dhtTemp, 1) + ",\"h\":" + String(dhtHum, 1) +
           ",\"age\":" + String((millis() - dhtLastOkMs) / 1000) +
           ",\"fails\":" + String(dhtFailCount) + "}";
  } else {
    json = "{\"ok\":false,\"fails\":" + String(dhtFailCount) + "}";
  }
  server.send(200, "application/json", json);
}

// Giai ma thu cong theo dinh dang Sanyo AC152: header ~3300/1725 us, moi bit gom
// mark ~440 us + space (~405 us = 0, ~1290 us = 1), bit thap truoc (LSB first).
// In ra tung byte ca khi do dai khac chuan, kem day xung goc de phan tich.
void printManualDecode(const decode_results &r) {
  uint16_t *raw = resultToRawArray(&r);
  uint16_t len = getCorrectedRawLength(&r);
  uint16_t i = 0;
  while (i + 1 < len && !(raw[i] > 2500 && raw[i + 1] > 1300)) i++;   // tim header
  if (i + 1 >= len) {
    Serial.println(F("Manual    : khong thay header"));
    delete[] raw;
    return;
  }
  uint8_t bytes[24] = {0};
  uint16_t nbits = 0;
  for (uint16_t k = i + 2; k + 1 < len && nbits < 192; k += 2) {
    if (raw[k] > 1000 || raw[k + 1] > 3000) break;    // het frame hoac xung la
    if (raw[k + 1] > 850) bytes[nbits / 8] |= (1 << (nbits % 8));
    nbits++;
  }
  Serial.printf("Manual    : header@%u, %u bit, bytes:", i, nbits);
  for (uint16_t b = 0; b < (nbits + 7) / 8; b++) Serial.printf(" %02X", bytes[b]);
  Serial.println();
  Serial.print(F("Raw       :"));
  for (uint16_t k = 0; k < len; k++) { Serial.print(' '); Serial.print(raw[k]); }
  Serial.println();
  delete[] raw;
}

void handleRoot() {
  server.send(200, "text/html; charset=utf-8", kPage);
}

void handleSend() {
  // Chong gui lap: bo qua neu lenh truoc moi cach chua toi 0,8 giay.
  static uint32_t lastWebSendMs = 0;
  if (lastWebSendMs && millis() - lastWebSendMs < 800) {
    server.send(429, "text/plain; charset=utf-8", "Đang bận, bấm chậm lại một chút");
    return;
  }
  lastWebSendMs = millis();
  String c = server.arg("c");
  if (server.hasArg("n")) {
    int n = server.arg("n").toInt();
    if (n >= 1 && n <= 5) sendRepeats = n;
  }
  String msg;
  if (c == "a") {
    sendCode(kCodeA, "A", false);
    msg = "Đã phát mã A";
  } else if (c == "b") {
    sendCode(kCodeB, "B", false);
    msg = "Đã phát mã B";
  } else if (c == "s" || c == "r") {
    if (!haveLast) {
      server.send(200, "text/plain; charset=utf-8",
                  "Chưa học được mã nào. Bấm remote vào module thu trước.");
      return;
    }
    sendLast(c == "r");
    msg = (c == "r") ? "Đã phát lại RAW" : "Đã phát lại mã vừa học";
  } else {
    server.send(400, "text/plain; charset=utf-8", "Lệnh không hợp lệ");
    return;
  }
  webSendCount++;
  msg += " x" + String(sendRepeats) + " (lần bấm " + String(webSendCount) + ")";
  Serial.println("[web] " + c);
  server.send(200, "text/plain; charset=utf-8", msg);
}

void setup() {
  Serial.begin(115200);
  pinMode(kBootPin, INPUT_PULLUP);
  pinMode(kLedPin, OUTPUT);
  digitalWrite(kLedPin, LOW);

  irsend.begin();
  // Tang dong ra chan phat len muc toi da (~40mA) de LED sang hon.
  gpio_set_drive_capability((gpio_num_t)kIrLedPin, GPIO_DRIVE_CAP_3);
  irrecv.setUnknownThreshold(kMinUnknownSize);
  irrecv.enableIRIn();

  delay(500);
  Serial.println();
  Serial.println(F("=== IR TEST san sang ==="));
  Serial.printf("Module thu: D%u | Module phat: D%u\n", kRecvPin, kIrLedPin);
  Serial.println(F("Lenh: s=phat lai, r=phat lai RAW, a/b=ma A/B, k=test vong ma A, l=test vong NEC, t=DHT11"));
  Serial.println(F("Nut BOOT: phat luan phien A, B (LED nhay 1 lan = A, 2 lan = B)"));
  Serial.printf("Phat lap moi lenh may lanh: x%u (go 1-5 de doi)\n", sendRepeats);

  WiFi.mode(WIFI_AP);
  bool apOk = WiFi.softAP(kApSsid, kApPass);
  dht.begin();
  Serial.printf("DHT11: chan D%u, doc moi %lu giay (go 't' de xem)\n", kDhtPin,
                (unsigned long)(kDhtIntervalMs / 1000));

  server.on("/", handleRoot);
  server.on("/send", handleSend);
  server.on("/sensor", handleSensor);
  server.begin();
  Serial.printf("WiFi AP '%s': %s | Mo trinh duyet: http://%s\n", kApSsid,
                apOk ? "OK" : "LOI", WiFi.softAPIP().toString().c_str());
}

void loop() {
  server.handleClient();

  // 0) Doc DHT11 dinh ky
  if (millis() - dhtLastTryMs >= kDhtIntervalMs) readDht();

  // 1) Nhan tin hieu IR
  if (irrecv.decode(&results)) {
    blinkLed(50);
    Serial.println(F("------------------------------------------"));
    if (results.overflow) {
      Serial.println(F("!! Tin hieu qua dai, bo dem bi tran."));
    }
    Serial.print(resultToHumanReadableBasic(&results));
    Serial.printf("Raw len   : %u\n", getCorrectedRawLength(&results));
    if (getCorrectedRawLength(&results) > 200) printManualDecode(results);

    String acDesc = IRAcUtils::resultAcToString(&results);
    if (acDesc.length()) {
      Serial.println("May lanh: " + acDesc);
    }
    saveLast(results);
    Serial.println(F("=> Da luu. Go 's' (hoac 'r' de phat RAW) de phat lai."));
  }

  // 2) Nut BOOT -> phat luan phien ma A / B
  if (digitalRead(kBootPin) == LOW) {
    delay(30);                                   // chong doi phim
    if (digitalRead(kBootPin) == LOW) {
      bootSend();
      while (digitalRead(kBootPin) == LOW) delay(10);  // doi nha nut
    }
  }

  // 3) Lenh tu Serial
  if (Serial.available()) {
    char c = Serial.read();
    switch (c) {
      case 's': case 'S': sendLast(false); break;
      case 'r': case 'R': sendLast(true); break;
      case 'a': case 'A': sendCode(kCodeA, "A", false); break;
      case 'b': case 'B': sendCode(kCodeB, "B", false); break;
      case 'k': case 'K': sendCode(kCodeA, "A", true); break;
      case 'l': case 'L': loopbackTest(); break;
      case 't': case 'T': printDht(); break;
      case '1': case '2': case '3': case '4': case '5':
        sendRepeats = c - '0';
        Serial.printf(">> So lan lap = %u\n", sendRepeats);
        break;
    }
  }
}

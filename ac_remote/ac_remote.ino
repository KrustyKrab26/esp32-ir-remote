/*
 * ac_remote.ino - Dieu khien may lanh Sanyo/Aqua (giao thuc SANYO_AC152) bang ESP32
 *
 * Phan cung:
 *   Mach phat IR : D13 -> R2 1k -> chan B cua S8050; 2 LED TSAL6200 noi tiep + R1 22 ohm tu 5V
 *   Module thu   : V1222, OUT -> D4, VCC -> 3V3
 *   DHT11        : DATA -> D27, VCC -> 3V3
 *
 * Su dung:
 *   - Ket noi WiFi "IR-Remote" (mat khau trong secrets.h), mo http://192.168.4.1
 *   - Bam remote that huong vao module thu -> trang web tu cap nhat theo (dong bo).
 *   - Nut BOOT tren board: bat / tat may lanh.
 *   - Serial 115200: p = in trang thai, o = bat, x = tat, + / - = nhiet do, t = DHT11
 *   - Chay doc lap: cam cu sac / sac du phong la du. Hen gio do ESP32 tu giu (/timer).
 *   - PC noi qua WiFi nha hoac Bluetooth (BLE, ten "IR-Remote"), cung 1 bo lenh.
 *   - Hoc remote khac (TV, quat, den...): /learn bat dau cho, /learn/result lay ma vua bat,
 *     /send phat lai ma (ma luu tren PC, xem server/remotes.py).
 *
 * Giao thuc SANYO_AC152 (19 byte, gui bit thap truoc), tu giai ma ngay 01/12/2026:
 *   b0-b4 : 40 00 14 80 4B (co dinh)
 *   b5    : bit 7-6 che do (0 quat hoac tu dong, 1 suoi, 2 lanh, 3 hut am)
 *           bit 3-2 quat   (0 tu dong, 1 cao, 2 thap, 3 vua)
 *           bit 1-0 nut nguon vua bam (0 khong, 1 tat, 2 bat)
 *   b6    : bit 6-0 = (nhiet do - 4) * 2 ; bit 7 = 1 neu che do Tu dong
 *   b8    : 0x23 dang bat, 0x03 dang tat
 *   b13   : canh gio (0x08 dao gio, 0x0F dung; 0x04, 0x07 la vi tri co dinh)
 *   b18   : checksum = (tong cac nibble cua b0..b17) - 8
 *   Cac byte con lai giu nguyen nhu remote gui.
 *
 * Thu vien: IRremoteESP8266 2.8.6, DHT sensor library 1.4.7, NimBLE-Arduino 2.3.9. Board "ESP32 Dev Module",
 * Partition Scheme "Minimal SPIFFS (1.9MB APP with OTA)",
 * goi esp32 2.0.17 (IRremoteESP8266 chua bien dich duoc voi goi esp32 3.x).
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <IRremoteESP8266.h>
#include <IRrecv.h>
#include <IRsend.h>
#include <IRutils.h>
#include <DHT.h>
#include <NimBLEDevice.h>
#include <mbedtls/md.h>
#include <esp_coexist.h>
#include <esp_timer.h>
#include <esp_system.h>

const uint16_t kRecvPin  = 4;    // OUT cua module thu
const uint16_t kIrLedPin = 13;   // vao R2 -> chan B cua S8050
const uint8_t  kBootPin  = 0;    // nut BOOT
const uint8_t  kLedPin   = 2;    // LED xanh tren board (neu co)
const uint8_t  kDhtPin   = 27;   // DATA cua DHT11

const uint16_t kCaptureBufferSize = 1024;
const uint8_t  kTimeout           = 50;
const uint16_t kMinUnknownSize    = 12;

IRrecv irrecv(kRecvPin, kCaptureBufferSize, kTimeout, true);
IRsend irsend(kIrLedPin);
decode_results results;
WebServer server(80);
Preferences prefs;
DHT dht(kDhtPin, DHT11);

const char *kApSsid = "IR-Remote";
#if __has_include("secrets.h")
#include "secrets.h"             // kApPass: mat khau WiFi cua mach (chep tu secrets.example.h, khong dua len git)
#else
#error "Chep secrets.example.h thanh secrets.h (cung thu muc) roi dat mat khau rieng"
#endif
const char *kHostname = "ir-remote";   // PC goi http://ir-remote.local

// ---------------- WiFi nha (STA) ----------------
// Nhap ten/mat khau WiFi nha o http://192.168.4.1/wifi (luu trong flash, khong in ra).
// WiFi rieng "IR-Remote" van luon bat de du phong / cai lai.
enum : uint8_t { STA_IDLE, STA_CONNECTING, STA_UP, STA_BACKOFF };
String   staSsid, staPass;
uint8_t  staState = STA_IDLE;
uint32_t staSinceMs = 0;
const uint32_t kStaTimeoutMs = 30000;    // thu ket noi toi da 30 s
const uint32_t kStaBackoffMs = 120000;   // that bai thi nghi 2 phut (de WiFi rieng khong bi chap chon)

// ---------------- Trang thai may lanh ----------------
enum : uint8_t { M_FAN = 0, M_HEAT = 1, M_COOL = 2, M_DRY = 3, M_AUTO = 4 };
enum : uint8_t { F_AUTO = 0, F_HIGH = 1, F_LOW = 2, F_NORMAL = 3 };
enum : uint8_t { ACT_NONE = 0, ACT_OFF = 1, ACT_ON = 2 };
const char *kModeKey[] = {"fan", "heat", "cool", "dry", "auto"};
const char *kModeVi[]  = {"Quạt", "Sưởi", "Làm lạnh", "Hút ẩm", "Tự động"};
const char *kFanKey[]  = {"auto", "high", "low", "normal"};
const char *kFanVi[]   = {"Tự động", "Cao", "Thấp", "Vừa"};
const uint8_t kVaneSwing = 0x08, kVaneStop = 0x0F;
const uint8_t kTempMin = 16, kTempMax = 30;

struct AcState { uint8_t power, mode, temp, fan, vane; };
AcState ac = {0, M_COOL, 26, F_AUTO, kVaneStop};
uint8_t sendRepeats = 3;   // phat lap moi lenh (ma chua toan bo trang thai nen lap khong sao)

// ---------------- Hang doi phat (khong chan web) ----------------
// Khung 1 phat ngay khi co lenh; cac khung lap phat sau, cach nhau kFrameGapMs, trong luc
// do web van tra loi binh thuong. Lenh moi den giua chung se thay cac khung lap cu.
const uint32_t kFrameGapMs  = 100;   // nghi giua 2 khung (giong thu vien: kDefaultMessageGap)
const uint32_t kRxResumeMs  = 100;   // bat lai bo thu sau khung cuoi
const uint32_t kSaveDelayMs = 2000;  // ghi flash sau khi het doi trang thai 2 giay
uint8_t  txFrame[19];
uint8_t  txAction = 0, txLeft = 0, txSent = 0;
uint32_t txLastEndMs = 0, txQueuedMs = 0;
bool     rxPaused = false;
bool     stateDirty = false;
uint32_t stateDirtyMs = 0;

// ---------------- DHT11 ----------------
const uint32_t kDhtIntervalMs = 5000;
float    dhtTemp = NAN, dhtHum = NAN;
uint32_t dhtLastOkMs = 0, dhtLastTryMs = 0;
uint16_t dhtFailCount = 0;
bool     dhtEverOk = false;

// ---------------- Giao thuc SANYO_AC152 ----------------
uint8_t nibbleChecksum(const uint8_t *b) {
  uint16_t sum = 0;
  for (uint8_t i = 0; i < 18; i++) sum += (b[i] >> 4) + (b[i] & 0x0F);
  return (uint8_t)(sum - 8);
}

void buildSanyo152(const AcState &s, uint8_t action, uint8_t out[19]) {
  static const uint8_t kBase[19] = {0x40, 0x00, 0x14, 0x80, 0x4B, 0, 0, 0x68, 0, 0x00,
                                    0x68, 0x00, 0x00, 0, 0x00, 0x00, 0x20, 0x30, 0};
  memcpy(out, kBase, 19);
  uint8_t mode2 = (s.mode == M_AUTO) ? 0 : s.mode;
  out[5]  = (uint8_t)((mode2 << 6) | ((s.fan & 3) << 2) | (action & 3));
  out[6]  = (uint8_t)(((s.temp - 4) * 2) | (s.mode == M_AUTO ? 0x80 : 0));
  out[8]  = s.power ? 0x23 : 0x03;
  out[13] = s.vane;
  out[18] = nibbleChecksum(out);
}

bool parseSanyo152(const uint8_t b[19], AcState &s, uint8_t &action) {
  if (b[0] != 0x40 || b[1] != 0x00 || b[2] != 0x14 || b[3] != 0x80 || b[4] != 0x4B) return false;
  if (nibbleChecksum(b) != b[18]) return false;
  uint8_t t = (b[6] & 0x7F) / 2 + 4;
  if (t < kTempMin || t > kTempMax) return false;
  s.mode  = (b[6] & 0x80) ? M_AUTO : (b[5] >> 6);
  s.fan   = (b[5] >> 2) & 3;
  s.temp  = t;
  s.power = (b[8] & 0x20) ? 1 : 0;
  s.vane  = b[13];
  action  = b[5] & 3;
  return true;
}

// Giai ma xung thu cong (chiu duoc lech thoi gian khi WiFi dang chay).
// Tra ve so bit doc duoc; bytes nhan ket qua (bit thap truoc).
// rawOut/lenOut nhan day xung goc (nguoi goi phai delete[]).
uint16_t decodeFrame(const decode_results &r, uint8_t *bytes, uint16_t maxBytes,
                     uint16_t **rawOut, uint16_t *lenOut) {
  uint16_t *raw = resultToRawArray(&r);
  uint16_t len = getCorrectedRawLength(&r);
  memset(bytes, 0, maxBytes);
  uint16_t i = 0, nbits = 0;
  while (i + 1 < len && !(raw[i] > 2500 && raw[i + 1] > 1300)) i++;   // tim header
  if (i + 1 < len) {
    for (uint16_t k = i + 2; k + 1 < len && nbits < maxBytes * 8; k += 2) {
      if (raw[k] > 1000 || raw[k + 1] > 3000) break;
      if (raw[k + 1] > 850) bytes[nbits / 8] |= (1 << (nbits % 8));
      nbits++;
    }
  }
  *rawOut = raw;
  *lenOut = len;
  return nbits;
}

String stateText(const AcState &s) {
  String t = String(kModeVi[s.mode]) + " " + s.temp + "°C, quạt " + kFanVi[s.fan];
  if (s.vane == kVaneSwing) t += ", đảo gió";
  return t;
}

String stateJson() {
  return String("{\"power\":") + (ac.power ? "true" : "false") +
         ",\"mode\":\"" + kModeKey[ac.mode] + "\",\"temp\":" + ac.temp +
         ",\"fan\":\"" + kFanKey[ac.fan] + "\",\"swing\":" + (ac.vane == kVaneSwing ? "true" : "false") + "}";
}

void saveState() { prefs.putBytes("ac", &ac, sizeof(ac)); stateDirty = false; }
void markDirty() { stateDirty = true; stateDirtyMs = millis(); }

void loadState() {
  AcState s;
  if (prefs.getBytes("ac", &s, sizeof(s)) == sizeof(s) && s.mode <= M_AUTO && s.fan <= F_NORMAL &&
      s.temp >= kTempMin && s.temp <= kTempMax) {
    ac = s;
  }
}

void printState(const char *tag) {
  Serial.printf("%s %s | %s %u C | quat %s | %s\n", tag, ac.power ? "BAT" : "TAT", kModeKey[ac.mode],
                ac.temp, kFanKey[ac.fan], ac.vane == kVaneSwing ? "dao gio" : "dung gio");
}

// Phat 1 khung SANYO_AC152 (thoi gian giong sendSanyoAc152 nhung khong kem 100 ms nghi
// o cuoi, khoang nghi do do serviceTx() lo ma khong chan loop).
void sendFrameNow(const uint8_t f[19]) {
  irsend.sendGeneric(3300, 1725, 440, 1290, 440, 405, 440, 0, f, 19, 38000, false, 0, kDutyDefault);
}

// Dua trang thai hien tai vao hang doi phat. Khung 1 di ngay o vong loop ke tiep.
void sendAc(uint8_t action) {
  uint8_t frame[19];
  // Lenh BAT/TAT chua kip phat thi giu lai, de lenh doi cai dat den lien sau khong nuot mat no.
  if (action == ACT_NONE && txLeft && !txSent) action = txAction;
  buildSanyo152(ac, action, frame);
  if (txLeft && memcmp(frame, txFrame, 19) == 0) return;   // dang phat dung khung nay roi
  memcpy(txFrame, frame, 19);
  txAction = action;
  txLeft = sendRepeats;
  txSent = 0;
  txQueuedMs = millis();
  printState(action == ACT_ON ? "[gui] BAT ->" : action == ACT_OFF ? "[gui] TAT ->" : "[gui] ->");
  Serial.print(F("      bytes:"));
  for (uint8_t i = 0; i < 19; i++) Serial.printf(" %02X", frame[i]);
  Serial.println();
}

// Goi trong loop(): phat khung ke tiep khi den luc, roi bat lai bo thu khi phat xong.
void serviceTx() {
  uint32_t now = millis();
  if (txLeft) {
    if (now - txLastEndMs < kFrameGapMs) return;
    if (!rxPaused) {   // tat bo thu de no khong bat lai tin hieu cua chinh minh
      irrecv.disableIRIn();
      digitalWrite(kLedPin, HIGH);
      rxPaused = true;
    }
    sendFrameNow(txFrame);
    txLastEndMs = millis();
    txLeft--;
    if (txSent++ == 0) Serial.printf("      khung 1 phat xong sau %lu ms\n", (unsigned long)(txLastEndMs - txQueuedMs));
  } else if (rxPaused && now - txLastEndMs >= kRxResumeMs) {
    digitalWrite(kLedPin, LOW);
    irrecv.enableIRIn();
    rxPaused = false;
  }
}

// Kiem tra chat luong phat: phat 10 khung (trang thai hien tai, khong bam nguon) trong
// khi bo thu VAN bat, roi so tung byte bat lai voi khung goc.
void txQualityTest() {
  txLeft = 0;                          // bo hang doi, bat lai bo thu truoc khi test
  if (rxPaused) { digitalWrite(kLedPin, LOW); irrecv.enableIRIn(); rxPaused = false; }
  uint8_t frame[19];
  buildSanyo152(ac, ACT_NONE, frame);
  uint8_t seen = 0, ok = 0;
  Serial.println(F("[test] Phat 10 khung, bo thu van bat..."));
  for (uint8_t n = 0; n < 10; n++) {
    irsend.sendSanyoAc152(frame, 19, 0);
    uint32_t t0 = millis();
    while (millis() - t0 < 400) {
      if (irrecv.decode(&results)) {
        uint8_t fb[24];
        uint16_t *raw = nullptr, len = 0;
        uint16_t nb = decodeFrame(results, fb, sizeof(fb), &raw, &len);
        delete[] raw;
        seen++;
        if (nb == 152 && memcmp(fb, frame, 19) == 0) {
          ok++;
        } else {
          Serial.printf("[test] khung %u sai (%u bit):", n + 1, nb);
          for (uint16_t b = 0; b < (nb + 7) / 8; b++) Serial.printf(" %02X", fb[b]);
          Serial.println();
        }
        break;
      }
      delay(2);
    }
    delay(250);
  }
  Serial.printf("[test] Bat duoc %u/10 khung, dung tung byte %u/10\n", seen, ok);
}

// ---------------- DHT11 ----------------
void printDht() {
  if (dhtEverOk) {
    Serial.printf("[DHT11] %.0f C, %.0f %% (doc cach day %lu giay)\n", dhtTemp, dhtHum,
                  (unsigned long)((millis() - dhtLastOkMs) / 1000));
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
    if (++dhtFailCount == 3) printDht();
    return;
  }
  bool first = !dhtEverOk || dhtFailCount >= 3;
  dhtTemp = t; dhtHum = h; dhtLastOkMs = dhtLastTryMs; dhtFailCount = 0; dhtEverOk = true;
  if (first) printDht();
}

// ---------------- Trang web ----------------
#include "page.h"   // trang web (kPage)

// Lenh den tu WiFi hoac Bluetooth dung chung handler: doc tham so qua arg()/hasArg(), tra loi qua sendJson().
bool   viaBle = false;
String bleArgs;        // "k=v&k=v" cua lenh BLE dang xu ly (khong ma hoa %xx: gia tri chi gom chu, so, dau phay)
uint32_t bleReqId = 0;
void bleReply(int code, const String &body);

int bleArgPos(const char *k) {
  String key = String(k) + "=";
  if (bleArgs.startsWith(key)) return key.length();
  int i = bleArgs.indexOf("&" + key);
  return i < 0 ? -1 : i + 1 + key.length();
}
bool hasArg(const char *k) { return viaBle ? bleArgPos(k) >= 0 : server.hasArg(k); }
String arg(const char *k) {
  if (!viaBle) return server.arg(k);
  int i = bleArgPos(k);
  if (i < 0) return "";
  int e = bleArgs.indexOf('&', i);
  return e < 0 ? bleArgs.substring(i) : bleArgs.substring(i, e);
}

// Tra JSON trong 1 lan ghi (header + noi dung = 1 goi TCP, thay vi 2-3 goi nhu server.send).
// WiFi thinh thoang rot goi, va lwIP cua core 2.0.17 doi 1,5-3 s moi gui lai goi bi rot,
// nen bot so goi la bot so lan bi tre 2 s.
void sendJson(int code, const String &body) {
  if (viaBle) { bleReply(code, body); return; }
  String r;
  r.reserve(body.length() + 128);
  r += F("HTTP/1.1 ");
  r += code;
  r += code == 200 ? F(" OK") : F(" Bad Request");
  r += F("\r\nContent-Type: application/json\r\nCache-Control: no-store\r\nConnection: close\r\nContent-Length: ");
  r += body.length();
  r += F("\r\n\r\n");
  r += body;
  WiFiClient c = server.client();
  c.setNoDelay(true);
  c.write((const uint8_t *)r.c_str(), r.length());
}

void handleRoot() { server.send(200, "text/html; charset=utf-8", kPage); }
void handleState() { sendJson(200, stateJson()); }

int keyIndex(const String &k, const char *const *keys, int n) {
  for (int i = 0; i < n; i++) if (k == keys[i]) return i;
  return -1;
}

// Tra loi ngay; khung IR duoc phat ngay sau do trong loop() (serviceTx).
// Lenh den day thi gop lai: chi trang thai moi nhat duoc phat, khong lenh nao bi tu choi.
void handleAc() {
  AcState s = ac;
  if (hasArg("mode")) { int k = keyIndex(arg("mode"), kModeKey, 5); if (k >= 0) s.mode = k; }
  if (hasArg("fan"))  { int k = keyIndex(arg("fan"), kFanKey, 4);  if (k >= 0) s.fan = k; }
  if (hasArg("temp")) { int t = arg("temp").toInt(); if (t >= kTempMin && t <= kTempMax) s.temp = t; }
  if (hasArg("swing")) {
    if (arg("swing") == "1") s.vane = kVaneSwing;
    else if (s.vane == kVaneSwing) s.vane = kVaneStop;
  }
  uint8_t action = ACT_NONE;
  String act = arg("act");
  if (act == "on")  { s.power = 1; action = ACT_ON; }
  if (act == "off") { s.power = 0; action = ACT_OFF; }
  ac = s;

  String msg;
  if (!ac.power && action == ACT_NONE) {
    msg = "Máy đang tắt: đã lưu cài đặt, bấm BẬT để gửi";
  } else {
    sendAc(action);
    if (action == ACT_OFF)     msg = "Đã tắt máy lạnh";
    else if (action == ACT_ON) msg = String("Đã bật: ") + stateText(ac);
    else                       msg = String("Đã gửi: ") + stateText(ac);
  }
  markDirty();
  sendJson(200, "{\"msg\":\"" + msg + "\",\"state\":" + stateJson() + "}");
}

void handleSensor() {
  String json;
  if (dhtEverOk) {
    json = "{\"ok\":true,\"t\":" + String(dhtTemp, 1) + ",\"h\":" + String(dhtHum, 1) +
           ",\"age\":" + String((millis() - dhtLastOkMs) / 1000) + "}";
  } else {
    json = "{\"ok\":false,\"fails\":" + String(dhtFailCount) + "}";
  }
  sendJson(200, json);
}

// ---------------- Hoc ma remote khac (TV, quat, den, dieu hoa khac...) ----------------
// PC goi /learn, nguoi dung chia remote vao module thu va bam 1 nut, PC hoi /learn/result toi khi
// co ma. Ma luu tren PC; muon bam nut thi PC goi /send voi ma do.
bool     learnOn = false;
uint32_t learnUntilMs = 0, learnSeq = 0;
String   learnJson;   // ket qua lan hoc gan nhat ("" = chua co)

void handleLearnStart() {
  long ms = hasArg("ms") ? arg("ms").toInt() : 15000;
  ms = constrain(ms, 2000L, 60000L);
  learnSeq++;
  learnJson = "";
  learnOn = true;
  learnUntilMs = millis() + (uint32_t)ms;
  Serial.printf("[hoc] Cho bam nut remote (%ld s)...\n", ms / 1000);
  sendJson(200, String("{\"ok\":true,\"seq\":") + learnSeq + "}");
}

void handleLearnStop() {
  if (learnOn) Serial.println(F("[hoc] Huy"));
  learnOn = false;
  sendJson(200, "{\"ok\":true}");
}

void handleLearnResult() {
  if (learnJson.length()) sendJson(200, learnJson);
  else sendJson(200, String("{\"status\":\"") + (learnOn ? "waiting" : "timeout") + "\",\"seq\":" + learnSeq + "}");
}

// Goi tu loop() khi dang hoc va module thu bat duoc 1 khung.
void handleLearnCapture() {
  if (results.repeat) return;   // khung "dang giu nut" cua NEC: cho khung day du
  uint16_t *raw = resultToRawArray(&results);
  uint16_t len = getCorrectedRawLength(&results);
  decode_type_t type = results.decode_type;
  String j;
  j.reserve(160 + len * 6);
  j += F("{\"status\":\"done\",\"seq\":");
  j += learnSeq;
  j += F(",\"proto\":\"");
  j += typeToString(type);
  j += F("\",\"bits\":");
  j += results.bits;
  if (type != decode_type_t::UNKNOWN) {
    if (hasACState(type)) {          // dieu hoa: ma nhieu byte chua ca trang thai
      j += F(",\"state\":\"");
      for (uint16_t i = 0; i < results.bits / 8; i++) {
        char h[3];
        snprintf(h, sizeof(h), "%02X", results.state[i]);
        j += h;
      }
      j += '"';
    } else {
      j += F(",\"value\":\"");
      j += uint64ToString(results.value, 16);
      j += '"';
    }
  }
  j += F(",\"overflow\":");
  j += results.overflow ? "true" : "false";
  j += F(",\"raw\":[");
  for (uint16_t k = 0; k < len; k++) {
    if (k) j += ',';
    j += raw[k];
  }
  j += F("]}");
  delete[] raw;
  learnJson = j;
  learnOn = false;
  digitalWrite(kLedPin, HIGH); delay(40); digitalWrite(kLedPin, LOW);
  Serial.printf("[hoc] Bat duoc: %s, %u bit, %u xung\n", typeToString(type).c_str(), results.bits, len);
}

// Phat ma da hoc. Tham so (GET hoac POST form):
//   proto=NEC&value=20DF10EF&bits=32[&repeat=0]  ma cua giao thuc thu vien biet
//   proto=DAIKIN&state=11DA27...                 ma dieu hoa (nhieu byte)
//   raw=9000,4500,560,...&khz=38                 day xung tho (micro giay), khi khong giai ma duoc
//   times=3: bam 3 lan. echo=1: khong tat bo thu (tu phat tu bat lai de kiem tra).
void handleSend() {
  int times = hasArg("times") ? arg("times").toInt() : 1;
  times = constrain(times, 1, 10);
  bool echo = arg("echo") == "1";
  String proto = arg("proto");
  decode_type_t type = proto.length() ? strToDecodeType(proto.c_str()) : decode_type_t::UNKNOWN;
  uint16_t *raw = nullptr;
  uint16_t rawLen = 0, nbytes = 0, bits = 0;
  uint8_t state[kStateSizeMax];
  uint64_t value = 0;

  if (type == decode_type_t::UNKNOWN) {
    String r = arg("raw");
    if (!r.length()) { sendJson(400, "{\"ok\":false,\"msg\":\"Thiếu mã để phát\"}"); return; }
    rawLen = 1;
    for (size_t i = 0; i < r.length(); i++) if (r[i] == ',') rawLen++;
    if (rawLen > kCaptureBufferSize) { sendJson(400, "{\"ok\":false,\"msg\":\"Mã quá dài\"}"); return; }
    raw = new uint16_t[rawLen];
    const char *p = r.c_str();
    for (uint16_t i = 0; i < rawLen; i++) {
      char *end;
      raw[i] = (uint16_t)strtoul(p, &end, 10);
      p = (*end == ',') ? end + 1 : end;
    }
  } else if (hasArg("state")) {
    String h = arg("state");
    nbytes = h.length() / 2;
    if (!nbytes || nbytes > kStateSizeMax) { sendJson(400, "{\"ok\":false,\"msg\":\"Mã trạng thái sai độ dài\"}"); return; }
    for (uint16_t i = 0; i < nbytes; i++) state[i] = (uint8_t)strtoul(h.substring(i * 2, i * 2 + 2).c_str(), nullptr, 16);
  } else {
    value = strtoull(arg("value").c_str(), nullptr, 16);
    bits = arg("bits").toInt();
    if (!bits) bits = IRsend::defaultBits(type);
  }
  uint16_t repeat = arg("repeat").toInt();
  uint16_t khz = hasArg("khz") ? arg("khz").toInt() : 38;

  if (!echo && !rxPaused) {   // tat bo thu de no khong bat lai tin hieu cua chinh minh
    irrecv.disableIRIn();
    digitalWrite(kLedPin, HIGH);
    rxPaused = true;
  }
  bool ok = true;
  uint32_t t0 = millis();
  for (int n = 0; n < times && ok; n++) {
    if (n) delay(150);   // nghi giua 2 lan bam (TV coi nhu bam rieng tung lan)
    if (raw) irsend.sendRaw(raw, rawLen, khz);
    else if (nbytes) ok = irsend.send(type, state, nbytes);
    else ok = irsend.send(type, value, bits, repeat);
  }
  delete[] raw;
  txLastEndMs = millis();   // serviceTx() bat lai bo thu sau kRxResumeMs
  Serial.printf("[phat] %s x%d %s (%lu ms)\n", proto.length() ? proto.c_str() : "RAW", times,
                ok ? "OK" : "LOI", (unsigned long)(millis() - t0));
  if (ok) sendJson(200, String("{\"ok\":true,\"ms\":") + (millis() - t0) + "}");
  else sendJson(400, "{\"ok\":false,\"msg\":\"Mạch chưa phát được giao thức " + jsonEsc(proto) + "\"}");
}

// ---------------- Hen gio ----------------
// ESP32 tu giu gio, nen PC ngu / tat may / rot mang thi den gio van tat may lanh.
//   POST /timer  id=ab12&in=1800&act=off            may lanh chinh (act=on|off)
//   POST /timer  id=ab12&in=1800&raw=...&khz=38     dieu hoa khac (day xung do PC tao san)
//   /timer/del?id=ab12      /timers: dang cho + vua chay (PC doi chieu de khong phat lai lan 2)
// Chi nam trong RAM: mat dien thi mat hen, PC thay thieu se nap lai.
const uint8_t kTimerSlots = 8;
const uint32_t kTimerMaxS = 24UL * 3600;
const uint16_t kTimerMaxRaw = 2048;
uint32_t bootId = 0;                  // doi moi lan khoi dong: PC biet hen bi mat do mat dien hay do nguoi dung huy
struct TimerSlot { char id[12]; uint32_t startMs, durMs; uint8_t act; uint16_t *raw; uint16_t len, khz; };
TimerSlot timers[kTimerSlots] = {};
char firedId[kTimerSlots][12] = {};   // vong tron: cac hen gio da chay gan day
uint8_t firedPos = 0;

void timerClear(int i) {
  delete[] timers[i].raw;
  memset(&timers[i], 0, sizeof(timers[i]));
}

int timerFind(const String &id) {
  for (int i = 0; i < kTimerSlots; i++) if (timers[i].id[0] && id == timers[i].id) return i;
  return -1;
}

void handleTimerSet() {
  String id = arg("id");
  uint32_t sec = strtoul(arg("in").c_str(), nullptr, 10);
  String act = arg("act"), r = arg("raw");
  if (!id.length() || id.length() > 11 || sec > kTimerMaxS || (act != "on" && act != "off" && !r.length())) {
    sendJson(400, "{\"ok\":false,\"msg\":\"Hẹn giờ không hợp lệ\"}"); return;
  }
  int i = timerFind(id);                       // dat lai cung id = thay cai cu
  for (int k = 0; i < 0 && k < kTimerSlots; k++) if (!timers[k].id[0]) i = k;
  if (i < 0) { sendJson(400, "{\"ok\":false,\"msg\":\"Mạch đã đủ 8 hẹn giờ\"}"); return; }
  uint16_t len = 0, *raw = nullptr;
  if (r.length()) {
    len = 1;
    for (size_t k = 0; k < r.length(); k++) if (r[k] == ',') len++;
    if (len > kTimerMaxRaw) { sendJson(400, "{\"ok\":false,\"msg\":\"Mã quá dài\"}"); return; }
    raw = new uint16_t[len];
    const char *p = r.c_str();
    for (uint16_t k = 0; k < len; k++) { char *end; raw[k] = (uint16_t)strtoul(p, &end, 10); p = (*end == ',') ? end + 1 : end; }
  }
  timerClear(i);
  strlcpy(timers[i].id, id.c_str(), sizeof(timers[i].id));
  timers[i].startMs = millis();
  timers[i].durMs = sec * 1000;
  timers[i].act = act == "on" ? ACT_ON : ACT_OFF;
  timers[i].raw = raw;
  timers[i].len = len;
  timers[i].khz = hasArg("khz") ? arg("khz").toInt() : 38;
  Serial.printf("[hen gio] %s: %lu giay nua %s\n", id.c_str(), (unsigned long)sec, raw ? "phat ma" : act.c_str());
  sendJson(200, "{\"ok\":true}");
}

void handleTimerDel() {
  int i = timerFind(arg("id"));
  if (i >= 0) timerClear(i);
  sendJson(200, i >= 0 ? "{\"ok\":true}" : "{\"ok\":true,\"msg\":\"không có\"}");
}

void handleTimers() {
  String j = String("{\"ok\":true,\"boot\":") + bootId + ",\"timers\":[";
  bool first = true;
  for (int i = 0; i < kTimerSlots; i++) {
    if (!timers[i].id[0]) continue;
    uint32_t gone = millis() - timers[i].startMs;
    j += String(first ? "" : ",") + "{\"id\":\"" + timers[i].id + "\",\"act\":\"" +
         (timers[i].raw ? "raw" : timers[i].act == ACT_ON ? "on" : "off") + "\",\"left\":" +
         (gone >= timers[i].durMs ? 0 : (timers[i].durMs - gone) / 1000) + "}";
    first = false;
  }
  j += "],\"fired\":[";
  first = true;
  for (int i = 0; i < kTimerSlots; i++) {
    if (!firedId[i][0]) continue;
    j += String(first ? "" : ",") + "\"" + firedId[i] + "\"";
    first = false;
  }
  sendJson(200, j + "]}");
}

// ---------------- Cho canh: loop treo thi tu khoi dong lai, giu hen gio ----------------
// 21/12: ESP32 treo han (khong tra loi USB, khong quang ba Bluetooth) tu khi o xa WiFi nha. Bo dem rieng
// (esp_timer, chay o task khac) thay loop dung qua kLoopHangMs thi chep hen gio vao vung RAM khong bi xoa
// khi khoi dong mem (.noinit) roi esp_restart(). Mat dien that thi van mat hen gio (PC se gui lai).
const uint32_t kLoopHangMs = 15000;
const uint32_t kKeepMagic = 0x49524b54;
const uint16_t kKeepRawMax = 4096;
struct KeepSlot { char id[12]; uint32_t leftMs; uint8_t act; uint16_t len, khz, rawAt; };
struct KeepBlock {
  uint32_t magic, bootId, resets, hangAtS; uint8_t firedPos;
  KeepSlot slot[kTimerSlots]; char fired[kTimerSlots][12]; uint16_t raw[kKeepRawMax];
};
__NOINIT_ATTR KeepBlock keep;
volatile uint32_t loopBeatMs = 0;
uint32_t wdtResets = 0;        // so lan cho canh da phai khoi dong lai (tu luc cam dien)
const char *resetWhy = "";

void keepTimers() {
  uint32_t now = millis(); uint16_t rawUsed = 0;
  keep.bootId = bootId; keep.firedPos = firedPos; keep.hangAtS = now / 1000;
  memcpy(keep.fired, firedId, sizeof(keep.fired));
  for (int i = 0; i < kTimerSlots; i++) {
    KeepSlot &k = keep.slot[i]; TimerSlot &t = timers[i];
    memset(&k, 0, sizeof(k));
    if (!t.id[0]) continue;
    if (t.raw && rawUsed + t.len > kKeepRawMax) continue;            // het cho: bo, PC gui lai
    uint32_t gone = now - t.startMs;
    memcpy(k.id, t.id, sizeof(k.id));
    k.leftMs = gone >= t.durMs ? 0 : t.durMs - gone;
    k.act = t.act; k.khz = t.khz; k.len = t.raw ? t.len : 0; k.rawAt = rawUsed;
    if (t.raw) { memcpy(&keep.raw[rawUsed], t.raw, t.len * 2); rawUsed += t.len; }
  }
  keep.magic = kKeepMagic;
}

void watchdogTick(void *) {
  if (millis() - loopBeatMs < kLoopHangMs) return;
  keepTimers();
  keep.resets = wdtResets + 1;
  esp_restart();
}

// Goi dau setup: lay lai hen gio neu vua khoi dong mem do cho canh.
void restoreTimers() {
  esp_reset_reason_t why = esp_reset_reason();
  bool soft = why == ESP_RST_SW || why == ESP_RST_PANIC || why == ESP_RST_INT_WDT || why == ESP_RST_TASK_WDT;
  resetWhy = why == ESP_RST_SW ? "cho canh" : why == ESP_RST_PANIC ? "loi phan mem" :
             why == ESP_RST_INT_WDT || why == ESP_RST_TASK_WDT ? "watchdog he thong" :
             why == ESP_RST_BROWNOUT ? "sut ap nguon" : "";
  if (!soft || keep.magic != kKeepMagic) { keep.magic = 0; return; }
  keep.magic = 0;                                                    // chi dung mot lan
  if (why != ESP_RST_SW) return;                                     // lo crash: khong co ban chep moi
  wdtResets = keep.resets;
  bootId = keep.bootId; firedPos = keep.firedPos % kTimerSlots;
  memcpy(firedId, keep.fired, sizeof(firedId));
  int n = 0;
  for (int i = 0; i < kTimerSlots; i++) {
    KeepSlot &k = keep.slot[i];
    if (!k.id[0] || k.len > kKeepRawMax || k.rawAt + k.len > kKeepRawMax) continue;
    TimerSlot &t = timers[i];
    memcpy(t.id, k.id, sizeof(t.id)); t.id[sizeof(t.id) - 1] = 0;
    t.startMs = millis(); t.durMs = k.leftMs; t.act = k.act; t.khz = k.khz ? k.khz : 38;
    if (k.len) { t.raw = new uint16_t[k.len]; memcpy(t.raw, &keep.raw[k.rawAt], k.len * 2); t.len = k.len; }
    n++;
  }
  Serial.printf("[cho canh] Vua tu khoi dong lai vi loop treo (lan %u, sau %u s chay), giu %d hen gio\n",
                wdtResets, keep.hangAtS, n);
}

void watchdogBegin() {
  loopBeatMs = millis();
  esp_timer_create_args_t a = {};
  a.callback = watchdogTick; a.name = "loopdog";
  esp_timer_handle_t h;
  if (esp_timer_create(&a, &h) == ESP_OK) esp_timer_start_periodic(h, 1000000);
}

void serviceTimers() {
  if (txLeft) return;                          // dang phat lenh khac: cho phat xong
  for (int i = 0; i < kTimerSlots; i++) {
    if (!timers[i].id[0] || millis() - timers[i].startMs < timers[i].durMs) continue;
    Serial.printf("[hen gio] %s: den gio\n", timers[i].id);
    strlcpy(firedId[firedPos], timers[i].id, sizeof(firedId[0]));
    firedPos = (firedPos + 1) % kTimerSlots;
    if (timers[i].raw) {
      if (!rxPaused) { irrecv.disableIRIn(); digitalWrite(kLedPin, HIGH); rxPaused = true; }
      irsend.sendRaw(timers[i].raw, timers[i].len, timers[i].khz);
      txLastEndMs = millis();
    } else {
      ac.power = timers[i].act == ACT_ON;
      sendAc(timers[i].act);
      markDirty();
    }
    timerClear(i);
    return;                                    // moi vong loop 1 cai
  }
}

// ---------------- WiFi nha ----------------
void staBegin() {
  if (!staSsid.length()) { staState = STA_IDLE; return; }
  WiFi.disconnect();
  WiFi.begin(staSsid.c_str(), staPass.c_str());
  staState = STA_CONNECTING;
  staSinceMs = millis();
  Serial.printf("[wifi] Dang ket noi WiFi nha '%s'...\n", staSsid.c_str());
}

void serviceSta() {
  static uint32_t lastMs = 0;
  uint32_t now = millis();
  if (now - lastMs < 500) return;
  lastMs = now;
  bool up = WiFi.status() == WL_CONNECTED;
  switch (staState) {
    case STA_IDLE: break;
    case STA_CONNECTING:
      if (up) {
        staState = STA_UP;
        Serial.printf("[wifi] Da vao WiFi nha: http://%s  (http://%s.local)  RSSI %d dBm\n",
                      WiFi.localIP().toString().c_str(), kHostname, WiFi.RSSI());
      } else if (now - staSinceMs > kStaTimeoutMs) {
        WiFi.disconnect();
        staState = STA_BACKOFF;
        staSinceMs = now;
        Serial.println(F("[wifi] Khong vao duoc WiFi nha (sai mat khau hoac xa qua?). Thu lai sau 2 phut."));
      }
      break;
    case STA_UP:
      if (!up) { staState = STA_CONNECTING; staSinceMs = now; Serial.println(F("[wifi] Mat WiFi nha, dang noi lai...")); }
      break;
    case STA_BACKOFF:
      if (now - staSinceMs > kStaBackoffMs) staBegin();
      break;
  }
}

String jsonEsc(const String &s) {
  String o;
  for (size_t i = 0; i < s.length(); i++) {
    char c = s[i];
    if (c == '"' || c == '\\') { o += '\\'; o += c; }
    else if ((uint8_t)c < 0x20) o += ' ';
    else o += c;
  }
  return o;
}

void handleInfo() {
  const char *st[] = {"none", "connecting", "connected", "retry_later"};
  String json = String("{\"hostname\":\"") + kHostname + ".local\",\"ap_ip\":\"" + WiFi.softAPIP().toString() +
                "\",\"sta\":{\"ssid\":\"" + jsonEsc(staSsid) + "\",\"state\":\"" + st[staState] + "\",\"ip\":\"" +
                (staState == STA_UP ? WiFi.localIP().toString() : String("")) + "\",\"rssi\":" +
                (staState == STA_UP ? WiFi.RSSI() : 0) + "},\"uptime\":" + millis() / 1000 +
                ",\"hang_resets\":" + wdtResets + ",\"reset\":\"" + resetWhy + "\"}";
  sendJson(200, json);
}

void handleScan() {
  int n = WiFi.scanNetworks();   // chan khoang 2-3 giay, chi dung luc cai dat
  String json = "[";
  for (int i = 0; i < n; i++) {
    if (i) json += ",";
    json += "{\"ssid\":\"" + jsonEsc(WiFi.SSID(i)) + "\",\"rssi\":" + WiFi.RSSI(i) + "}";
  }
  json += "]";
  WiFi.scanDelete();
  server.send(200, "application/json", json);
}

void handleWifiPage() { server.send(200, "text/html; charset=utf-8", kWifiPage); }

void handleWifiSave() {
  String ssid = server.arg("ssid");
  ssid.trim();
  if (!ssid.length() || ssid.length() > 32 || server.arg("pass").length() > 63) {
    server.send(400, "application/json", "{\"msg\":\"Tên WiFi hoặc mật khẩu không hợp lệ\"}");
    return;
  }
  staSsid = ssid;
  staPass = server.arg("pass");
  prefs.putString("ssid", staSsid);
  prefs.putString("pass", staPass);
  server.send(200, "application/json", "{\"msg\":\"Đã lưu, đang kết nối...\"}");
  delay(200);
  staBegin();
}

// ---------------- Bluetooth (BLE) ----------------
// PC ghi vao RX: "<so> <duong dan>?<tham so>\n" (chia goi tuy y). ESP32 notify o TX:
// "<so> <ma> <so byte json> <json>\n". Noi xong phai chung minh biet mat khau (kApPass):
// "hello" -> nonce, "auth?h=HMAC-SHA256(mat khau, nonce)". Cac trang WiFi (/wifi, /scan) khong co qua BLE.
const char *kBleService = "7e1d0001-5c1a-4b8e-9a53-2f6d1c0a52e1";
const char *kBleRx      = "7e1d0002-5c1a-4b8e-9a53-2f6d1c0a52e1";
const char *kBleTx      = "7e1d0003-5c1a-4b8e-9a53-2f6d1c0a52e1";
const size_t kBleMaxReq = 12288;
const uint32_t kBleAuthMs = 10000;      // noi ma khong xac thuc thi ngat, nhuong cho PC
NimBLECharacteristic *bleTx = nullptr;
QueueHandle_t bleQueue;                 // String* : lenh da du dong, xu ly trong loop()
volatile bool bleUp = false, bleDrop = false;
volatile uint16_t bleMtu = 23, bleConn = 0;
volatile uint32_t bleSinceMs = 0;
bool   bleAuthed = false;               // chi loop() ghi
String bleNonce, bleIn;

class BleServerCb : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer *sv, NimBLEConnInfo &ci) override {
    bleUp = true; bleDrop = true; bleMtu = ci.getMTU(); bleIn = "";
    bleConn = ci.getConnHandle(); bleSinceMs = millis();
    sv->updateConnParams(ci.getConnHandle(), 12, 24, 0, 400);   // 15-30 ms: tra loi nhanh
  }
  void onDisconnect(NimBLEServer *, NimBLEConnInfo &, int) override { bleUp = false; bleDrop = true; bleIn = ""; }
  void onMTUChange(uint16_t mtu, NimBLEConnInfo &) override { bleMtu = mtu; }
} bleServerCb;

class BleRxCb : public NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic *c, NimBLEConnInfo &) override {
    NimBLEAttValue v = c->getValue();
    for (size_t i = 0; i < v.size(); i++) {
      char ch = (char)v.data()[i];
      if (ch != '\n') { if (bleIn.length() < kBleMaxReq) bleIn += ch; continue; }
      String *req = new String(bleIn);
      bleIn = "";
      if (xQueueSend(bleQueue, &req, 0) != pdTRUE) delete req;
    }
  }
} bleRxCb;

String hmacHex(const String &key, const String &msg) {
  uint8_t d[32];
  mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), (const uint8_t *)key.c_str(), key.length(),
                  (const uint8_t *)msg.c_str(), msg.length(), d);
  String o;
  char b[3];
  for (uint8_t x : d) { snprintf(b, sizeof b, "%02x", x); o += b; }
  return o;
}

void bleReply(int code, const String &body) {
  if (!bleUp) return;
  String r = String(bleReqId) + " " + code + " " + body.length() + " " + body + "\n";
  size_t chunk = bleMtu > 23 ? min<size_t>(bleMtu - 3, 500) : 20;
  for (size_t i = 0; i < r.length() && bleUp; i += chunk) {
    size_t n = min<size_t>(chunk, r.length() - i);
    for (uint8_t t = 0; t < 40 && bleUp && !bleTx->notify((const uint8_t *)r.c_str() + i, n); t++) delay(5);   // het bo dem: cho
  }
}

void bleBegin() {
  bleQueue = xQueueCreate(4, sizeof(String *));
  NimBLEDevice::init(kApSsid);
  NimBLEDevice::setMTU(517);
  NimBLEDevice::setPower(9);
  NimBLEServer *sv = NimBLEDevice::createServer();
  sv->setCallbacks(&bleServerCb, false);
  sv->advertiseOnDisconnect(true);
  NimBLEService *svc = sv->createService(kBleService);
  svc->createCharacteristic(kBleRx, NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::WRITE_NR, 512)->setCallbacks(&bleRxCb);
  bleTx = svc->createCharacteristic(kBleTx, NIMBLE_PROPERTY::NOTIFY, 512);
  svc->start();
  NimBLEAdvertising *adv = NimBLEDevice::getAdvertising();
  adv->addServiceUUID(kBleService);
  adv->enableScanResponse(true);
  adv->setName(kApSsid);
  adv->setMinInterval(800);             // 0,5 s (don vi 0,625 ms): quang ba thua de WiFi do cham (do 19/12: 121 -> ~100 ms)
  adv->setMaxInterval(880);
  adv->start();
}

struct Route { const char *path; void (*fn)(); };
const Route kBleRoutes[] = {
  {"/state", handleState}, {"/ac", handleAc}, {"/sensor", handleSensor}, {"/info", handleInfo},
  {"/learn", handleLearnStart}, {"/learn/result", handleLearnResult}, {"/learn/stop", handleLearnStop},
  {"/send", handleSend}, {"/timer", handleTimerSet}, {"/timer/del", handleTimerDel}, {"/timers", handleTimers},
};

void serviceBle() {
  // Tu chua: lan noi hong nua chung (PC vua thuc day, 21/12) co the lam NimBLE khong quang ba lai sau khi ngat,
  // ESP32 "tang hinh" toi khi khoi dong lai. Cu 3 s kiem tra: khong ai noi ma khong quang ba thi bat lai.
  static uint32_t advCheckMs = 0;
  if (millis() - advCheckMs > 3000) {
    advCheckMs = millis();
    NimBLEServer *sv = NimBLEDevice::getServer();
    NimBLEAdvertising *adv = NimBLEDevice::getAdvertising();
    if (sv->getConnectedCount() == 0 && !adv->isAdvertising()) {
      Serial.println(F("[ble] khong quang ba: bat lai"));
      bleUp = false;
      adv->start();
    }
  }
  if (bleDrop) {                        // vua noi / vua ngat: phai xac thuc lai
    bleDrop = false; bleAuthed = false; bleNonce = "";
    esp_coex_preference_set(bleUp ? ESP_COEX_PREFER_BALANCE : ESP_COEX_PREFER_WIFI);
    Serial.println(bleUp ? F("[ble] PC da noi") : F("[ble] PC da ngat"));
  }
  if (bleUp && !bleAuthed && millis() - bleSinceMs > kBleAuthMs) {
    bleSinceMs = millis();
    NimBLEDevice::getServer()->disconnect(bleConn);
  }
  String *req;
  if (xQueueReceive(bleQueue, &req, 0) != pdTRUE) return;
  int sp = req->indexOf(' ');
  bleReqId = strtoul(req->c_str(), nullptr, 10);
  String path = sp > 0 ? req->substring(sp + 1) : String("");
  delete req;
  int q = path.indexOf('?');
  bleArgs = q >= 0 ? path.substring(q + 1) : String("");
  if (q >= 0) path.remove(q);
  viaBle = true;
  if (path == "hello") {
    char n[33];
    for (int i = 0; i < 4; i++) snprintf(n + i * 8, 9, "%08lx", (unsigned long)esp_random());
    bleNonce = n;
    sendJson(200, "{\"nonce\":\"" + bleNonce + "\"}");
  } else if (path == "auth") {
    bleAuthed = bleNonce.length() && arg("h") == hmacHex(kApPass, bleNonce);
    bleNonce = "";                      // moi nonce chi thu 1 lan
    sendJson(bleAuthed ? 200 : 401, bleAuthed ? "{\"ok\":true}" : "{\"ok\":false}");
  } else if (!bleAuthed) {
    sendJson(401, "{\"ok\":false}");
  } else {
    const Route *hit = nullptr;
    for (const Route &r : kBleRoutes) if (path == r.path) hit = &r;
    if (hit) hit->fn();
    else sendJson(404, "{\"ok\":false}");
  }
  viaBle = false;
  bleArgs = "";
}

// ---------------- Nhan tin hieu IR ----------------
void handleIrCapture() {
  uint8_t fb[24];
  uint16_t *raw = nullptr, len = 0;
  uint16_t nbits = decodeFrame(results, fb, sizeof(fb), &raw, &len);
  AcState s = ac;
  uint8_t action;
  digitalWrite(kLedPin, HIGH); delay(40); digitalWrite(kLedPin, LOW);

  if (nbits == 152 && parseSanyo152(fb, s, action)) {
    ac = s;               // dong bo theo remote that
    markDirty();
    printState(action == ACT_ON ? "[remote] BAT ->" : action == ACT_OFF ? "[remote] TAT ->" : "[remote] ->");
  } else {
    Serial.println(F("------------------------------------------"));
    Serial.print(resultToHumanReadableBasic(&results));
    if (len > 200) {
      Serial.printf("Manual    : %u bit, bytes:", nbits);
      for (uint16_t b = 0; b < (nbits + 7) / 8; b++) Serial.printf(" %02X", fb[b]);
      Serial.println();
      Serial.print(F("Raw       :"));
      for (uint16_t k = 0; k < len; k++) { Serial.print(' '); Serial.print(raw[k]); }
      Serial.println();
    }
  }
  delete[] raw;
}

// ---------------- Setup / loop ----------------
void setup() {
  Serial.begin(115200);
  pinMode(kBootPin, INPUT_PULLUP);
  pinMode(kLedPin, OUTPUT);
  digitalWrite(kLedPin, LOW);

  prefs.begin("acremote", false);
  loadState();

  irsend.begin();
  irrecv.setUnknownThreshold(kMinUnknownSize);
  irrecv.enableIRIn();
  dht.begin();

  WiFi.setHostname(kHostname);   // phai goi truoc WiFi.mode()
  WiFi.mode(WIFI_AP_STA);
  bool apOk = WiFi.softAP(kApSsid, kApPass);
  WiFi.setSleep(true);           // bat buoc khi dung chung anten voi Bluetooth (tat thi ESP32 tu khoi dong lai)
  WiFi.setAutoReconnect(true);
  staSsid = prefs.getString("ssid", "");
  staPass = prefs.getString("pass", "");

  server.on("/", handleRoot);
  server.on("/state", handleState);
  server.on("/ac", handleAc);
  server.on("/sensor", handleSensor);
  server.on("/info", handleInfo);
  server.on("/learn", handleLearnStart);
  server.on("/learn/result", handleLearnResult);
  server.on("/learn/stop", handleLearnStop);
  server.on("/send", handleSend);
  server.on("/timer", HTTP_POST, handleTimerSet);
  server.on("/timer/del", handleTimerDel);
  server.on("/timers", handleTimers);
  server.on("/scan", handleScan);
  server.on("/wifi", HTTP_GET, handleWifiPage);
  server.on("/wifi", HTTP_POST, handleWifiSave);
  server.begin();
  bootId = esp_random() >> 1;
  restoreTimers();               // sau bootId: khoi dong mem do cho canh thi giu boot id cu va hen gio
  bleBegin();
  esp_coex_preference_set(ESP_COEX_PREFER_WIFI);
  if (MDNS.begin(kHostname)) MDNS.addService("http", "tcp", 80);

  delay(300);
  Serial.println();
  Serial.println(F("=== AC REMOTE (SANYO_AC152) san sang ==="));
  Serial.printf("WiFi AP '%s': %s | http://%s\n", kApSsid, apOk ? "OK" : "LOI",
                WiFi.softAPIP().toString().c_str());
  if (staSsid.length()) staBegin();
  else Serial.println(F("[wifi] Chua cai WiFi nha: vao http://192.168.4.1/wifi de nhap"));
  Serial.println(F("Lenh: p=trang thai, o=bat, x=tat, +/-=nhiet do, t=DHT11"));
  printState("[luu]");
  watchdogBegin();
}

void loop() {
  loopBeatMs = millis();
  server.handleClient();
  serviceBle();
  serviceTx();   // ngay sau web de lenh vua nhan duoc phat lien
  serviceSta();
  serviceTimers();

  if (stateDirty && millis() - stateDirtyMs >= kSaveDelayMs) saveState();

  if (millis() - dhtLastTryMs >= kDhtIntervalMs) readDht();

  if (learnOn && (int32_t)(millis() - learnUntilMs) > 0) {
    learnOn = false;
    Serial.println(F("[hoc] Het gio, khong bat duoc tin hieu"));
  }
  if (!rxPaused && irrecv.decode(&results)) {
    if (learnOn) handleLearnCapture();
    else handleIrCapture();
  }

  // Nut BOOT: bat / tat
  static bool bootWasDown = false;
  bool bootDown = digitalRead(kBootPin) == LOW;
  if (bootDown && !bootWasDown) {
    delay(30);
    if (digitalRead(kBootPin) == LOW) {
      ac.power = !ac.power;
      sendAc(ac.power ? ACT_ON : ACT_OFF);
      markDirty();
    }
  }
  bootWasDown = bootDown;

  if (Serial.available()) {
    char c = Serial.read();
    switch (c) {
      case 'p': case 'P': printState("[trang thai]"); break;
      case 'H': Serial.println(F("[thu] treo loop de thu cho canh")); for (;;) delay(100); break;
      case 't': case 'T': printDht(); break;
      case 'q': case 'Q': txQualityTest(); break;
      case 'o': case 'O': ac.power = 1; sendAc(ACT_ON); markDirty(); break;
      case 'x': case 'X': ac.power = 0; sendAc(ACT_OFF); markDirty(); break;
      case '+': if (ac.temp < kTempMax) ac.temp++; if (ac.power) sendAc(ACT_NONE); markDirty(); break;
      case '-': if (ac.temp > kTempMin) ac.temp--; if (ac.power) sendAc(ACT_NONE); markDirty(); break;
    }
  }
}

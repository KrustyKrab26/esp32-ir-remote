// irtool: chay thu vien IRremoteESP8266 tren PC (che do UNIT_TEST) de
//   - nhan dien giao thuc / model / trang thai dieu hoa tu day xung ESP32 bat duoc
//   - tao day xung cho bat ky trang thai nao cua 1 trong ~64 giao thuc ma IRac ho tro
// ESP32 chi can bat va phat xung tho, khong phai nap ca thu vien IRac.
//
// Giao tiep: moi dong stdin la 1 lenh, moi lenh tra ve dung 1 dong JSON tren stdout.
//   protocols
//   decode 9000,4500,560,...                      (micro giay, mark truoc)
//   state proto=DAIKIN bits=280 hex=11DA27...     (ket qua ESP32 da giai ma san)
//   state proto=COOLIX bits=24 value=B2BFD0
//   encode proto=DAIKIN model=-1 power=1 mode=cool temp=25 fan=auto swingv=auto
//          [swingh= quiet= turbo= econo= light= filter= clean= beep= sleep= clock= celsius=]
//          [p.power=0 p.mode=cool ...]   trang thai truoc do (giao thuc dung nut bat/tat dang dao)
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

#include "IRac.h"
#include "IRrecv.h"
#include "IRsend.h"
#include "IRutils.h"
#include "IRsend_test.h"

std::vector<uint32_t> g_irOut;
uint32_t g_irFreq = 0;

static const char *kModes[] = {"off", "auto", "cool", "heat", "dry", "fan"};  // -1..4
static const char *kFans[] = {"auto", "min", "low", "medium", "high", "max", "mediumhigh"};
static const char *kSwingV[] = {"off", "auto", "highest", "high", "middle", "low", "lowest", "uppermiddle"};
static const char *kSwingH[] = {"off", "auto", "leftmax", "left", "middle", "right", "rightmax", "wide"};

static int lookup(const char *const *names, int n, int base, const std::string &v, int def) {
  for (int i = 0; i < n; i++)
    if (v == names[i]) return i + base;
  char *end;
  long x = strtol(v.c_str(), &end, 10);
  if (*end == 0 && !v.empty()) return (int)x;
  return def;
}
static const char *name(const char *const *names, int n, int base, int v) {
  int i = v - base;
  return (i >= 0 && i < n) ? names[i] : "?";
}

static std::string esc(const std::string &s) {
  std::string o;
  for (unsigned char c : s) {
    if (c == '"' || c == '\\') { o += '\\'; o += (char)c; }
    else if (c == '\n') o += "\\n";
    else if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); o += b; }
    else o += (char)c;
  }
  return o;
}

static std::string stateJson(const stdAc::state_t &s) {
  std::ostringstream j;
  j << "\"model\":" << s.model
    << ",\"model_name\":\"" << esc(irutils::modelToStr(s.protocol, s.model)) << "\""
    << ",\"power\":" << (s.power ? "true" : "false")
    << ",\"mode\":\"" << name(kModes, 6, -1, (int)s.mode) << "\""
    << ",\"temp\":" << s.degrees
    << ",\"celsius\":" << (s.celsius ? "true" : "false")
    << ",\"fan\":\"" << name(kFans, 7, 0, (int)s.fanspeed) << "\""
    << ",\"swingv\":\"" << name(kSwingV, 8, -1, (int)s.swingv) << "\""
    << ",\"swingh\":\"" << name(kSwingH, 8, -1, (int)s.swingh) << "\""
    << ",\"quiet\":" << (s.quiet ? "true" : "false")
    << ",\"turbo\":" << (s.turbo ? "true" : "false")
    << ",\"econo\":" << (s.econo ? "true" : "false")
    << ",\"light\":" << (s.light ? "true" : "false")
    << ",\"filter\":" << (s.filter ? "true" : "false")
    << ",\"clean\":" << (s.clean ? "true" : "false")
    << ",\"beep\":" << (s.beep ? "true" : "false")
    << ",\"sleep\":" << s.sleep << ",\"clock\":" << s.clock;
  return j.str();
}

// Mo ta 1 ket qua giai ma (giao thuc + noi dung + trang thai dieu hoa neu co).
static std::string resultJson(const decode_results &r) {
  std::ostringstream j;
  j << "{\"ok\":true,\"proto\":\"" << esc(typeToString(r.decode_type, r.repeat)) << "\""
    << ",\"bits\":" << r.bits;
  if (hasACState(r.decode_type)) {
    j << ",\"state\":\"";
    for (uint16_t i = 0; i < r.bits / 8; i++) {
      char b[3]; snprintf(b, sizeof b, "%02X", r.state[i]); j << b;
    }
    j << "\"";
  } else {
    j << ",\"value\":\"" << uint64ToString(r.value, 16) << "\"";
  }
  stdAc::state_t s;
  bool isAc = IRac::isProtocolSupported(r.decode_type) && IRAcUtils::decodeToState(&r, &s);
  j << ",\"ac\":" << (isAc ? "true" : "false");
  if (isAc) j << "," << stateJson(s);
  j << ",\"desc\":\"" << esc(IRAcUtils::resultAcToString(&r)) << "\"}";
  return j.str();
}

static IRrecv *g_recv = nullptr;

static bool decodeRaw(const std::vector<uint32_t> &us, decode_results *r, std::vector<uint16_t> *buf) {
  buf->assign(us.size() + 2, 0);
  for (size_t i = 0; i < us.size(); i++) {
    uint32_t t = us[i] / kRawTick;
    (*buf)[i + 1] = t > 0xFFFF ? 0xFFFF : (uint16_t)t;
  }
  r->rawbuf = buf->data();
  r->rawlen = (uint16_t)(us.size() + 1);
  r->overflow = false;
  r->repeat = false;
  return g_recv->decode(r);
}

static std::vector<uint32_t> parseCsv(const std::string &s) {
  std::vector<uint32_t> v;
  const char *p = s.c_str();
  while (*p) {
    char *end;
    unsigned long x = strtoul(p, &end, 10);
    if (end == p) { p++; continue; }
    v.push_back((uint32_t)x);
    p = end;
  }
  return v;
}

static std::map<std::string, std::string> parseKv(std::istringstream &in) {
  std::map<std::string, std::string> kv;
  std::string tok;
  while (in >> tok) {
    size_t eq = tok.find('=');
    if (eq != std::string::npos) kv[tok.substr(0, eq)] = tok.substr(eq + 1);
  }
  return kv;
}

static bool flag(const std::map<std::string, std::string> &kv, const std::string &k, bool def) {
  auto it = kv.find(k);
  if (it == kv.end()) return def;
  return it->second == "1" || it->second == "true" || it->second == "on";
}
static std::string get(const std::map<std::string, std::string> &kv, const std::string &k, const std::string &def = "") {
  auto it = kv.find(k);
  return it == kv.end() ? def : it->second;
}

static void fillState(const std::map<std::string, std::string> &kv, const std::string &pre,
                      decode_type_t proto, stdAc::state_t *s) {
  IRac::initState(s);
  s->protocol = proto;
  s->model = (int16_t)atoi(get(kv, pre + "model", get(kv, "model", "-1")).c_str());
  s->power = flag(kv, pre + "power", false);
  s->mode = (stdAc::opmode_t)lookup(kModes, 6, -1, get(kv, pre + "mode", "auto"), 0);
  s->degrees = (float)atof(get(kv, pre + "temp", "25").c_str());
  s->celsius = flag(kv, pre + "celsius", true);
  s->fanspeed = (stdAc::fanspeed_t)lookup(kFans, 7, 0, get(kv, pre + "fan", "auto"), 0);
  s->swingv = (stdAc::swingv_t)lookup(kSwingV, 8, -1, get(kv, pre + "swingv", "off"), -1);
  s->swingh = (stdAc::swingh_t)lookup(kSwingH, 8, -1, get(kv, pre + "swingh", "off"), -1);
  s->quiet = flag(kv, pre + "quiet", false);
  s->turbo = flag(kv, pre + "turbo", false);
  s->econo = flag(kv, pre + "econo", false);
  s->light = flag(kv, pre + "light", false);
  s->filter = flag(kv, pre + "filter", false);
  s->clean = flag(kv, pre + "clean", false);
  s->beep = flag(kv, pre + "beep", false);
  s->sleep = (int16_t)atoi(get(kv, pre + "sleep", "-1").c_str());
  s->clock = (int16_t)atoi(get(kv, pre + "clock", "-1").c_str());
}

static std::string err(const std::string &m) { return "{\"ok\":false,\"msg\":\"" + esc(m) + "\"}"; }

static std::string handle(const std::string &line) {
  std::istringstream in(line);
  std::string cmd;
  in >> cmd;
  if (cmd == "ping") return "{\"ok\":true}";

  if (cmd == "protocols") {
    std::ostringstream j;
    j << "{\"ok\":true,\"protocols\":[";
    bool first = true;
    for (int t = 0; t <= kLastDecodeType; t++) {
      if (!IRac::isProtocolSupported((decode_type_t)t)) continue;
      j << (first ? "" : ",") << "\"" << esc(typeToString((decode_type_t)t)) << "\"";
      first = false;
    }
    j << "]}";
    return j.str();
  }

  if (cmd == "decode") {
    std::string csv;
    in >> csv;
    std::vector<uint32_t> us = parseCsv(csv);
    if (us.size() < 4) return err("day xung qua ngan");
    decode_results r;
    std::vector<uint16_t> buf;
    if (!decodeRaw(us, &r, &buf)) return err("khong giai ma duoc");
    return resultJson(r);
  }

  if (cmd == "state") {
    auto kv = parseKv(in);
    decode_results r;
    memset(&r, 0, sizeof r);
    r.decode_type = strToDecodeType(get(kv, "proto").c_str());
    if (r.decode_type == decode_type_t::UNKNOWN) return err("giao thuc la");
    r.bits = (uint16_t)atoi(get(kv, "bits", "0").c_str());
    std::string hex = get(kv, "hex");
    if (!hex.empty()) {
      size_t n = hex.size() / 2;
      if (n > kStateSizeMax) return err("ma qua dai");
      for (size_t i = 0; i < n; i++) r.state[i] = (uint8_t)strtoul(hex.substr(i * 2, 2).c_str(), nullptr, 16);
      if (!r.bits) r.bits = (uint16_t)(n * 8);
    } else {
      r.value = strtoull(get(kv, "value", "0").c_str(), nullptr, 16);
      if (!r.bits) r.bits = IRsend::defaultBits(r.decode_type);
    }
    return resultJson(r);
  }

  if (cmd == "encode") {
    auto kv = parseKv(in);
    decode_type_t proto = strToDecodeType(get(kv, "proto").c_str());
    if (!IRac::isProtocolSupported(proto)) return err("giao thuc khong ho tro dieu khien day du");
    stdAc::state_t want, prev;
    fillState(kv, "", proto, &want);
    bool hasPrev = kv.count("p.power") > 0;
    if (hasPrev) fillState(kv, "p.", proto, &prev);
    IRac ac(0);
    g_irOut.clear();
    g_irFreq = 0;
    if (!ac.sendAc(want, hasPrev ? &prev : nullptr)) return err("thu vien khong tao duoc lenh");
    if (g_irOut.size() < 4) return err("lenh rong");

    // Tu kiem tra: giai ma lai chinh day xung vua tao.
    std::string check = "null";
    {
      decode_results r;
      std::vector<uint16_t> buf;
      if (decodeRaw(g_irOut, &r, &buf)) check = resultJson(r);
    }
    std::vector<uint32_t> out = g_irOut;
    if (out.size() % 2 == 0) out.pop_back();  // bo khoang lang cuoi
    std::ostringstream j;
    j << "{\"ok\":true,\"khz\":" << (g_irFreq ? (g_irFreq + 500) / 1000 : 38) << ",\"raw\":[";
    for (size_t i = 0; i < out.size(); i++) j << (i ? "," : "") << (out[i] > 65000 ? 65000 : out[i]);
    j << "],\"check\":" << check << "}";
    return j.str();
  }
  return err("lenh la: " + cmd);
}

int main() {
  std::ios::sync_with_stdio(false);
  IRrecv recv(0, 1024, 50, false);
  recv.setUnknownThreshold(12);
  g_recv = &recv;
  std::string line;
  while (std::getline(std::cin, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    if (line.empty()) continue;
    if (line == "quit") break;
    std::cout << handle(line) << "\n";
    std::cout.flush();
  }
  return 0;
}

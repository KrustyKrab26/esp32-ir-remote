// Thay cho test/IRsend_test.h cua IRremoteESP8266 khi build irtool tren PC.
// Moi doi tuong IRsendTest (ke ca doi tuong tam ma IRac tao ben trong sendAc)
// ghi mark/space vao bo dem chung g_irOut, nen ta lay duoc nguyen day xung
// ma thu vien se phat cho bat ky giao thuc dieu hoa nao.
#ifndef TEST_IRSEND_TEST_H_
#define TEST_IRSEND_TEST_H_

#define __STDC_LIMIT_MACROS
#include <stdint.h>
#include <string>
#include <vector>
#include "IRrecv.h"
#include "IRsend.h"
#include "IRtimer.h"

#define OUTPUT_BUF 16U
#define RAW_BUF 16U

extern uint32_t _IRtimer_unittest_now;
extern std::vector<uint32_t> g_irOut;  // mark, space, mark, ... (micro giay)
extern uint32_t g_irFreq;               // tan so song mang cua lan mark dau tien

class IRsendTest : public IRsend {
 public:
  uint16_t rawbuf[RAW_BUF];
  decode_results capture;

  explicit IRsendTest(uint16_t x, bool i = false, bool j = true)
      : IRsend(x, i, j) {
    reset();
  }

  void reset() {
    for (uint16_t i = 0; i < RAW_BUF; i++) rawbuf[i] = 0;
    capture.rawbuf = rawbuf;
    capture.rawlen = 0;
    capture.overflow = false;
    capture.repeat = false;
  }
  std::string outputStr() { return ""; }
  // Chi de IRac.cpp (macro OUTPUT_DECODE_RESULTS_FOR_UT) bien dich duoc; irtool khong dung.
  void makeDecodeResult(uint16_t offset = 0) { (void)offset; reset(); }
  void addGap(uint32_t usecs) { space(usecs); }

  uint16_t mark(uint16_t usec) {
    IRtimer::add(usec);
    if (!g_irFreq) g_irFreq = _freq_unittest;
    if (g_irOut.size() % 2 == 1) g_irOut.back() += usec;
    else g_irOut.push_back(usec);
    return 0;
  }

  void space(uint32_t usec) {
    IRtimer::add(usec);
    if (g_irOut.empty()) return;  // bo khoang lang truoc xung dau tien
    if (g_irOut.size() % 2 == 0) g_irOut.back() += usec;
    else g_irOut.push_back(usec);
  }
};

#endif  // TEST_IRSEND_TEST_H_

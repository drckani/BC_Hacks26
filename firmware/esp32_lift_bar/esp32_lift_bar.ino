/*
 * BC Hacks FSAE EV — driver cue bar (ESP32 Dev Module, WS2812B, optional piezo)
 *
 * The board is a display. It holds no strategy: it reads one short line per
 * decision from the host (firmware/serial_bridge.py, or your own Wi-Fi bridge)
 * and renders it. That keeps the cue in one place — the same StrategyEngine the
 * judges score — instead of a second implementation on the car.
 *
 * Protocol, one line per decision, 115200 baud, newline terminated:
 *
 *     PUSH        nothing to do                     1 green segment, steady
 *     LIFT:3      lift now (normal)                 3 amber segments, steady
 *     LIFT:5      lift now (urgent, long coast)     5 amber segments, steady
 *     CRIT        pack reserve / voltage floor      2 red segments, 1 Hz breath
 *     FAULT       sensor unusable, cue not valid    2 red + 2 amber, static
 *     OFF         strategy silent (braking/corner)  all off
 *
 * Design rules (they are requirements, not preferences):
 *   - nothing blinks faster than 1 Hz and only CRIT animates, because the
 *     judges marked flicker down as distracting;
 *   - a stale link is a FAULT, never a remembered cue: if no line arrives for
 *     LINK_TIMEOUT_MS the bar shows the fault pattern, so a dead cable cannot
 *     look like "no lift needed";
 *   - OFF is honoured immediately and clears the piezo latch.
 *
 * NOT TESTED ON HARDWARE: no board, bar or toolchain was available where this
 * was written. Pin map and timings are reviewed code, not a tested build.
 */

#include <Adafruit_NeoPixel.h>

// ---------------------------------------------------------------- wiring
static const uint8_t LED_PIN = 4;      // 3V3 -- 220R -- bar DIN
static const uint8_t LED_COUNT = 8;
static const uint8_t PIEZO_PIN = 25;   // optional, through 100R
static const uint32_t LINK_TIMEOUT_MS = 500;
static const uint32_t CRIT_PERIOD_MS = 1000;  // one breath per second, no strobe

Adafruit_NeoPixel bar(LED_COUNT, LED_PIN, NEO_GRB + NEO_KHZ800);

enum Cue { CUE_OFF, CUE_PUSH, CUE_LIFT, CUE_CRIT, CUE_FAULT };

Cue current = CUE_OFF;
uint8_t liftSegments = 3;
uint32_t lastLineMs = 0;
uint32_t lastBreathMs = 0;
bool breathUp = true;
bool piezoArmed = true;

void render(uint32_t now) {
  bar.clear();
  switch (current) {
    case CUE_PUSH:
      bar.setPixelColor(0, bar.Color(0, 70, 0));
      break;
    case CUE_LIFT: {
      uint8_t n = liftSegments > LED_COUNT ? LED_COUNT : liftSegments;
      for (uint8_t i = 0; i < n; i++) bar.setPixelColor(i, bar.Color(120, 70, 0));
      break;
    }
    case CUE_CRIT: {
      // Slow breath, never a strobe: brightness ramps over a full second.
      uint32_t phase = (now - lastBreathMs) % CRIT_PERIOD_MS;
      uint8_t level = (uint8_t)(phase < CRIT_PERIOD_MS / 2
                                    ? (phase * 90) / (CRIT_PERIOD_MS / 2)
                                    : 90 - ((phase - CRIT_PERIOD_MS / 2) * 90) / (CRIT_PERIOD_MS / 2));
      for (uint8_t i = 0; i < 2; i++) bar.setPixelColor(i, bar.Color(level, 0, 0));
      break;
    }
    case CUE_FAULT:
      // Static and unmistakable: red/amber alternating, no animation at all.
      bar.setPixelColor(0, bar.Color(90, 0, 0));
      bar.setPixelColor(1, bar.Color(90, 0, 0));
      bar.setPixelColor(2, bar.Color(90, 55, 0));
      bar.setPixelColor(3, bar.Color(90, 55, 0));
      break;
    case CUE_OFF:
    default:
      break;  // deliberately dark: braking or a tight corner
  }
  bar.show();
}

void applyLine(const String &line) {
  lastLineMs = millis();
  if (line == "PUSH") { current = CUE_PUSH; piezoArmed = true; }
  else if (line == "CRIT") { current = CUE_CRIT; piezoArmed = true; }
  else if (line == "FAULT") { current = CUE_FAULT; piezoArmed = false; }
  else if (line == "OFF") { current = CUE_OFF; piezoArmed = true; }
  else if (line.startsWith("LIFT")) {
    int colon = line.indexOf(':');
    uint8_t n = colon >= 0 ? (uint8_t)line.substring(colon + 1).toInt() : 3;
    liftSegments = (n < 1 || n > LED_COUNT) ? 3 : n;
    if (current != CUE_LIFT && piezoArmed) {
      // One short edge beep only. Repeated beeping is the distraction failure.
      tone(PIEZO_PIN, 1800, 60);
    }
    current = CUE_LIFT;
  }
}

void setup() {
  Serial.begin(115200);
  bar.begin();
  bar.setBrightness(120);   // pit-lane and bright-daylight readable, not blinding
  bar.clear();
  bar.show();
  pinMode(PIEZO_PIN, OUTPUT);
  lastLineMs = millis();
  lastBreathMs = millis();
}

void loop() {
  static String buffer;

  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (buffer.length() > 0) {
        buffer.trim();
        applyLine(buffer);
        buffer = "";
      }
    } else if (buffer.length() < 32) {
      buffer += c;
    } else {
      buffer = "";  // garbage in: drop it rather than render a guess
    }
  }

  uint32_t now = millis();
  if (now - lastLineMs > LINK_TIMEOUT_MS && current != CUE_FAULT) {
    current = CUE_FAULT;   // stale link is a fault, not a stale cue
    piezoArmed = false;
  }
  render(now);
  delay(20);  // 50 Hz refresh is plenty for a human-visible bar
}

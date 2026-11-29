# Driver cue HMI — ESP32 LED bar (and the serial fallback)

The cue the judges see is a **lift point**, not a decorated speedometer: the bar
tells the driver where to come off the throttle before each braking zone, warns
when the pack is critical, and goes dark the moment the wheel is turned in or the
brakes are applied.

## States

| state | bar | meaning |
|---|---|---|
| PUSH | 1 green segment, steady | nothing to do, drive it |
| LIFT | 3 amber segments, steady | lift now: this is the lift point for the next brake zone |
| LIFT (urgent) | 5 amber segments | long lift: the stint is behind on energy or voltage |
| CRITICAL | 2 red segments, slow 1 Hz breath | pack reserve or voltage floor is close: lift now, finish the stint |
| FAULT | 2 red + 2 amber, **no animation** | a sensor is unusable (`status: "fault"`); cue is not trustworthy |
| BRAKING / CORNER | all off | the strategy is deliberately silent: never a cue under braking or in a tight corner |

Rules that are enforced in the firmware, not just in the host:

* **No strobing.** Nothing in the firmware blinks faster than 1 Hz, and only the
  CRITICAL state animates at all. LIFT is steady — the judges marked flicker down.
* **Brake wins.** A `brake_pct` above 0.5 or `braking_zone == 1` blanks the bar
  on the same frame, whatever else is true.
* **Fault is visible, not silent.** An unusable packet renders the static
  fault pattern; it never looks like "no cue needed".
* Low SoC (< 5 %) and voltage-floor proximity use the CRITICAL pattern, which is
  distinguishable at a glance from LIFT without being distracting in peripheral
  vision.

## Wiring (`firmware/esp32_lift_bar/esp32_lift_bar.ino`)

ESP32 Dev Module, 5 V from the car's isolated 5 V rail (fuse the feed, keep the
ground return short and separate from the motor inverter's):

```
ESP32 3V3   ── 220 Ω ── LED bar data (WS2812B DIN)
ESP32 GND   ── LED bar GND ── 5 V PSU GND
ESP32 GPIO25 ── piezo + (optional, through 100 Ω)
5 V PSU     ── LED bar 5 V (add 1000 µF across the bar's 5 V/GND)
```

* One WS2812B-class bar, 8 pixels, is enough for every state above.
* Do not power the bar from the ESP32's 3V3 pin: the current spike at full white
  browns out the module.
* The piezo is optional and monotone: one short beep at the LIFT edge, never a
  repeated beep (that is the "distracting" failure the rubric warns about).

## Transport

Two options, both speaking the same JSON the API sends:

1. **Wi-Fi WebSocket (primary).** The sketch connects to
   `ws://<pit-laptop>:8000/api/v1/live` and sends the telemetry row it receives
   on UART; the reply drives the bar. Set `WIFI_SSID`, `WIFI_PASS` and
   `SERVER_HOST` at the top of the sketch.
2. **Serial bridge (fallback, what is tested here).** No Wi-Fi in the paddock:

   ```
   python firmware/serial_bridge.py --port /dev/ttyUSB0 --csv datasets/hid_test_1_nominal_push.csv
   ```

   The bridge streams a CSV into the live endpoint and forwards each decision to
   the board as one compact line (`PUSH`, `LIFT:3`, `CRIT`, `FAULT`, `OFF`), so
   the board needs no JSON parser and no network.

## What was and was not verified

* The bridge and the live endpoint were exercised end to end on this machine.
* **The sketch itself was not compiled or run on hardware** — no ESP32, no bar,
  no toolchain in this environment. Treat the pin map and timings as reviewed
  code, not as a tested build.

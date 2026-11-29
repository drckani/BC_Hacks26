# Driver cue HMI — ESP32 serial LED bar (source only, not verified)

The cue the judges see is a **lift point**, not a decorated speedometer: the bar
tells the driver where to come off the throttle before a braking zone, warns
when the pack is critical, and goes dark the moment the wheel is turned in or the
brakes are applied.

The host now issues a lift before **every** braking approach — it opens at the
latched lift point (22 m minimum) and hands over to `BRAKE` 12 m out, so the
sequence on the bar is always push → lift → brake. The sketch already renders
`OFF` for `BRAKE` and for the corner phase, so no firmware change was needed for
that policy.

**Status: source sketch, never compiled or flashed.** There is no board, LED bar
or Arduino toolchain in this environment, and no host bridge is shipped any
more. This directory is therefore kept out of the demo: nothing in the running
product imports or starts it.

## States

| state | bar | meaning |
|---|---|---|
| PUSH | 1 green segment, steady | nothing to do, drive it |
| LIFT | 3 purple segments, steady | lift now: this is the lift point for the next brake zone |
| LIFT (urgent) | 5 purple segments | long lift: the stint is behind on energy or voltage |
| CRITICAL | 2 red segments, slow 1 Hz breath | pack reserve or voltage floor is close: lift now, finish the stint |
| FAULT | 2 red + 2 amber, **no animation** | a sensor is unusable (`status: "fault"`); cue is not trustworthy |
| BRAKING / CORNER | all off | the strategy is deliberately silent: never a cue under braking or in a tight corner |

Rules that are enforced in the sketch, not just in the host:

* **No strobing.** Nothing blinks faster than 1 Hz, and only the CRITICAL state
  animates at all. LIFT is steady.
* **Brake wins.** `OFF` blanks the bar immediately.
* **Fault is visible, not silent.** A stale link renders the static fault
  pattern; it never looks like "no cue needed".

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
  repeated beep.

## Transport

The sketch is **serial only**. It reads one newline-terminated line per decision
at 115200 baud (`PUSH`, `LIFT:3`, `LIFT:5`, `CRIT`, `FAULT`, `OFF`) and renders
it.

There is no Wi-Fi code in the sketch and no WebSocket endpoint in the backend.
An earlier version of this page described a Wi-Fi `ws://…/api/v1/live` transport
and a `firmware/serial_bridge.py` host script; both were removed with the Live
demo because the product is judged from recorded replays, not a live stream.
Recreating that bridge would be new, unverified work.

## What was and was not verified

* The pin map, state table and protocol were reviewed against the rubric.
* **The sketch itself was not compiled or run on hardware** — no ESP32, bar or
  toolchain was available. Treat it as reviewed source, not a tested build.

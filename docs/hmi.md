# Driver HMI doctrine

## The rule

**The driver should never read the screen. Only notice it.**

A driver at speed has a few hundred milliseconds of spare attention per lap. Any
interface that asks them to parse text, find a value, or react to motion competes
with the corner ahead. The cockpit is therefore not a smaller dashboard; it is a
car, a wheel, one lamp and seven glanceable facts.

## The cockpit

The driver view is a real-time 3D scene (React Three Fiber), not a video or a
chart: a carbon monocoque tub with the team's white and yellow stripe run, wing
mirrors, a switch panel, outboard front suspension and a flat-bottom Formula SAE
steering wheel with suede grips, button clusters, rotary selectors and a screen
in its face plate. There is no chassis-mounted monitor and no halo: both would
sit in a driver's sight line. The eye sits at 0.98 m, matching a seated FSAE
driver.

The world moves, the car does not. Each display frame samples the telemetry
stream at a fractional frame position, resolves the circuit pose at that lap
distance, and translates the circuit under a car fixed at the origin. This keeps
motion continuous at the display rate even though the data arrives at 10 Hz, and
it means the 3D scene never re-renders React to move.

| Cue to the body | Source |
| --- | --- |
| Lean into a corner | lateral acceleration, derived from speed² × curvature |
| Pitch under braking / traction | longitudinal acceleration from the plant step |
| Steering wheel angle | track curvature × wheelbase × ratio |
| Wheel rotation | road speed ÷ tyre radius |
| Vibration | speed-scaled sub-millimetre camera shake |

All of it is damped. Nothing snaps; the driver's head has mass.

## What the driver gets

| Element | Where | Role |
| --- | --- | --- |
| Driver cue | single lamp at the top of the wheel rim | The only changing instruction |
| Speed | wheel screen | Corner context |
| Lap | wheel screen | Where they are in the stint |
| State of charge | wheel screen | Reserve awareness |
| Battery bar | wheel screen | The same number, glanceable |
| Strategy | wheel screen | Push / lift / critical, as a word |
| Planned lift | wheel screen | Metres before the next braking zone |
| Distance to brake | wheel screen | When to get on the pedal |

The display lives on the wheel face, in the plate that used to carry the team
logo. That is where a driver's eyes already return between corners, it rotates
with the wheel, and it removes the floating monitor that used to block the view
of the front wheels.

No projected finish, no budget, no voltage, no margin, no confidence. Those are
engineering facts and they stay on the engineering side of the split.

## The cue

**One** lamp at the top centre of the wheel rim, inside the driver's peripheral
band. It carries two instructions and is otherwise dark.

| State | Meaning | Behaviour | Period |
| --- | --- | --- | --- |
| OFF | no action | dark | — |
| PURPLE | lift now | slow breath | 0.65 s (1.5 Hz) |
| RED | brake now | slow breath | 0.8 s (1.25 Hz) |

Energy-critical situations are an earlier lift, so they stay purple rather than
introducing a third colour that means a third action. The 1-2 Hz band is the one
peripheral vision is most sensitive to. The lamp, the dash's LIFT cell and the
firmware bar use the same purple; the other dashboard amber tones are unrelated
to the cue and were left alone.

Only the lamp pulses. The screen keeps a steady brightness, so the cockpit never
flashes as a whole and the driver's night vision is preserved.

## What is deliberately absent

- No full-screen colour wash and no dashboard repaint on a cue.
- No charts, tables, or engineering metrics in the cockpit.
- No countdown or modal popups. The only transient is a single line after a
  corner ("you saved 0.007 kWh"), shown for 140 m and never during braking.
- No audio in v1 (the cue layer is designed so a buzzer can mirror it later).
- No paragraphs: the planned lift distance is a single number on the wheel
  screen, not an instruction the driver has to parse.

## Accessibility

- The cue state is announced through a polite live region in the cockpit header,
  so an assistive overlay or screen reader receives "LIFT, lift now" without the
  driver needing to look at the wheel.
- Colour is always backed by a word ("PUSH", "LIFT", "ENERGY CRITICAL").
- `prefers-reduced-motion` disables the breathing animation while keeping the
  colour state, which is the actual signal.

## Engineering dashboard is not the HMI

The dashboard is for replay, judging and explaining the algorithm: decision
engine, energy ledger, channels, lift timeline, track map and lap ledger. Keeping
the two surfaces separate is what allows each to be good at its job — the cockpit
stays calm because the analysis lives elsewhere.

## What changed after the first judged pass

The dwell filter used to hold the cue through a brake application, a braking
zone and a sub-40 m corner, because it applied to every off transition. Measured
on the supplied HID laps that was 21-45 cue samples on the brakes and 9-48
inside tight corners, per lap.

Now:

| Condition | Effect on the cue |
| --- | --- |
| `brake_pct > 0.5` | off on the same tick |
| `braking_zone == 1` | off on the same tick |
| `0 < corner_radius_m < 40` | off on the same tick |
| below the 30 km/h floor | off on the same tick |
| within 12 m of the zone (brake handover) | off on the same tick, the red lamp takes over |
| outside the 10-85 m approach window | off (dwell applies) |
| noisy packet (`status: fault`) | off, and the health line names the field |

Every braking approach gets a lift, on a saving stint and on a nominal one. The
lift point is at least 22 m before the zone and is scaled by how hard the stop is
and how much energy is left. It is latched when an approach begins, given once
per approach, and never re-lit within a second of the previous one: that is what
stops the bar reading as a strobe. It opens at the 30 km/h absolute floor, which
is the speed the supplied nominal laps actually drive at in their approaches
(52-88 km/h), so the cue is no longer suppressed on a lap with nothing to save.
At 12 m the purple lamp hands over to the red brake call, so the driver is never
shown both at once.

The sequence reaches the wheel: the engine publishes `drivePhase`
(`PUSH`/`LIFT`/`BRAKE`/`CORNER`), `driverLift`, `liftLeadM` and
`distToLiftPointM` in every replay frame, so the MODE cell reads LIFT before
BRAKE and the TO LIFT cell counts down to the lift point instead of showing `--`.

Measured across all three HID files (`scripts/hid_replay_check.py`):

| file | cue samples | runs | transitions | on brakes | in <40 m corners | <30 km/h |
| --- | --- | --- | --- | --- | --- | --- |
| hid_test_1_nominal_push | 38 | 27 | 54 | 0 | 0 | 0 |
| hid_test_2_low_soc_sag | 52-60 | 26 | 52 | 0 | 0 | 0 |
| hid_test_3_noisy_chatter | 38 | 27 | 54 | 0 | 0 | 0 |

Every cue is two transitions, i.e. one cue per braking approach and no
re-lighting; `hid_test_2` was 74 transitions in 37 blips before the latching
change. The two laps that used to show nothing now cue in every braking approach
with a straight approach (zones flagged inside a <40 m corner stay silent, as
the same rule requires), and the open-loop gate is clean on all three files:
zero samples on the brakes, in a tight corner, or below the absolute floor.

### Replay judging

The cockpit has no live mode. It plays the deterministic `/replay` payload at
10 Hz, and the cockpit and dashboard read the same frames, so the cue a judge
sees is the cue the recorded run produced. The live WebSocket route, the Live
tab and the host streaming scripts were removed. The ESP32 sketch is source-only,
serial-only and has never been compiled or flashed, so it is not part of the
demo.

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
| AMBER | lift now | slow breath | 0.65 s (1.5 Hz) |
| RED | brake now | slow breath | 0.8 s (1.25 Hz) |

Energy-critical situations are an earlier lift, so they stay amber rather than
introducing a third colour that means a third action. The 1-2 Hz band is the one
peripheral vision is most sensitive to.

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

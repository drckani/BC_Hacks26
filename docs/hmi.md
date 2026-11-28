# Driver HMI doctrine

## The rule

**The driver should never read the screen. Only notice it.**

A driver at speed has a few hundred milliseconds of spare attention per lap. Any
interface that asks them to parse text, find a value, or react to motion competes
with the corner ahead. The cockpit is therefore not a smaller dashboard; it is a
car, a wheel, a cue and four small facts.

## The cockpit

The driver view is a real-time 3D scene (React Three Fiber), not a video or a
chart: a carbon monocoque tub with the team's white and yellow stripe run, a
stalk-mounted digital dash, a switch panel, outboard front suspension and a
branded Formula SAE steering wheel with suede grips, button clusters and rotary
selectors. The eye sits at 0.98 m, matching a seated FSAE driver.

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
| Driver cue | LED bar on the wheel rim | The only changing instruction |
| Speed | dash | Corner context |
| Strategy | dash | Push / lift / critical, as a word |
| Distance to braking | dash | When the window is about to open |
| Pack level | dash | A short bar, no engineering detail |
| Lap | dash footer | Where they are in the stint |

The dash is chassis-mounted on a stalk above the wheel, as on the reference car,
so it does not rotate with the steering. The cue lives on the rim where the
driver's hands already are.

No projected finish, no budget, no voltage, no margin, no confidence. Those are
engineering facts and they stay on the engineering side of the split.

## The cue

Seven LEDs at the **top centre of the steering wheel rim**, inside the driver's
peripheral band but outside the road view.

| State | Behaviour | Period | Why |
| --- | --- | --- | --- |
| GREEN | steady glow | — | "On strategy" is a state, not an event |
| YELLOW | slow breath | 2.4 s | The lift instruction, calm enough to ignore between corners |
| RED | stronger breath | 1.6 s | Urgent, still below the ~1 Hz band that starts to distract |

Colour and intensity are damped with a 0.4 s time constant, so a state change
fades rather than flips. Nothing on the screen flashes, strobes, changes colour
globally or reflows. The LEDs never blink faster than 0.63 Hz.

## What is deliberately absent

- No full-screen colour wash and no dashboard repaint on a cue.
- No charts, tables, or engineering metrics in the cockpit.
- No countdown, popups or toasts.
- No audio in v1 (the cue layer is designed so a buzzer can mirror it later).
- No numeric lift target; the cue is the target.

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

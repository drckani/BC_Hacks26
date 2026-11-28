# Driver HMI doctrine

## The rule

**The driver should never read the screen. Only notice it.**

A driver at speed has a few hundred milliseconds of spare attention per lap. Any
interface that asks them to parse text, find a value, or react to motion competes
with the corner ahead. The cockpit is therefore not a smaller dashboard; it is a
single instruction with supporting context.

## What the driver gets

| Element | Role |
| --- | --- |
| Driver cue | The only changing instruction: push / lift / save |
| Speed | Context for the current corner |
| Lap | Where they are in the stint |
| SoC | How much energy is left |
| Predicted finish SoC | Whether the plan is holding |
| Distance to braking | When the cue window is about to open |
| Strategy mode | Why the cue is what it is |

Everything except the cue is deliberately low-contrast and fixed-position.
Nothing reflows, nothing pops in, nothing demands a tap.

## Cue design rules

1. **Fixed position.** The cue panel never moves or resizes. Peripheral
   recognition depends on spatial memory.
2. **Never strobe.** Yellow and red breathe at 0.42 Hz and 0.63 Hz respectively.
   Nothing on screen exceeds 1 Hz. Brightness amplitude carries urgency, not
   blink rate.
3. **Solid green.** "Everything is on strategy" is a state, not an event. A
   solid colour is the calmest possible signal.
4. **Amber is the primary instruction.** Lift-and-coast is the action the driver
   has to take, so it gets the most recognisable colour in motorsport.
5. **Red is stronger, not violent.** Higher amplitude and border contrast, a
   slightly faster breath, still far below a flash. It must never become a
   distraction during a safety-critical moment.
6. **Telemetry never hides.** The whole cockpit stays visible through every
   state. The cue attracts attention; it does not replace information.
7. **Reduced motion is respected.** `prefers-reduced-motion` disables the pulse
   and keeps the colour state, which is the actual signal.

## What is deliberately absent

- No countdown, no popups, no toasts.
- No charts. The driver cannot use a graph in a corner.
- No numeric target for the lift window; the cue is the target.
- No audio in v1 (the cue layer is designed so a buzzer can mirror it later).
- No full-screen colour flash, ever.

## Accessibility

- The cue has `role="status"` and `aria-live="polite"`, with an explicit
  `aria-label` naming the state, so a screen reader or an assistive overlay can
  announce it.
- Colour is backed by text ("PUSH", "LIFT", "SAVE") for colour-vision
  deficiency; the cue never relies on hue alone.
- Contrast ratios target WCAG AA against the panel background.

## Engineering dashboard is not the HMI

The dashboard is for replay, debugging, judging and explaining the algorithm. It
is intentionally dense. Keeping the two surfaces separate is what allows each to
be good at its job: the cockpit stays calm because the analysis lives elsewhere.

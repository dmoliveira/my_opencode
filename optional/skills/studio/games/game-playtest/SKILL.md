---
name: Game Playtest
description: Implement or tune game controls, combat, movement, animation, sound or performance using a replayable player action.
---

## Play the first minute

Start a fresh profile, take the first meaningful action, deliberately fail,
recover and get a reward. Use real inputs. Record the most disruptive moment
and the route to reach it. Address confusion, lost control and missing
feedback before adding content.

For a reported problem reproduce the input first. Choose the relevant checks:

- **Driving:** accelerate into a tight turn, hold steering, release and recover.
  Record heading, exit speed, ground contact and roll. A vehicle that never
  tips because it can no longer turn is still broken.
- **Combat:** try a hit, a miss and a blocked shot. Trace input → collision →
  state change → reaction. Tie sparks, sound, camera response and damage to
  the same event. Test different surfaces and an indestructible object.
- **Traversal:** compare takeoff, apex and landing with the simulated position.
  Check slopes, obstruction, animation transitions, focus loss and restart.
- **Audio:** listen to quiet play, a busy event and a loop boundary. Check
  first-input unlock, repeated cues, overlap, ducking and mute. Use FFmpeg
  to inspect clipping or silence. A waveform cannot establish musical quality.

## Change one thing and replay

1. Fix the seed, start state and input sequence. Use simulation fixtures for
   physics and the project's browser harness (e.g. Playwright) for real
   controls and rendering. Distinguish debug shortcuts from player routes.
2. Compare the same route before and after, including the failure case.
   Test touch if offered. For performance claims record device, viewport,
   graphics settings, median and p95 frame time and missed simulation steps.
3. Keep a short clip or frame strip and a regression case for consequential
   failures. Separate measurements from subjective impressions. Say which
   parts you could not play or hear.

Return a working URL or launch command, controls and one action demonstrating
the change. For a requested deployment, try that action on the live build.

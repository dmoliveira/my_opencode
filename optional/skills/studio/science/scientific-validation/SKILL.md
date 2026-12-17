---
name: Scientific Validation
description: Check a simulator, numerical algorithm, physical model or teaching instrument against an independent reference and its user-visible result.
---

## State a falsifiable claim

Start with one experiment: **input and units → expected observable → tolerance
and reason → invalidating case**. State the model assumptions, precision,
clock or sampling boundary and limits. Set thresholds before tuning. Reuse
the project's reference harness.

## Check three layers

1. **Independent answer.** Start with an analytic solution or invariant for a
   small fixture. Use an independent implementation for a realistic one.
   Compare coherent and off-bin tones against NumPy/SciPy with explicit
   rate, window and normalization. For an RC step compare the analytic
   curve and ngspice with matched initial conditions. For firmware, align
   observation boundaries against an independent emulator or hardware trace.
   Distinguish simulated and physical measurements.
2. **Implementation.** Exercise the production solver on those inputs. Report
   the worst error, where it occurs and its limit, including behaviour near
   zero. Vary step size when convergence matters. Verify a negative control
   fails, such as scaled units or a shifted clock. Keep expected values
   independent of the code under test.
3. **User observation.** Drive one experiment through the actual interface.
   Compare the displayed value, exported samples and solver result at the same
   instant, allowing for rounding. Exercise a state change: pause/resume,
   power off/on, reconnect, change mode or save/reload. A solver can pass
   while a scheduler samples it at the wrong instant.

Use property tests for input families. Reserve Lean for a named invariant
with stated assumptions and a specific connection to the implementation.
Check floating-point behaviour and integration separately.

## Leave a repeatable result

Record fixture and revision, reference version, command, expected and observed
values with units, tolerance rationale, pass/fail/blocked and limitations.
For teaching tools give a one-minute **predict → operate → measure → explain**
exercise. Make plots from the measurements and label illustrative renders.

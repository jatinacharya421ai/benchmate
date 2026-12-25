## Health score
Keywords: confidence weights formula calculated computed worked out trust rating
Health is a weighted score from 0 to 100: 0.40 × throttle confidence + 0.35 × IMU confidence + 0.25 × CAN heartbeat confidence. The scores are engineering rules, not probabilities that a part is healthy.
## NORMAL
Keywords: healthy fine okay
All readings are trusted and the requested command passes through. An armed motor is still required.
## WARNING
Keywords: warn caution flagged
Entered when health drops below 90. Full authority is kept. It returns to NORMAL after health stays at 93 or more for 1.5 seconds.
## DEGRADED
Keywords: cap capped limit ceiling reduced restricted power 30%
Entered when health drops below 70, or when the IMU has been silent for more than 400 ms. The command is capped at 30%. It returns to WARNING after the timeout clears and health stays at 75 or more for 5 seconds.
## FAIL-SAFE
Keywords: shutdown shut down stopped latched critical trip
Entered when health drops below 40 or on a critical fault: emergency stop, ADC failure, or three failed current-sensor reads. Output is zero, the relay is commanded off and the state is latched until a deliberate reset.
## Reset and re-arming
Keywords: reset clear leave exit out of restart unlock rearm arm arming buttons start again
Resetting FAIL-SAFE needs both reset buttons held for 1.5 seconds with throttle under 5%, no active faults and health of at least 93. Arming is separate: it needs about two healthy seconds near zero throttle.
## Smoothing
Keywords: filter average moving ema alpha noise spikes
Throttle and IMU confidence are smoothed: new = 0.15 × target + 0.85 × previous. This ignores brief noise but delays the reaction to a real fault.
## Slew limit
Keywords: rise ramp acceleration quickly fast jump speed up
Command rises are limited to 250 percentage points per second, so 0 to 100% takes 0.4 seconds. Reductions apply at once.

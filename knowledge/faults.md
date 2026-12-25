## 0x11 IMU noise
The motion sensor's readings vary by more than 600 raw counts over ten samples. IMU confidence falls. Check mounting, wiring and vibration.
## 0x12 IMU timeout
No fresh IMU reading for more than 400 ms. Forces at least DEGRADED, and drive is held at zero until fresh data returns. Check the I²C wiring and sensor power.
## 0x21 Throttle implausible
The throttle reading jumped by more than 50 percentage points in one 50 ms pass. Throttle confidence falls towards 20. Check the potentiometer and its wiring.
## 0x31 Reverse heartbeat lost
No heartbeat from the ESP32 for more than 500 ms. CAN confidence becomes zero. Alone this leaves health at 75, which is a WARNING with full authority. Check the ESP32, the Arduino bridges and the CAN wiring.
## 0x41 Emergency stop
The actuator rail fell below 9 V after the stop contact. FAIL-SAFE latches. The rail must return to at least 10 V before a reset is possible.
## 0x42 ADC failure
The throttle and emergency-stop voltages could not be read. Drive is inhibited and FAIL-SAFE latches, because the controller can no longer see the operator's request.
## 0x43 Current sensor lost
Three INA219 reads in a row failed even after recovery. FAIL-SAFE latches. A usual suspect is the shared I²C bus.

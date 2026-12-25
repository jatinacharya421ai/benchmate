## I2C bus recovery
Keywords: nine clock pulses sda scl stuck unstick free
When a sensor read on the shared I²C bus fails, drive is removed first. Up to nine clock pulses free a stuck data line, then a STOP is sent and the bus restarts. Both sensors must give fresh readings before drive resumes. Attempts are at least 100 ms apart.
## Controllers
Keywords: chip board microcontroller processor stm32 arduino esp32 hardware boards mqtt can bus
An STM32F411 makes every motor decision. An Arduino Uno and an Arduino Nano bridge data onto a 250 kbps CAN bus. An ESP32 publishes telemetry over Wi-Fi and MQTT and sends the heartbeat back.
## UART frame
Keywords: bytes packet message format checksum baud serial wrapper
The wrapper is 17 bytes: start 0xAA, type, two-byte CAN identifier, length, eight data bytes, two error counters, XOR checksum and end 0x55. The link runs at 38,400 baud.
## Encoder
Keywords: rpm speed measured counts calibrated accuracy
Speed assumes 1,200 encoder counts per output-shaft turn. That scale was not independently calibrated, so speeds are reported values.
## Diagnostics
Keywords: machine learning ml ai model models anomaly detection python forest svm cusum
A Python workstation compares the motor with a measured reference using Isolation Forest, One-Class SVM, Mahalanobis distance and CUSUM. It is advisory and cannot command the motor.
## Limits
Keywords: safe safety real car vehicle certified iso road production proven limitations
SENTINEL is one low-power motor on a bench. It is not a certified safety system, and the paper claims no diagnostic accuracy because no fault trials were independently labelled.

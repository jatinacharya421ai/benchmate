/* SENTINEL supervisor: sensor confidence, four-state policy, arming, reset and I2C recovery.
 * Portable C11 with no libc or hardware calls. Section and equation numbers refer to the paper. */
#ifndef SENTINEL_H
#define SENTINEL_H
#include <stdbool.h>
#include <stdint.h>

typedef enum { SNT_NORMAL = 0, SNT_WARNING, SNT_DEGRADED, SNT_FAILSAFE } snt_state;

enum { /* Table 3 */
  DTC_NONE = 0x00, DTC_IMU_NOISE = 0x11, DTC_IMU_TIMEOUT = 0x12, DTC_THROTTLE = 0x21,
  DTC_HEARTBEAT = 0x31, DTC_ESTOP = 0x41, DTC_ADC = 0x42, DTC_INA = 0x43
};

typedef struct {
  float throttle;             /* operator request, % */
  bool adc_ok, ina_ok, imu_ok;/* did this pass get a fresh, valid reading? */
  int16_t imu_z;              /* raw counts */
  float estop_mv;             /* actuator rail after the E-stop */
  uint32_t heartbeat_ms;      /* time the last reverse heartbeat arrived */
  bool btn_noise, btn_disconnect, btn_spoof;
} snt_inputs;

/* Clears the shared bus, then re-reads BOTH sensors into *in (3.6). */
typedef void (*snt_recover_fn)(snt_inputs *in, void *ctx);

typedef struct {
  /* outputs */
  snt_state state;
  float act;                  /* effective command, % */
  bool armed, relay, inhibited;
  uint8_t dtc;
  float health, c_throttle, c_imu, c_can, imu_sigma;
  uint32_t recoveries;
  /* internals */
  uint32_t last_ms, imu_fresh_ms, dwell_ms, arm_ms, reset_ms, relay_ms, recover_ms;
  float prev_throttle, window[10];
  uint8_t win_n, win_i, ina_streak;
  bool started, dwelling, arming, resetting, suppress, estop_lost, recovered_once;
  uint32_t rng;
} snt_supervisor;

void snt_init(snt_supervisor *s);
void snt_step(snt_supervisor *s, uint32_t now_ms, snt_inputs in, snt_recover_fn recover, void *ctx);

/* 17-byte UART wrapper (3.7): AA type id_hi id_lo dlc data[8] tec rec xor(1..14) 55 */
#define SNT_FRAME_LEN 17
typedef struct { uint8_t type; uint16_t id; uint8_t dlc, data[8], tec, rec; } snt_frame;
void snt_encode(const snt_frame *f, uint8_t out[SNT_FRAME_LEN]);
bool snt_decode(const uint8_t in[SNT_FRAME_LEN], snt_frame *f);
#endif

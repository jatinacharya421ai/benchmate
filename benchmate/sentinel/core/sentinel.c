#include "sentinel.h"

#define IMU_TIMEOUT_MS 400u
#define HEARTBEAT_TIMEOUT_MS 500u
#define RESET_HOLD_MS 1500u
#define ARM_DWELL_MS 2000u
#define RELAY_SETTLE_MS 100u
#define RECOVERY_COOLDOWN_MS 100u
#define NEAR_ZERO 5.0f
#define DEGRADED_CAP 30.0f
#define RISE_PER_S 250.0f
#define ALPHA 0.15f

static float clampf(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }
static float smooth(float target, float prev) { return ALPHA * target + (1.0f - ALPHA) * prev; } /* eq. 3 */

/* Has `on` stayed true for `need` ms? */
static bool held(bool on, bool *running, uint32_t *since, uint32_t now, uint32_t need) {
  if (!on) { *running = false; return false; }
  if (!*running) { *running = true; *since = now; }
  return now - *since >= need;
}

void snt_init(snt_supervisor *s) {
  *s = (snt_supervisor){0};
  s->state = SNT_NORMAL;
  s->c_throttle = s->c_imu = s->c_can = s->health = 100.0f;
  s->rng = 0x2545F491u;
}

static float noise(snt_supervisor *s) { /* xorshift32, about +/-4000 counts */
  s->rng ^= s->rng << 13; s->rng ^= s->rng >> 17; s->rng ^= s->rng << 5;
  return (float)(s->rng % 8001u) - 4000.0f;
}

static void confidence(snt_supervisor *s, uint32_t now, const snt_inputs *in, bool inj_noise, bool inj_spoof) {
  /* IMU: rolling population standard deviation of up to ten samples, eq. 2 */
  if (in->imu_ok) {
    s->imu_fresh_ms = now;
    s->window[s->win_i] = (float)in->imu_z + (inj_noise ? noise(s) : 0.0f);
    s->win_i = (uint8_t)((s->win_i + 1) % 10);
    if (s->win_n < 10) s->win_n++;
    float mean = 0, var = 0;
    for (int i = 0; i < s->win_n; i++) mean += s->window[i] / s->win_n;
    for (int i = 0; i < s->win_n; i++) var += (s->window[i] - mean) * (s->window[i] - mean) / s->win_n;
    s->imu_sigma = __builtin_sqrtf(var);
  }
  if (now - s->imu_fresh_ms > IMU_TIMEOUT_MS) s->c_imu = 0;
  else s->c_imu = smooth(100.0f - clampf(0.045f * (s->imu_sigma - 600.0f), 0, 90), s->c_imu);

  /* Throttle: a jump above 50 points in one pass is implausible */
  float jump = in->throttle - s->prev_throttle;
  if (inj_spoof) jump = 250.0f;
  if (in->adc_ok) {
    s->c_throttle = smooth(jump > 50.0f || jump < -50.0f ? 20.0f : 100.0f, s->c_throttle);
    s->prev_throttle = in->throttle;
  }
  s->c_can = now - in->heartbeat_ms > HEARTBEAT_TIMEOUT_MS ? 0.0f : 100.0f;
  s->health = 0.40f * s->c_throttle + 0.35f * s->c_imu + 0.25f * s->c_can; /* eq. 4 */
}

void snt_step(snt_supervisor *s, uint32_t now, snt_inputs in, snt_recover_fn recover, void *ctx) {
  if (!s->started) {
    s->started = true;
    s->last_ms = s->imu_fresh_ms = now;
    s->prev_throttle = in.throttle;
  }
  uint32_t dt = now - s->last_ms;
  s->last_ms = now;

  /* Shared-bus recovery: remove drive first, then clear the bus and re-read both sensors (3.6) */
  bool bus_failed = !in.ina_ok || !in.imu_ok;
  if (bus_failed) {
    s->act = 0;
    if (recover && (!s->recovered_once || now - s->recover_ms >= RECOVERY_COOLDOWN_MS)) {
      s->recovered_once = true;
      s->recover_ms = now;
      recover(&in, ctx);
      if (in.ina_ok && in.imu_ok) s->recoveries++;
    }
  }
  s->ina_streak = in.ina_ok ? 0 : (uint8_t)(s->ina_streak < 255 ? s->ina_streak + 1 : 255);

  /* The two-button reset must not inject faults, during the hold or until release (3.5) */
  bool combo = in.btn_noise && in.btn_spoof && !in.btn_disconnect;
  if (combo) s->suppress = true;
  else if (!in.btn_noise && !in.btn_spoof) s->suppress = false;
  if (in.btn_disconnect) in.imu_ok = false; /* simulated: does not trigger bus recovery */

  confidence(s, now, &in, in.btn_noise && !s->suppress, in.btn_spoof && !s->suppress);

  if (in.adc_ok) s->estop_lost = s->estop_lost ? in.estop_mv < 10000.0f : in.estop_mv < 9000.0f;
  bool imu_timeout = now - s->imu_fresh_ms > IMU_TIMEOUT_MS;
  bool can_timeout = s->c_can == 0.0f;
  bool critical = s->estop_lost || !in.adc_ok || s->ina_streak >= 3;

  /* State policy (Figure 2). The most severe entry condition wins; recovery needs dwell. */
  snt_state want = critical || s->health < 40 ? SNT_FAILSAFE
                 : imu_timeout || s->health < 70 ? SNT_DEGRADED
                 : s->health < 90 ? SNT_WARNING : SNT_NORMAL;
  if (want > s->state) {
    s->state = want;
    s->dwelling = s->resetting = false;
  } else if (s->state == SNT_FAILSAFE) {
    bool ok = combo && in.throttle < NEAR_ZERO && !critical && in.ina_ok && in.imu_ok && !can_timeout && s->health >= 93;
    if (held(ok, &s->resetting, &s->reset_ms, now, RESET_HOLD_MS)) { s->state = SNT_WARNING; s->resetting = false; }
  } else if (s->state == SNT_DEGRADED) {
    if (held(!imu_timeout && s->health >= 75, &s->dwelling, &s->dwell_ms, now, 5000)) { s->state = SNT_WARNING; s->dwelling = false; }
  } else if (s->state == SNT_WARNING) {
    if (held(s->health >= 93, &s->dwelling, &s->dwell_ms, now, 1500)) { s->state = SNT_NORMAL; s->dwelling = false; }
  }

  /* One selected code, most serious first */
  s->dtc = s->estop_lost ? DTC_ESTOP : !in.adc_ok ? DTC_ADC : s->ina_streak >= 3 ? DTC_INA
         : imu_timeout ? DTC_IMU_TIMEOUT : can_timeout ? DTC_HEARTBEAT
         : s->c_throttle < 90 ? DTC_THROTTLE : s->imu_sigma > 600 ? DTC_IMU_NOISE : DTC_NONE;

  /* Arming is separate from state: a healthy, near-zero throttle dwell */
  if (s->state == SNT_FAILSAFE) s->armed = s->arming = false;
  else if (!s->armed) {
    bool ok = s->health >= 90 && in.throttle < NEAR_ZERO && in.ina_ok && in.imu_ok && !combo;
    if (held(ok, &s->arming, &s->arm_ms, now, ARM_DWELL_MS)) { s->armed = true; s->relay_ms = now; }
  }
  s->relay = s->armed;

  /* Actuator permission: cuts apply at once, rises are slew-limited */
  s->inhibited = !s->armed || bus_failed || !in.ina_ok || !in.imu_ok || !in.adc_ok || now - s->relay_ms < RELAY_SETTLE_MS;
  float target = s->inhibited ? 0 : clampf(in.throttle, 0, s->state == SNT_DEGRADED ? DEGRADED_CAP : 100.0f);
  float rise = RISE_PER_S * (float)(dt > 150 ? 150 : dt) / 1000.0f;
  s->act = target > s->act + rise ? s->act + rise : target;
}

static uint8_t checksum(const uint8_t *b) { uint8_t x = 0; for (int i = 1; i <= 14; i++) x ^= b[i]; return x; }

void snt_encode(const snt_frame *f, uint8_t o[SNT_FRAME_LEN]) {
  o[0] = 0xAA; o[1] = f->type; o[2] = (uint8_t)(f->id >> 8); o[3] = (uint8_t)f->id; o[4] = f->dlc;
  for (int i = 0; i < 8; i++) o[5 + i] = f->data[i];
  o[13] = f->tec; o[14] = f->rec; o[15] = checksum(o); o[16] = 0x55;
}

bool snt_decode(const uint8_t b[SNT_FRAME_LEN], snt_frame *f) {
  if (b[0] != 0xAA || b[16] != 0x55 || b[4] > 8 || b[15] != checksum(b)) return false;
  f->type = b[1]; f->id = (uint16_t)(b[2] << 8 | b[3]); f->dlc = b[4];
  for (int i = 0; i < 8; i++) f->data[i] = b[5 + i];
  f->tec = b[13]; f->rec = b[14];
  return true;
}

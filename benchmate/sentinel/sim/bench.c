/* A simulated testbench around the real supervisor code. Used by Python (shared library) and the web demo (WebAssembly).
 * Steady-state speed, current and voltage follow the band medians in Table 4; the dynamics and noise are assumptions. */
#include "../core/sentinel.h"

enum { IN_THROTTLE, IN_NOISE, IN_DISCONNECT, IN_SPOOF, IN_ESTOP, IN_HEARTBEAT_LOST, IN_BUS_GLITCH_MS, IN_BUS_STUCK,
       IN_ADC_FAIL, IN_ENCODER_LOSS, IN_LOAD, IN_COUNT };
enum { OUT_TIME, OUT_STATE, OUT_REQ, OUT_ACT, OUT_RPM, OUT_CURRENT, OUT_BUS_MV, OUT_HEALTH, OUT_C_THR, OUT_C_IMU, OUT_C_CAN,
       OUT_SIGMA, OUT_ARMED, OUT_RELAY, OUT_DTC, OUT_RECOVERIES, OUT_INHIBITED, OUT_COUNT };

static snt_supervisor sup;
static float in[IN_COUNT], out[OUT_COUNT], rpm;
static uint32_t now, beat, rng, glitch_until;
static bool wedged; /* SDA held low until the bus is clocked free */

static float uni(void) { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return (float)(rng % 20001u) / 10000.0f - 1.0f; }
static float gauss(void) { return (uni() + uni() + uni() + uni()) * 0.866f; } /* unit variance, near normal */

static float table(const float y[6], float x) {
  static const float at[6] = {0, 20, 40, 60, 80, 100};
  for (int i = 1; i < 6; i++) if (x <= at[i]) return y[i-1] + (y[i] - y[i-1]) * (x - at[i-1]) / 20.0f;
  return y[5];
}

/* A disturbance wedges the bus. Recovery only works once the disturbance itself has gone. */
static bool disturbed(void) { return in[IN_BUS_STUCK] > 0 || now < glitch_until; }

static void recover(snt_inputs *i, void *ctx) { (void)ctx; wedged = disturbed(); i->ina_ok = i->imu_ok = !wedged; }

void sim_reset(uint32_t seed) {
  snt_init(&sup);
  for (int i = 0; i < IN_COUNT; i++) in[i] = 0;
  for (int i = 0; i < OUT_COUNT; i++) out[i] = 0;
  rpm = 0; wedged = false; now = beat = glitch_until = 0; rng = seed * 2654435761u + 1u;
}

void sim_set(int which, float v) {
  if (which < 0 || which >= IN_COUNT) return;
  if (which == IN_BUS_GLITCH_MS) glitch_until = now + (uint32_t)v;
  in[which] = v;
}

/* One 50 ms pass */
void sim_step(void) {
  now += 50;
  if (in[IN_HEARTBEAT_LOST] == 0) beat = now;
  bool powered = in[IN_ESTOP] == 0;
  if (disturbed()) wedged = true;
  bool bus_ok = !wedged;
  snt_inputs i = {
    .throttle = in[IN_THROTTLE], .adc_ok = in[IN_ADC_FAIL] == 0, .ina_ok = bus_ok, .imu_ok = bus_ok,
    .imu_z = (int16_t)(16384.0f + 90.0f * gauss() + rpm * 0.25f * uni()),
    .estop_mv = powered ? 11700.0f + 30.0f * gauss() : 4200.0f, .heartbeat_ms = beat,
    .btn_noise = in[IN_NOISE] > 0, .btn_disconnect = in[IN_DISCONNECT] > 0, .btn_spoof = in[IN_SPOOF] > 0,
  };
  snt_step(&sup, now, i, recover, 0);

  static const float speed[6] = {0, 135, 274, 411, 577, 685}, amps[6] = {0, 9.5f, 120, 77, 71, 45}, volts[6] = {11800, 11782, 11552, 11652, 11704, 11720};
  float load = in[IN_LOAD], drive = powered && sup.relay ? sup.act : 0;
  float goal = table(speed, drive) * (1.0f - load);
  rpm += (goal - rpm) * 0.28f; /* about 150 ms time constant */
  float ma = table(amps, drive) + (drive > 1 ? 900.0f * load : 0) + 14.0f * gauss();

  out[OUT_TIME] = now / 1000.0f; out[OUT_STATE] = sup.state; out[OUT_REQ] = in[IN_THROTTLE]; out[OUT_ACT] = sup.act;
  out[OUT_RPM] = in[IN_ENCODER_LOSS] > 0 ? 0 : rpm + (rpm > 5 ? 2.0f * gauss() : 0);
  out[OUT_CURRENT] = ma; out[OUT_BUS_MV] = powered ? table(volts, drive) - 400.0f * load + 25.0f * gauss() : 4200.0f;
  out[OUT_HEALTH] = sup.health; out[OUT_C_THR] = sup.c_throttle; out[OUT_C_IMU] = sup.c_imu; out[OUT_C_CAN] = sup.c_can;
  out[OUT_SIGMA] = sup.imu_sigma; out[OUT_ARMED] = sup.armed; out[OUT_RELAY] = sup.relay; out[OUT_DTC] = sup.dtc;
  out[OUT_RECOVERIES] = (float)sup.recoveries; out[OUT_INHIBITED] = sup.inhibited;
}

float sim_get(int which) { return which >= 0 && which < OUT_COUNT ? out[which] : 0; }

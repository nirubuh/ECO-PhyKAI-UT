/*
 * ECO-PhyKAI Thingy:53 Climate Sensor Node (Use Case 1: Smart Building Climate)
 *
 * Implements real-hardware comparison of sensing & communication policies on nRF5340:
 *   - B0    : Always-on baseline (reads active sensors and transmits every tick)
 *   - B4    : Physics-grounded reactive quiet mode (ECO-PhyKAI v4):
 *               * Occupied: read every 1 tick (5 min real-time), send only if
 *                 |dT| >= 0.25 C, |dRH| >= 2.5%, occ changed, or 1 h heartbeat (12 ticks)
 *               * Quiet (after 6 empty ticks = 30 min): read every 6 ticks (30 min),
 *                 wake immediately on motion onset, 1 h heartbeat (12 ticks)
 *   - LOW   : T3 fidelity-reduction mode (read every 12 ticks, |dT| >= 0.50 C, 2 h HB)
 *   - DEFER : T3 deferred-batching mode (reads per B4, buffers readings in RAM,
 *             flushes compact summary on FLUSH or mode exit)
 *
 * Modular Per-Sensor Control (for future adaptive-modality expansion):
 *   - Default active testing sensors (2): BME688 (T/RH) and ADXL362 (motion).
 *   - All other on-board Thingy:53 sensors (GAS, LIGHT, IMU, MAG, MIC, BATT) are
 *     registered in the `g_sensors[]` table and OFF by default. Enabling a new
 *     sensor in future work only requires:
 *       1) Enable its Kconfig/devicetree symbol in prj.conf / app.overlay,
 *       2) Fill in its `read_<name>()` hook below, and
 *       3) Set `.implemented = true` in `g_sensors[]`.
 *     The BLE command parser, mask telemetry, and scheduler require NO changes.
 *
 * Live BLE NUS RX commands (from Pi 5 gateway / T1 benchmark / T3 orchestrator):
 *   MODE B0 | MODE B4 | MODE LOW | MODE DEFER
 *   TICK <ms>                       (tick interval: 300000 real 5-min, 300 bench)
 *   OCC AUTO | OCC 1 | OCC 0        (real ADXL362 motion or trace-replayed occupancy)
 *   SENSOR LIST                     (list all sensors, state, and read counts)
 *   SENSOR <NAME> ON | OFF          (e.g. SENSOR BME688 OFF, SENSOR GAS ON)
 *   SENSOR ALL DEFAULT              (restore 2-sensor baseline: BME688+ADXL362 ON)
 *   STATS                           (immediately send hardware counter telemetry)
 *   FLUSH                           (flush deferred buffer summary immediately)
 *   RESET                           (zero all energy-observability counters)
 */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <zephyr/device.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/sensor.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/conn.h>
#include <bluetooth/services/nus.h>

LOG_MODULE_REGISTER(ecophykai, LOG_LEVEL_INF);

/* Default tick = 5000 ms for easy desk observation; Pi sets 300000 (real) or 300 (bench) */
#define DEFAULT_TICK_MS          5000
#define MIN_TICK_MS              200
#define MAX_TICK_MS              600000

/* ECO-PhyKAI v4 B4 reactive quiet parameters (in 5-min ticks) */
#define QUIET_AFTER_EMPTY_TICKS  6    /* 30 min empty -> quiet */
#define QUIET_READ_EVERY_TICKS   6    /* 30 min climate reads in quiet */
#define B4_HEARTBEAT_TICKS       12   /* 1 h liveness heartbeat */
#define B4_DT_THRESH_C           0.25f
#define B4_DRH_THRESH_PCT        2.5f

/* T3 fidelity-reduction parameters */
#define LOW_READ_EVERY_TICKS     12   /* 60 min reads */
#define LOW_HEARTBEAT_TICKS      24   /* 2 h heartbeat */
#define LOW_DT_THRESH_C          0.50f
#define LOW_DRH_THRESH_PCT       5.0f

#define GRAVITY_MS2              9.81f
#define MOTION_DEV_THRESH        0.8f

enum node_mode {
	MODE_B0 = 0,
	MODE_B4 = 1,
	MODE_LOW = 2,
	MODE_DEFER = 3,
};

enum occ_source {
	OCC_AUTO = 0,
	OCC_FORCE_0 = 1,
	OCC_FORCE_1 = 2,
};

/* ============================================================================
 * Modular Sensor Registry (extend here to control any Thingy:53 sensor)
 * ============================================================================ */
enum sensor_id {
	SENS_BME688 = 0,   /* Active default: BME688 Temp + RH */
	SENS_ADXL362,      /* Active default: ADXL362 ultra-low-power motion */
	SENS_GAS,          /* Optional (wired via BME688): gas resistance / eCO2 proxy */
	SENS_LIGHT,        /* Future hook: BH1749 ambient light (enable CONFIG_BH1749=y) */
	SENS_IMU,          /* Future hook: BMI270 6-axis IMU (enable in overlay + prj.conf) */
	SENS_MAG,          /* Future hook: BMM150 magnetometer (enable CONFIG_BMM150=y) */
	SENS_MIC,          /* Future hook: VM3011 PDM microphone (enable CONFIG_AUDIO_DMIC=y) */
	SENS_BATT,         /* Future hook: vbatt / fuel_gauge (enable CONFIG_ADC=y) */
	SENS_COUNT,
};

struct sensor_slot {
	const char *name;
	bool implemented;      /* true when driver + read_fn are compiled in */
	bool default_enabled;  /* true ONLY for our 2 active test sensors */
	bool enabled;          /* live runtime toggle controlled by Pi over BLE */
	uint32_t reads;        /* per-sensor T1 observability counter */
	int (*read_fn)(void);  /* returns 0 on success */
};

static const struct device *const bme = DEVICE_DT_GET_ONE(bosch_bme680);
static const struct device *const accel = DEVICE_DT_GET_ONE(adi_adxl362);

static struct bt_conn *current_conn;
static struct k_mutex state_lock;
static K_SEM_DEFINE(wake_sem, 0, 1);

/* Runtime policy configuration */
static enum node_mode g_mode = MODE_B4;
static enum occ_source g_occ_src = OCC_AUTO;
static int32_t g_tick_ms = DEFAULT_TICK_MS;
static bool g_flush_requested;

/* Algorithm state */
static bool g_has_last_tx;
static float g_last_tx_t;
static float g_last_tx_rh;
static bool g_last_tx_occ;
static uint32_t g_empty_streak;
static uint32_t g_ticks_since_tx;

/* Deferred batching accumulator (T3_DEFER, integer scaled to avoid FPU in BLE callbacks) */
static uint32_t g_defer_count;
static int64_t g_defer_t_c100_sum;
static int64_t g_defer_rh_10_sum;
static uint32_t g_defer_occ_ticks;

/* T1 hardware observability counters */
static uint32_t g_ticks;
static uint32_t g_ble_tx;
static uint32_t g_tx_bytes;
static uint32_t g_quiet_ticks;
static uint64_t g_active_us;
static int64_t g_reset_ms;

/* Latest valid sensor values */
static float g_cur_t = 21.0f;
static float g_cur_rh = 45.0f;
static bool g_cur_occ;
static bool g_in_quiet;
static int32_t g_cur_gas_ohm;   /* populated when SENSOR GAS ON */
static int32_t g_cur_lux;       /* populated when LIGHT hook enabled */
static int32_t g_cur_batt_mv;   /* populated when BATT hook enabled */

/* --- Per-sensor read hooks ------------------------------------------------ */
static int read_bme688_trh(void)
{
	if (!device_is_ready(bme)) {
		return -ENODEV;
	}
	struct sensor_value tv, rhv;
	int err = sensor_sample_fetch(bme);

	if (err) {
		return err;
	}
	sensor_channel_get(bme, SENSOR_CHAN_AMBIENT_TEMP, &tv);
	sensor_channel_get(bme, SENSOR_CHAN_HUMIDITY, &rhv);
	g_cur_t = (float)sensor_value_to_double(&tv);
	g_cur_rh = (float)sensor_value_to_double(&rhv);
	return 0;
}

static int read_adxl362_motion(void)
{
	if (!device_is_ready(accel)) {
		g_cur_occ = false;
		return -ENODEV;
	}
	struct sensor_value raw[3];
	int err = sensor_sample_fetch(accel);

	if (!err) {
		err = sensor_channel_get(accel, SENSOR_CHAN_ACCEL_XYZ, raw);
	}
	if (err) {
		g_cur_occ = false;
		return err;
	}
	float ax = (float)sensor_value_to_double(&raw[0]);
	float ay = (float)sensor_value_to_double(&raw[1]);
	float az = (float)sensor_value_to_double(&raw[2]);
	float mag = sqrtf(ax * ax + ay * ay + az * az);

	g_cur_occ = (fabsf(mag - GRAVITY_MS2) > MOTION_DEV_THRESH);
	return 0;
}

static int read_bme688_gas(void)
{
	if (!device_is_ready(bme)) {
		return -ENODEV;
	}
	struct sensor_value gv;
	int err = sensor_channel_get(bme, SENSOR_CHAN_GAS_RES, &gv);

	if (!err) {
		g_cur_gas_ohm = gv.val1;
	}
	return err;
}

static int read_sensor_stub(void)
{
	/* Future sensor stub: enable driver in prj.conf and replace this hook. */
	return -ENOTSUP;
}

static struct sensor_slot g_sensors[SENS_COUNT] = {
	[SENS_BME688]  = { "BME688",  true,  true,  true,  0, read_bme688_trh },
	[SENS_ADXL362] = { "ADXL362", true,  true,  true,  0, read_adxl362_motion },
	[SENS_GAS]     = { "GAS",     true,  false, false, 0, read_bme688_gas },
	[SENS_LIGHT]   = { "LIGHT",   false, false, false, 0, read_sensor_stub },
	[SENS_IMU]     = { "IMU",     false, false, false, 0, read_sensor_stub },
	[SENS_MAG]     = { "MAG",     false, false, false, 0, read_sensor_stub },
	[SENS_MIC]     = { "MIC",     false, false, false, 0, read_sensor_stub },
	[SENS_BATT]    = { "BATT",    false, false, false, 0, read_sensor_stub },
};

static uint8_t sensor_enabled_mask(void)
{
	uint8_t mask = 0;

	for (int i = 0; i < SENS_COUNT; i++) {
		if (g_sensors[i].enabled) {
			mask |= (uint8_t)(1U << i);
		}
	}
	return mask;
}

static int poll_sensor_locked(enum sensor_id id)
{
	struct sensor_slot *s = &g_sensors[id];

	if (!s->implemented || !s->enabled || !s->read_fn) {
		return -EACCES;
	}
	s->reads++;
	return s->read_fn();
}

static void restore_default_sensors_locked(void)
{
	for (int i = 0; i < SENS_COUNT; i++) {
		g_sensors[i].enabled = g_sensors[i].default_enabled;
	}
}

static const char *mode_name(enum node_mode m)
{
	switch (m) {
	case MODE_B0: return "B0";
	case MODE_B4: return "B4";
	case MODE_LOW: return "LOW";
	case MODE_DEFER: return "DEFER";
	default: return "B4";
	}
}

static void reset_counters_locked(void)
{
	g_ticks = 0;
	for (int i = 0; i < SENS_COUNT; i++) {
		g_sensors[i].reads = 0;
	}
	g_ble_tx = 0;
	g_tx_bytes = 0;
	g_quiet_ticks = 0;
	g_active_us = 0;
	g_has_last_tx = false;
	g_empty_streak = 0;
	g_ticks_since_tx = 0;
	g_defer_count = 0;
	g_defer_t_c100_sum = 0;
	g_defer_rh_10_sum = 0;
	g_defer_occ_ticks = 0;
	g_flush_requested = false;
	g_in_quiet = false;
	g_reset_ms = k_uptime_get();
}

static void send_nus_line(const char *buf, int len, bool count_as_data_tx)
{
	if (len <= 0) {
		return;
	}
	uint32_t c0 = k_cycle_get_32();
	int err = -ENOTCONN;

	if (current_conn) {
		err = bt_nus_send(current_conn, buf, (uint16_t)len);
	}
	uint32_t c1 = k_cycle_get_32();
	g_active_us += k_cyc_to_us_near64(c1 - c0);

	if (count_as_data_tx) {
		/* Count TX even when running untethered on PPK2 bench without BLE peer */
		g_ble_tx++;
		g_tx_bytes += (uint32_t)len;
	}
	if (err && err != -ENOTCONN) {
		LOG_WRN("NUS send err=%d", err);
	}
}

static void send_sensor_list_locked(void)
{
	char msg[176];
	int pos = snprintf(msg, sizeof(msg), "SENSORS");

	for (int i = 0; i < SENS_COUNT && pos < (int)sizeof(msg) - 24; i++) {
		const char *st = !g_sensors[i].implemented ? "STUB" :
				 (g_sensors[i].enabled ? "ON" : "OFF");
		pos += snprintf(msg + pos, sizeof(msg) - (size_t)pos,
				",%s=%s(%u)", g_sensors[i].name, st, g_sensors[i].reads);
	}
	if (pos < (int)sizeof(msg) - 1) {
		msg[pos++] = '\n';
		msg[pos] = '\0';
	}
	send_nus_line(msg, pos, false);
}

static void send_stats_locked(void)
{
	char msg[176];
	int64_t up_ms = k_uptime_get() - g_reset_ms;
	int len = snprintf(
		msg, sizeof(msg),
		"STATS,mode=%s,tick_ms=%d,ticks=%u,bme=%u,acc=%u,tx=%u,bytes=%u,quiet=%u,defer=%u,smask=0x%02x,act_us=%llu,up_ms=%lld\n",
		mode_name(g_mode), (int)g_tick_ms,
		g_ticks, g_sensors[SENS_BME688].reads, g_sensors[SENS_ADXL362].reads,
		g_ble_tx, g_tx_bytes, g_quiet_ticks, g_defer_count,
		sensor_enabled_mask(),
		(unsigned long long)g_active_us, (long long)up_ms);
	send_nus_line(msg, len, false);
}

static void flush_deferred_locked(void)
{
	if (g_defer_count == 0) {
		return;
	}
	int32_t t_c100 = (int32_t)(g_defer_t_c100_sum / (int64_t)g_defer_count);
	int32_t rh_10 = (int32_t)(g_defer_rh_10_sum / (int64_t)g_defer_count);
	char msg[160];
	int len = snprintf(
		msg, sizeof(msg),
		"BATCH,mode=%s,n=%u,t=%d.%02d,rh=%d.%01d,occ_n=%u,bme=%u,tx=%u,smask=0x%02x,act_us=%llu\n",
		mode_name(g_mode), g_defer_count,
		t_c100 / 100, abs(t_c100 % 100),
		rh_10 / 10, abs(rh_10 % 10),
		g_defer_occ_ticks, g_sensors[SENS_BME688].reads, g_ble_tx + 1,
		sensor_enabled_mask(),
		(unsigned long long)g_active_us);
	send_nus_line(msg, len, true);
	g_defer_count = 0;
	g_defer_t_c100_sum = 0;
	g_defer_rh_10_sum = 0;
	g_defer_occ_ticks = 0;
}

static void handle_sensor_cmd_locked(const char *arg)
{
	if (strcmp(arg, "LIST") == 0) {
		send_sensor_list_locked();
		return;
	}
	if (strcmp(arg, "ALL DEFAULT") == 0) {
		restore_default_sensors_locked();
		char ack[48];
		int al = snprintf(ack, sizeof(ack), "ACK,SENSOR=DEFAULT,SMASK=0x%02x\n",
				  sensor_enabled_mask());
		send_nus_line(ack, al, false);
		return;
	}

	/* Expected format: "<NAME> ON" or "<NAME> OFF" */
	const char *sp = strchr(arg, ' ');
	if (!sp) {
		send_nus_line("ERR,SENSOR_SYNTAX\n", 18, false);
		return;
	}
	size_t nlen = (size_t)(sp - arg);
	const char *action = sp + 1;
	bool turn_on;

	if (strcmp(action, "ON") == 0) {
		turn_on = true;
	} else if (strcmp(action, "OFF") == 0) {
		turn_on = false;
	} else {
		send_nus_line("ERR,SENSOR_STATE\n", 17, false);
		return;
	}

	for (int i = 0; i < SENS_COUNT; i++) {
		if (strlen(g_sensors[i].name) == nlen &&
		    strncmp(g_sensors[i].name, arg, nlen) == 0) {
			if (turn_on && !g_sensors[i].implemented) {
				char err[64];
				int el = snprintf(err, sizeof(err),
						  "ERR,SENSOR_STUB,%s\n", g_sensors[i].name);
				send_nus_line(err, el, false);
				return;
			}
			g_sensors[i].enabled = turn_on;
			char ack[64];
			int al = snprintf(ack, sizeof(ack),
					  "ACK,SENSOR=%s,STATE=%s,SMASK=0x%02x\n",
					  g_sensors[i].name, turn_on ? "ON" : "OFF",
					  sensor_enabled_mask());
			send_nus_line(ack, al, false);
			return;
		}
	}
	send_nus_line("ERR,SENSOR_UNKNOWN\n", 19, false);
}

static void on_nus_received(struct bt_conn *conn, const uint8_t *const data, uint16_t len)
{
	ARG_UNUSED(conn);
	char cmd[64];
	size_t n = len < (sizeof(cmd) - 1) ? len : (sizeof(cmd) - 1);

	memcpy(cmd, data, n);
	cmd[n] = '\0';
	while (n > 0 && (cmd[n - 1] == '\r' || cmd[n - 1] == '\n' || cmd[n - 1] == ' ')) {
		cmd[--n] = '\0';
	}

	k_mutex_lock(&state_lock, K_FOREVER);
	if (strcmp(cmd, "MODE B0") == 0) {
		flush_deferred_locked();
		g_mode = MODE_B0;
		reset_counters_locked();
		send_nus_line("ACK,MODE=B0\n", 12, false);
	} else if (strcmp(cmd, "MODE B4") == 0) {
		flush_deferred_locked();
		g_mode = MODE_B4;
		reset_counters_locked();
		send_nus_line("ACK,MODE=B4\n", 12, false);
	} else if (strcmp(cmd, "MODE LOW") == 0) {
		flush_deferred_locked();
		g_mode = MODE_LOW;
		reset_counters_locked();
		send_nus_line("ACK,MODE=LOW\n", 13, false);
	} else if (strcmp(cmd, "MODE DEFER") == 0) {
		g_mode = MODE_DEFER;
		reset_counters_locked();
		send_nus_line("ACK,MODE=DEFER\n", 15, false);
	} else if (strncmp(cmd, "TICK ", 5) == 0) {
		int v = atoi(cmd + 5);
		if (v < MIN_TICK_MS) {
			v = MIN_TICK_MS;
		}
		if (v > MAX_TICK_MS) {
			v = MAX_TICK_MS;
		}
		g_tick_ms = v;
		char ack[32];
		int al = snprintf(ack, sizeof(ack), "ACK,TICK=%d\n", (int)g_tick_ms);
		send_nus_line(ack, al, false);
	} else if (strcmp(cmd, "OCC AUTO") == 0) {
		g_occ_src = OCC_AUTO;
		send_nus_line("ACK,OCC=AUTO\n", 13, false);
	} else if (strcmp(cmd, "OCC 1") == 0) {
		g_occ_src = OCC_FORCE_1;
		send_nus_line("ACK,OCC=1\n", 10, false);
	} else if (strcmp(cmd, "OCC 0") == 0) {
		g_occ_src = OCC_FORCE_0;
		send_nus_line("ACK,OCC=0\n", 10, false);
	} else if (strncmp(cmd, "SENSOR ", 7) == 0) {
		handle_sensor_cmd_locked(cmd + 7);
	} else if (strcmp(cmd, "FLUSH") == 0) {
		/* Execute flush on main thread (4 KB stack) instead of BLE RX thread */
		g_flush_requested = true;
		k_sem_give(&wake_sem);
		send_nus_line("ACK,FLUSH\n", 10, false);
	} else if (strcmp(cmd, "RESET") == 0) {
		reset_counters_locked();
		send_nus_line("ACK,RESET\n", 10, false);
	} else if (strcmp(cmd, "STATS") == 0) {
		send_stats_locked();
	} else {
		send_nus_line("ERR,UNKNOWN_CMD\n", 16, false);
	}
	k_mutex_unlock(&state_lock);
}

static struct bt_nus_cb nus_callbacks = {
	.received = on_nus_received,
};

static const struct bt_data advertising_data[] = {
	BT_DATA_BYTES(BT_DATA_FLAGS, (BT_LE_AD_GENERAL | BT_LE_AD_NO_BREDR)),
	BT_DATA(BT_DATA_NAME_COMPLETE, CONFIG_BT_DEVICE_NAME, sizeof(CONFIG_BT_DEVICE_NAME) - 1),
};

static const struct bt_data scan_response_data[] = {
	BT_DATA_BYTES(BT_DATA_UUID128_ALL, BT_UUID_NUS_VAL),
};

static void start_advertising(void)
{
	bt_le_adv_start(BT_LE_ADV_PARAM(BT_LE_ADV_OPT_CONN, BT_GAP_ADV_FAST_INT_MIN_2,
					BT_GAP_ADV_FAST_INT_MAX_2, NULL),
			advertising_data, ARRAY_SIZE(advertising_data),
			scan_response_data, ARRAY_SIZE(scan_response_data));
}

static void on_connected(struct bt_conn *conn, uint8_t err)
{
	if (err) {
		return;
	}
	current_conn = bt_conn_ref(conn);
	LOG_INF("Gateway connected");
}

static void on_disconnected(struct bt_conn *conn, uint8_t reason)
{
	ARG_UNUSED(conn);
	if (current_conn) {
		bt_conn_unref(current_conn);
		current_conn = NULL;
	}
	LOG_INF("Gateway disconnected (reason %u)", reason);
}

static void on_recycled(void)
{
	start_advertising();
}

BT_CONN_CB_DEFINE(conn_callbacks) = {
	.connected = on_connected,
	.disconnected = on_disconnected,
	.recycled = on_recycled,
};

static bool sample_occupancy_locked(void)
{
	if (g_occ_src == OCC_FORCE_1) {
		g_cur_occ = true;
		return true;
	}
	if (g_occ_src == OCC_FORCE_0) {
		g_cur_occ = false;
		return false;
	}
	if (poll_sensor_locked(SENS_ADXL362) != 0) {
		g_cur_occ = false;
	}
	return g_cur_occ;
}

static void run_one_tick(void)
{
	k_mutex_lock(&state_lock, K_FOREVER);
	uint32_t c0 = k_cycle_get_32();

	g_ticks++;
	g_ticks_since_tx++;

	bool occ = sample_occupancy_locked();
	if (occ) {
		g_empty_streak = 0;
	} else {
		g_empty_streak++;
	}

	bool quiet = (g_mode == MODE_B4 || g_mode == MODE_DEFER) &&
		     (g_empty_streak >= QUIET_AFTER_EMPTY_TICKS);
	if (g_mode == MODE_LOW) {
		quiet = true;
	}
	g_in_quiet = quiet;
	if (quiet) {
		g_quiet_ticks++;
	}

	bool occ_changed = (!g_has_last_tx) || (occ != g_last_tx_occ);
	bool do_climate_read = false;

	if (g_mode == MODE_B0) {
		do_climate_read = true;
	} else if (g_mode == MODE_B4 || g_mode == MODE_DEFER) {
		do_climate_read = (!quiet) || occ_changed || ((g_ticks % QUIET_READ_EVERY_TICKS) == 0);
	} else { /* MODE_LOW */
		do_climate_read = occ_changed || ((g_ticks % LOW_READ_EVERY_TICKS) == 0);
	}

	bool do_tx = false;
	if (do_climate_read) {
		/* Primary climate sensor (default ON) */
		(void)poll_sensor_locked(SENS_BME688);

		/* Optional sensors (all default OFF; polled only if Pi enabled them) */
		for (int i = SENS_GAS; i < SENS_COUNT; i++) {
			if (g_sensors[i].enabled && g_sensors[i].implemented) {
				(void)poll_sensor_locked((enum sensor_id)i);
			}
		}

		if (g_mode == MODE_B0) {
			do_tx = true;
		} else if (g_mode == MODE_B4) {
			do_tx = (!g_has_last_tx) || occ_changed ||
				(fabsf(g_cur_t - g_last_tx_t) >= B4_DT_THRESH_C) ||
				(fabsf(g_cur_rh - g_last_tx_rh) >= B4_DRH_THRESH_PCT) ||
				(g_ticks_since_tx >= B4_HEARTBEAT_TICKS);
		} else if (g_mode == MODE_LOW) {
			do_tx = (!g_has_last_tx) || occ_changed ||
				(fabsf(g_cur_t - g_last_tx_t) >= LOW_DT_THRESH_C) ||
				(fabsf(g_cur_rh - g_last_tx_rh) >= LOW_DRH_THRESH_PCT) ||
				(g_ticks_since_tx >= LOW_HEARTBEAT_TICKS);
		} else { /* MODE_DEFER: accumulate locally, no radio TX until FLUSH */
			g_defer_count++;
			g_defer_t_c100_sum += (int32_t)(g_cur_t * 100.0f + (g_cur_t >= 0 ? 0.5f : -0.5f));
			g_defer_rh_10_sum += (int32_t)(g_cur_rh * 10.0f + 0.5f);
			if (occ) {
				g_defer_occ_ticks++;
			}
			do_tx = false;
		}
	}

	uint32_t c1 = k_cycle_get_32();
	g_active_us += k_cyc_to_us_near64(c1 - c0);

	if (do_tx) {
		g_has_last_tx = true;
		g_last_tx_t = g_cur_t;
		g_last_tx_rh = g_cur_rh;
		g_last_tx_occ = occ;
		g_ticks_since_tx = 0;

		int t_c100 = (int)(g_cur_t * 100.0f + (g_cur_t >= 0 ? 0.5f : -0.5f));
		int rh_10 = (int)(g_cur_rh * 10.0f + 0.5f);
		char msg[176];
		int len = snprintf(
			msg, sizeof(msg),
			"DATA,mode=%s,seq=%u,t=%d.%02d,rh=%d.%01d,occ=%d,quiet=%d,bme=%u,tx=%u,smask=0x%02x,act_us=%llu\n",
			mode_name(g_mode), g_ticks,
			t_c100 / 100, abs(t_c100 % 100),
			rh_10 / 10, abs(rh_10 % 10),
			occ ? 1 : 0, quiet ? 1 : 0,
			g_sensors[SENS_BME688].reads, g_ble_tx + 1,
			sensor_enabled_mask(),
			(unsigned long long)g_active_us);
		send_nus_line(msg, len, true);
	}

	int32_t sleep_ms = g_tick_ms;
	k_mutex_unlock(&state_lock);

	/* Wake immediately if BLE requested a deferred FLUSH */
	if (k_sem_take(&wake_sem, K_MSEC(sleep_ms)) == 0) {
		k_mutex_lock(&state_lock, K_FOREVER);
		if (g_flush_requested) {
			g_flush_requested = false;
			flush_deferred_locked();
		}
		k_mutex_unlock(&state_lock);
	}
}

int main(void)
{
	k_mutex_init(&state_lock);
	restore_default_sensors_locked();
	reset_counters_locked();

	if (!device_is_ready(bme)) {
		LOG_ERR("BME688 not ready");
	}
	if (!device_is_ready(accel)) {
		LOG_WRN("ADXL362 not ready (will rely on OCC command)");
	}

	int err = bt_enable(NULL);
	if (err) {
		LOG_ERR("bt_enable failed (%d)", err);
		return 0;
	}
	err = bt_nus_init(&nus_callbacks);
	if (err) {
		LOG_ERR("bt_nus_init failed (%d)", err);
		return 0;
	}

	start_advertising();
	LOG_INF("ECO-PhyKAI Thingy:53 ready (BLE: %s, smask=0x%02x)",
		CONFIG_BT_DEVICE_NAME, sensor_enabled_mask());

	while (true) {
		run_one_tick();
	}
	return 0;
}

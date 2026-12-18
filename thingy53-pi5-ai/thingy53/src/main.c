/*
 * Thingy:53 TinyML node.
 *
 * Reads the ADXL362 accelerometer and detects motion events, then sends them to the
 * Raspberry Pi over the Nordic UART Service as text, e.g. "MOTION 1.42" or "wave 0.91".
 *
 * Two modes:
 *  - Default: a simple threshold on acceleration magnitude (works with no trained model).
 *  - CONFIG_EI_WRAPPER=y (edge_impulse.conf): runs your trained Edge Impulse classifier.
 */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/sensor.h>
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/conn.h>
#include <zephyr/logging/log.h>
#include <bluetooth/services/nus.h>

#ifdef CONFIG_EI_WRAPPER
#include <ei_wrapper.h>
#endif

LOG_MODULE_REGISTER(app, LOG_LEVEL_INF);

#define SAMPLE_PERIOD_MS      10    /* 100 Hz - match this in Edge Impulse */
#define GRAVITY               9.81f
#define MOTION_THRESHOLD      4.0f  /* m/s^2 away from 1 g counts as motion */
#define MIN_EVENT_INTERVAL_MS 2000  /* don't flood the Pi with events */
#define MIN_CONFIDENCE        0.7f
#define IDLE_LABEL            "idle"

static const struct device *const accel = DEVICE_DT_GET_ONE(adi_adxl362);
static struct bt_conn *current_conn;
static int64_t last_event_ms;

static const struct bt_data advertising_data[] = {
	BT_DATA_BYTES(BT_DATA_FLAGS, (BT_LE_AD_GENERAL | BT_LE_AD_NO_BREDR)),
	BT_DATA(BT_DATA_NAME_COMPLETE, CONFIG_BT_DEVICE_NAME, sizeof(CONFIG_BT_DEVICE_NAME) - 1),
};

static const struct bt_data scan_response_data[] = {
	BT_DATA_BYTES(BT_DATA_UUID128_ALL, BT_UUID_NUS_VAL),
};

static void send_event(const char *label, float score)
{
	int64_t now = k_uptime_get();

	if (now - last_event_ms < MIN_EVENT_INTERVAL_MS) {
		return;
	}
	last_event_ms = now;

	/* Integer formatting: no float printf support needed */
	int hundredths = (int)(score * 100.0f + 0.5f);
	char message[48];
	int len = snprintf(message, sizeof(message), "%s %d.%02d", label,
			   hundredths / 100, hundredths % 100);

	LOG_INF("Event: %s", message);
	if (current_conn) {
		bt_nus_send(current_conn, message, len);
	}
}

static void on_connected(struct bt_conn *conn, uint8_t err)
{
	if (err) {
		return;
	}
	current_conn = bt_conn_ref(conn);
	LOG_INF("Pi connected");
}

static void on_disconnected(struct bt_conn *conn, uint8_t reason)
{
	if (current_conn) {
		bt_conn_unref(current_conn);
		current_conn = NULL;
	}
	LOG_INF("Pi disconnected (reason %u)", reason);
}

static void on_recycled(void)
{
	/* Connection object freed - start advertising again so the Pi can reconnect */
	bt_le_adv_start(BT_LE_ADV_PARAM(BT_LE_ADV_OPT_CONN, BT_GAP_ADV_FAST_INT_MIN_2,
					BT_GAP_ADV_FAST_INT_MAX_2, NULL),
			advertising_data, ARRAY_SIZE(advertising_data),
			scan_response_data, ARRAY_SIZE(scan_response_data));
}

BT_CONN_CB_DEFINE(conn_callbacks) = {
	.connected = on_connected,
	.disconnected = on_disconnected,
	.recycled = on_recycled,
};

static int read_acceleration(float xyz[3])
{
	struct sensor_value raw[3];
	int err = sensor_sample_fetch(accel);

	if (!err) {
		err = sensor_channel_get(accel, SENSOR_CHAN_ACCEL_XYZ, raw);
	}
	if (err) {
		return err;
	}
	for (int i = 0; i < 3; i++) {
		xyz[i] = (float)sensor_value_to_double(&raw[i]);
	}
	return 0;
}

#ifdef CONFIG_EI_WRAPPER
static void on_classification_ready(int err)
{
	const char *label;
	float confidence;

	if (err) {
		LOG_ERR("Classification failed: %d", err);
		return;
	}
	/* Results come sorted by confidence; the first one is the best */
	if (!ei_wrapper_get_next_classification_result(&label, &confidence, NULL) &&
	    confidence >= MIN_CONFIDENCE && strcmp(label, IDLE_LABEL) != 0) {
		send_event(label, confidence);
	}
}

static void handle_sample(const float xyz[3])
{
	static size_t samples_in_window;

	ei_wrapper_add_data(xyz, 3);
	samples_in_window++;
	if (samples_in_window * 3 >= ei_wrapper_get_window_size()) {
		samples_in_window = 0;
		ei_wrapper_start_prediction(0, 0);
	}
}
#else
static void handle_sample(const float xyz[3])
{
	float magnitude = sqrtf(xyz[0] * xyz[0] + xyz[1] * xyz[1] + xyz[2] * xyz[2]);
	float deviation = fabsf(magnitude - GRAVITY);

	if (deviation > MOTION_THRESHOLD) {
		send_event("MOTION", deviation);
	}
}
#endif

int main(void)
{
	if (!device_is_ready(accel)) {
		LOG_ERR("Accelerometer not ready");
		return 0;
	}

#ifdef CONFIG_EI_WRAPPER
	if (ei_wrapper_init(on_classification_ready)) {
		LOG_ERR("Edge Impulse init failed");
		return 0;
	}
	LOG_INF("Edge Impulse model loaded (window %u values)",
		(unsigned int)ei_wrapper_get_window_size());
#endif

	if (bt_enable(NULL) || bt_nus_init(NULL)) {
		LOG_ERR("Bluetooth init failed");
		return 0;
	}
	on_recycled(); /* start advertising */
	LOG_INF("Advertising as %s", CONFIG_BT_DEVICE_NAME);

	float xyz[3];

	while (true) {
		if (!read_acceleration(xyz)) {
			handle_sample(xyz);
		}
		k_sleep(K_MSEC(SAMPLE_PERIOD_MS));
	}
	return 0;
}

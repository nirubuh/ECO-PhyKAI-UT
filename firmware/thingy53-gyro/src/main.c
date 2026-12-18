/*
 * Thingy:53 gyroscope explorer.
 * Reads the Bosch BMI270 (gyroscope + accelerometer) at 100 Hz and prints one
 * CSV line per reading over the USB serial port:
 *   t_ms,gx_dps,gy_dps,gz_dps,ax_ms2,ay_ms2,az_ms2
 */
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/sensor.h>
#include <stdio.h>

#define SAMPLE_RATE_HZ   100
#define GYRO_RANGE_DPS   1000  /* allowed: 125, 250, 500, 1000, 2000 (chip has no others) */
#define ACCEL_RANGE_G    4     /* allowed: 2, 4, 8, 16 */
#define RAD_TO_DEG       57.29577951308232

static void set_attr(const struct device *imu, enum sensor_channel chan,
		     enum sensor_attribute attr, int value)
{
	struct sensor_value v = { .val1 = value, .val2 = 0 };
	int err = sensor_attr_set(imu, chan, attr, &v);

	if (err) {
		printf("# attr %d on chan %d failed: %d\n", attr, chan, err);
	}
}

static void configure(const struct device *imu)
{
	/* Range and oversampling first, sampling frequency LAST:
	 * setting a frequency is what powers the sensor on. */
	set_attr(imu, SENSOR_CHAN_GYRO_XYZ, SENSOR_ATTR_FULL_SCALE, GYRO_RANGE_DPS);
	set_attr(imu, SENSOR_CHAN_GYRO_XYZ, SENSOR_ATTR_OVERSAMPLING, 1);
	set_attr(imu, SENSOR_CHAN_GYRO_XYZ, SENSOR_ATTR_SAMPLING_FREQUENCY, SAMPLE_RATE_HZ);

	set_attr(imu, SENSOR_CHAN_ACCEL_XYZ, SENSOR_ATTR_FULL_SCALE, ACCEL_RANGE_G);
	set_attr(imu, SENSOR_CHAN_ACCEL_XYZ, SENSOR_ATTR_OVERSAMPLING, 1);
	set_attr(imu, SENSOR_CHAN_ACCEL_XYZ, SENSOR_ATTR_SAMPLING_FREQUENCY, SAMPLE_RATE_HZ);
}

int main(void)
{
	const struct device *const imu = DEVICE_DT_GET_ONE(bosch_bmi270);
	struct sensor_value gyr[3], acc[3];
	const int64_t period_ms = 1000 / SAMPLE_RATE_HZ;
	int64_t next_ms;

	if (!device_is_ready(imu)) {
		/* Keep reporting so the problem is visible in a serial terminal */
		while (1) {
			printf("# ERROR: BMI270 not ready\n");
			k_msleep(1000);
		}
	}

	configure(imu);
	next_ms = k_uptime_get();

	while (1) {
		/* Sleep until an absolute time so the rate stays at 100 Hz even
		 * though printing takes a little time. */
		next_ms += period_ms;
		k_sleep(K_TIMEOUT_ABS_MS(next_ms));

		if (sensor_sample_fetch(imu) != 0) {
			continue;
		}
		sensor_channel_get(imu, SENSOR_CHAN_GYRO_XYZ, gyr);
		sensor_channel_get(imu, SENSOR_CHAN_ACCEL_XYZ, acc);

		printf("%lld,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f\n",
		       k_uptime_get(),
		       sensor_value_to_double(&gyr[0]) * RAD_TO_DEG,
		       sensor_value_to_double(&gyr[1]) * RAD_TO_DEG,
		       sensor_value_to_double(&gyr[2]) * RAD_TO_DEG,
		       sensor_value_to_double(&acc[0]),
		       sensor_value_to_double(&acc[1]),
		       sensor_value_to_double(&acc[2]));
	}
	return 0;
}

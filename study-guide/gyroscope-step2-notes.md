# Gyroscope: Step 2, live readings from the Thingy:53

Date: 2026-11-18. Setup: Thingy:53 on USB (COM3), Edge Impulse firmware, project `thingy53-sandbox`.

---

## Part 1: What Claude did (and why)

### 1.1 Asked the Thingy which sensors it has
- **What:** opened the Thingy's USB serial port (COM3, 115200 baud) with Python (`pyserial`) and sent the text command `AT+CONFIG?`.
- **Why:** the Edge Impulse firmware is controlled with **AT commands**, short text commands sent over the serial port. `AT+CONFIG?` asks the board to describe itself.
- **Result (the sensor part):**

| Sensor name       | What it contains                                        | Sample rates   |
|-------------------|---------------------------------------------------------|----------------|
| Accelerometer     | accelerometer only                                      | 20, 62.5, 100 Hz |
| **Inertial**      | **accelerometer + gyroscope + magnetometer**            | **5, 20 Hz**   |
| Microphone        | audio                                                   | 16 kHz         |
| Light / Environment | colour/light, temperature/humidity/pressure/gas      | slow           |

→ ~~The gyroscope is reached through the "Inertial" sensor.~~ **CORRECTION (after recording):** the downloaded "Inertial" recordings contain only `accX/Y/Z` (m/s²) and `magX/Y/Z` (µT), with **no gyroscope columns**. The Edge Impulse firmware does not expose the BMI270 gyroscope at all. Reading the gyro needs our own firmware (see step 3).

### 1.2 Started the Edge Impulse daemon
- **What:** ran `edge-impulse-daemon.cmd` in your Terminal panel (tab "EI daemon").
- **Why:** the daemon is a bridge. It holds the USB serial connection to the Thingy and connects it to the Edge Impulse website, so you can start recordings from the browser and see the data.
- **Why in *your* terminal:** on this laptop, programs that Claude's own shell installs into AppData are hidden from you. The Edge Impulse tool was installed from your terminal, so it runs there.
- **Result:** `Device "thingy53-ps" is now connected to project "thingy53-sandbox"`.
- **Important:** while the daemon runs, it **owns COM3**. Nothing else (nRF Connect Serial Terminal, a Python script) can open the port at the same time. To free it, click into that terminal tab and press **Ctrl+C**.

---

## Part 2: What you do

### 2.1 Open the Data acquisition page
1. In your browser, go to: <https://studio.edgeimpulse.com/studio/1166531/acquisition/training>
2. Log in if asked.
3. On the right side you'll see the **"Collect data"** panel (it may be called "Record new data").

### 2.2 Set up a recording
| Field              | Set to                  | Meaning |
|--------------------|-------------------------|---------|
| Device             | `thingy53-ps`           | your board |
| Label              | e.g. `still`            | a name for what you're doing in this recording |
| Sensor             | **Inertial**            | includes the gyroscope |
| Sample length (ms) | `10000`                 | 10 seconds |
| Frequency          | **20 Hz**               | 20 readings per second |

### 2.3 Run these 5 experiments (one recording each)
Click **Start sampling**, do the motion, and wait until the upload finishes. Then click the new row in the list to see its graph.

| # | Label        | What to do with the Thingy during the 10 s | What you should see |
|---|--------------|---------------------------------------------|---------------------|
| 1 | `still`      | leave it flat on the table, don't touch it or the table | gyro lines **close to 0 but not exactly 0** (noise + bias) |
| 2 | `spin-flat`  | keep it flat and turn it slowly on the table, like a turntable, a few turns back and forth | **one** gyro axis clearly moves; the other two stay near 0 |
| 3 | `tilt`       | pick it up, tilt the front edge down and up a few times (like nodding) | a **different** gyro axis responds |
| 4 | `turn-90`    | still for 3 s → turn it 90° flat on the table in about 1 s → still again | a single bump, then **back to ~0** even though it now points in a new direction |
| 5 | `shake`      | shake it in your hand | large, fast values on all axes |

Afterwards, tell Claude which recordings you made. Claude will then pull the data and explain the numbers with you.

### 2.4 Tips
- In the graph, click the legend entries to **hide** the accelerometer and magnetometer lines, so you only see the gyro ones (names start with `gyr…`).
- The axis directions are printed on the Thingy's circuit board near the motion sensor. You can also find them from experiments 2 and 3.

---

## Part 3: What a gyroscope is (the theory)

### 3.1 What it measures
A gyroscope measures **angular velocity**: **how fast** the board is rotating, around each of three axes, X, Y and Z. The unit is degrees per second (°/s).

- Rotate around Z at 90 °/s → `gyrZ ≈ 90`, `gyrX ≈ gyrY ≈ 0`.
- **It does not measure angle or direction.** A board standing still reads ~0, whichever way it points. That's why experiment 4 goes back to 0 after the turn.

### 3.2 From rate to angle: integration
To get *how far* it turned, add up rate × time over every reading:

    angle ≈ Σ (gyro_reading × Δt)        with Δt = 0.05 s at 20 Hz

In experiment 4, the area under the bump should come out to about **90°**. We'll check this with the real data.

### 3.3 Why "still" isn't exactly 0
- **Noise:** small random jitter on every reading.
- **Bias (offset):** a small constant error, slightly different for each chip, which also drifts with temperature.
- **Drift:** integration adds up the bias too. A bias of 0.5 °/s becomes a **30° error after one minute**. That's why gyros are usually combined with the accelerometer (which knows where "down" is) and the magnetometer (which knows north). That combination is called **sensor fusion**.

### 3.4 Gyroscope vs accelerometer vs magnetometer
| Sensor         | Measures                               | Good at                    | Weak at |
|----------------|----------------------------------------|----------------------------|---------|
| Accelerometer  | linear acceleration + gravity (m/s²)   | tilt when still, shocks     | noisy during motion |
| **Gyroscope**  | **rotation rate (°/s)**                | **fast, smooth rotation**   | **drifts over time** |
| Magnetometer   | magnetic field (µT)                    | compass heading             | disturbed by metal/electronics |

### 3.5 The chip
The Thingy:53's gyro is inside the **Bosch BMI270**, a 6-axis IMU (Inertial Measurement Unit) with an accelerometer and a gyroscope in one chip. It is a **MEMS** sensor: a tiny vibrating structure etched into silicon. When the chip rotates, the **Coriolis effect** pushes the vibrating mass sideways, and the chip measures that sideways movement electrically.

### 3.6 Why this matters for the project (energy)
A gyro draws noticeably more power than an accelerometer, because its MEMS structure has to vibrate the whole time it's on. A common energy-saving pattern is to keep the gyro **off** and switch it on only when the low-power accelerometer detects motion. This is the same event-triggered idea as in ECO-PhyKAI task T2.

"""Connects the Thingy:53 to the camera AI over Bluetooth LE.

The Thingy:53 firmware (../thingy53) sends short text events such as "MOTION 0.93"
over the Nordic UART Service (NUS). When an event arrives, the Pi takes a picture,
runs object detection, and saves the annotated image to captures/.

    python thingy_bridge.py
"""
import asyncio

from bleak import BleakClient, BleakScanner

from camera_detect import Camera, Detector, format_detections, save_capture

DEVICE_NAME = "ThingyAI"  # must match CONFIG_BT_DEVICE_NAME in the firmware
NUS_TX_UUID = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"  # Thingy -> Pi notifications
RECONNECT_DELAY_S = 5


async def run(camera, detector):
    events = asyncio.Queue()

    def on_notify(_, data: bytearray):
        events.put_nowait(data.decode(errors="replace").strip())

    while True:
        print(f"Scanning for '{DEVICE_NAME}'...")
        device = await BleakScanner.find_device_by_name(DEVICE_NAME, timeout=10)
        if device is None:
            await asyncio.sleep(RECONNECT_DELAY_S)
            continue

        try:
            async with BleakClient(device) as client:
                print(f"Connected to {device.address}")
                await client.start_notify(NUS_TX_UUID, on_notify)
                while client.is_connected:
                    try:
                        event = await asyncio.wait_for(events.get(), timeout=1)
                    except asyncio.TimeoutError:
                        continue
                    print(f"Thingy event: {event}")
                    # Detection is CPU-bound; run it off the event loop
                    detections, annotated = await asyncio.to_thread(detector.detect, camera.read())
                    print(f"  camera sees: {format_detections(detections)}")
                    print(f"  saved {save_capture(annotated)}")
        except Exception as error:  # BLE drops are normal; keep trying
            print(f"Connection lost: {error}")
        await asyncio.sleep(RECONNECT_DELAY_S)


def main():
    camera = Camera()
    detector = Detector()
    try:
        asyncio.run(run(camera, detector))
    except KeyboardInterrupt:
        pass
    finally:
        camera.close()


if __name__ == "__main__":
    main()

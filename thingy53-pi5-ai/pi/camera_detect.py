"""Camera + object detection on the Raspberry Pi 5.

Uses the Pi camera through Picamera2, or falls back to a USB webcam via OpenCV.

    python camera_detect.py              # continuous detection, prints results
    python camera_detect.py --show       # also opens a preview window (needs a desktop)
    python camera_detect.py --once       # take one picture, detect, save to captures/
"""
import argparse
import time
from datetime import datetime
from pathlib import Path

import cv2
from ultralytics import YOLO

APP_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = APP_DIR / "models" / "yolo11n_ncnn_model"
CAPTURE_DIR = APP_DIR / "captures"
FRAME_SIZE = (640, 480)


class Camera:
    """Returns BGR frames from the Pi camera, or a USB webcam if none is found."""

    def __init__(self):
        self._picam = None
        self._usb = None
        try:
            from picamera2 import Picamera2

            self._picam = Picamera2()
            config = self._picam.create_preview_configuration(
                main={"size": FRAME_SIZE, "format": "RGB888"}
            )
            self._picam.configure(config)
            self._picam.start()
            time.sleep(1)  # let auto-exposure settle
            print("Using Raspberry Pi camera (Picamera2)")
        except (ImportError, RuntimeError, IndexError) as error:
            print(f"Pi camera unavailable ({error}); trying USB webcam")
            self._usb = cv2.VideoCapture(0)
            if not self._usb.isOpened():
                raise RuntimeError("No camera found") from error

    def read(self):
        if self._picam:
            # Picamera2's "RGB888" format is actually BGR byte order, which OpenCV expects
            return self._picam.capture_array()
        ok, frame = self._usb.read()
        if not ok:
            raise RuntimeError("Failed to read from USB webcam")
        return frame

    def close(self):
        if self._picam:
            self._picam.stop()
        if self._usb:
            self._usb.release()


class Detector:
    def __init__(self, model_path=DEFAULT_MODEL, confidence=0.4, image_size=320):
        self.model = YOLO(str(model_path), task="detect")
        self.confidence = confidence
        self.image_size = image_size

    def detect(self, frame):
        """Returns (list of (label, confidence), annotated frame)."""
        result = self.model(frame, imgsz=self.image_size, conf=self.confidence, verbose=False)[0]
        detections = [
            (result.names[int(box.cls)], float(box.conf)) for box in result.boxes
        ]
        return detections, result.plot()


def save_capture(annotated_frame):
    CAPTURE_DIR.mkdir(exist_ok=True)
    path = CAPTURE_DIR / f"{datetime.now():%Y%m%d_%H%M%S}.jpg"
    cv2.imwrite(str(path), annotated_frame)
    return path


def format_detections(detections):
    return ", ".join(f"{label} {conf:.2f}" for label, conf in detections) or "nothing"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=str(DEFAULT_MODEL))
    parser.add_argument("--conf", type=float, default=0.4)
    parser.add_argument("--show", action="store_true", help="open a preview window")
    parser.add_argument("--once", action="store_true", help="capture a single frame and exit")
    args = parser.parse_args()

    camera = Camera()
    detector = Detector(args.model, args.conf)
    try:
        while True:
            start = time.perf_counter()
            detections, annotated = detector.detect(camera.read())
            fps = 1 / (time.perf_counter() - start)
            print(f"[{fps:4.1f} FPS] {format_detections(detections)}")

            if args.once:
                print(f"Saved {save_capture(annotated)}")
                break
            if args.show:
                cv2.imshow("detections", annotated)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        camera.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

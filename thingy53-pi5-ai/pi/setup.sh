#!/usr/bin/env bash
# One-time setup for the Raspberry Pi 5 (Raspberry Pi OS Bookworm, 64-bit).
# Run from this folder:  bash setup.sh
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="$HOME/ai-env"

echo "==> Updating system packages"
sudo apt update
sudo apt full-upgrade -y

echo "==> Installing camera, vision and Bluetooth packages"
sudo apt install -y \
  rpicam-apps python3-picamera2 python3-opencv \
  python3-venv python3-pip bluez git

echo "==> Creating virtual environment at $VENV_DIR"
# --system-site-packages so the venv can import picamera2/libcamera installed by apt
python3 -m venv --system-site-packages "$VENV_DIR"
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"
pip install --upgrade pip
pip install -r "$APP_DIR/requirements.txt"

echo "==> Exporting YOLO model to NCNN (fastest on the Pi 5 CPU)"
mkdir -p "$APP_DIR/models"
cd "$APP_DIR/models"
python -c "from ultralytics import YOLO; YOLO('yolo11n.pt').export(format='ncnn', imgsz=320)"

echo "==> Checking camera"
rpicam-hello --list-cameras || echo "WARNING: no camera detected - check the ribbon cable."

echo
echo "Done. Activate the environment with:  source $VENV_DIR/bin/activate"
echo "Then try:  python camera_detect.py"

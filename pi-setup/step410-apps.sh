#!/usr/bin/env bash
# Guide steps 4.9 (VNC), 4.12 (Python env), 4.11 (hailo-ollama), 4.10 (hailo-apps).
# hailo-apps runs last because it is the longest (20-40 min).
set -euo pipefail

echo "Enter your Pi password once (nothing shows while typing):"
sudo -v
while true; do sudo -n true; sleep 50; kill -0 "$$" 2>/dev/null || exit; done 2>/dev/null &

echo "=== [1/4] Enabling VNC (remote desktop, to watch live camera video)"
sudo raspi-config nonint do_vnc 0

echo "=== [2/4] Python environment ~/edge-venv with Bluetooth library (bleak)"
python3 -m venv ~/edge-venv --system-site-packages
~/edge-venv/bin/pip install -q --upgrade pip
~/edge-venv/bin/pip install -q bleak
~/edge-venv/bin/python -c "import bleak; print('bleak OK')"

echo "=== [3/4] Hailo GenAI model zoo (hailo-ollama LLM server) - official Raspberry Pi docs URL"
DEB=/tmp/hailo_gen_ai_model_zoo_5.1.1_arm64.deb
wget -q --show-progress -O "$DEB" https://dev-public.hailo.ai/2025_12/Hailo10/hailo_gen_ai_model_zoo_5.1.1_arm64.deb
sudo apt-get install -y -q "$DEB"
rm -f "$DEB"
command -v hailo-ollama && echo "hailo-ollama installed"

echo "=== [4/4] hailo-apps examples (20-40 min, downloads models)"
cd ~/hailo-apps
sudo -E ./install.sh

echo "STEP-4.10-DONE"

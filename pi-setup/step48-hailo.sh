#!/usr/bin/env bash
# Guide step 4.8 (+ camera tools for 4.9): install the Hailo-10H software for the AI HAT+ 2.
# Uses hailo-h10-all. Never install hailo-all on this Pi (that is for the older Hailo-8 HATs).
set -euo pipefail

echo "Enter your Pi password once (nothing shows while typing):"
sudo -v
while true; do sudo -n true; sleep 50; kill -0 "$$" 2>/dev/null || exit; done 2>/dev/null &

export DEBIAN_FRONTEND=noninteractive
APT_OPTS=(-y -q -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

if dpkg -s hailo-all >/dev/null 2>&1; then
  echo "ERROR: hailo-all (Hailo-8 package) is installed and conflicts with hailo-h10-all. Stopping."
  exit 1
fi

echo "=== [1/3] Installing dkms (builds the Hailo kernel driver)"
sudo -E apt-get install "${APT_OPTS[@]}" dkms

echo "=== [2/3] Installing hailo-h10-all (driver, HailoRT runtime, tools) - several minutes"
sudo -E apt-get install "${APT_OPTS[@]}" hailo-h10-all

echo "=== [3/3] Installing camera tools"
sudo -E apt-get install "${APT_OPTS[@]}" rpicam-apps

echo "STEP-4.8-INSTALLED - rebooting now, wait about 1 minute"
sudo reboot

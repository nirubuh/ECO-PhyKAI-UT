#!/usr/bin/env bash
# Guide step 4.6: update all packages and the Pi 5 bootloader firmware (EEPROM).
set -euo pipefail

echo "Enter your Pi password once (nothing shows while typing):"
sudo -v
# Keep sudo rights alive while this script runs
while true; do sudo -n true; sleep 50; kill -0 "$$" 2>/dev/null || exit; done 2>/dev/null &

export DEBIAN_FRONTEND=noninteractive
APT_OPTS=(-y -q -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

echo "=== [1/3] Refreshing package lists"
sudo -E apt-get update -q

echo "=== [2/3] Installing all updates (can take 5-15 min)"
sudo -E apt-get full-upgrade "${APT_OPTS[@]}"

echo "=== [3/3] Updating bootloader firmware"
sudo rpi-eeprom-update -a

echo "STEP-4.6-DONE"

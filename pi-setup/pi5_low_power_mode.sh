#!/usr/bin/env bash
# Reversible headless low-power tuning for Raspberry Pi 5 (ECO-PhyKAI gateway).
# Keeps SSH, Wi-Fi, avahi (.local), and Bluetooth (Thingy:53) untouched.
#
# Usage on the Pi 5:
#   sudo bash ~/pi-setup/pi5_low_power_mode.sh --enable    # apply + reboot
#   sudo bash ~/pi-setup/pi5_low_power_mode.sh --restore   # revert to desktop/VNC + reboot
set -euo pipefail

CFG="/boot/firmware/config.txt"
BEGIN="# --- ECO-PHYKAI LOW-POWER BEGIN ---"
END="# --- ECO-PHYKAI LOW-POWER END ---"

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash $0 --enable | --restore" >&2
  exit 1
fi

MODE="${1:-}"
if [[ "$MODE" != "--enable" && "$MODE" != "--restore" ]]; then
  echo "Usage: sudo bash $0 --enable | --restore" >&2
  exit 1
fi

# Strip any previous ECO-PHYKAI block cleanly
if grep -qF "$BEGIN" "$CFG"; then
  sed -i "/$BEGIN/,/$END/d" "$CFG"
fi

if [[ "$MODE" == "--enable" ]]; then
  echo "[1/4] Switching default boot target to headless CLI (multi-user.target)..."
  systemctl set-default multi-user.target

  echo "[2/4] Disabling wayvnc (desktop remote server)..."
  systemctl disable --now wayvnc 2>/dev/null || true

  echo "[3/4] Enabling Wi-Fi power save on active NetworkManager Wi-Fi connections..."
  while IFS= read -r conn; do
    [[ -n "$conn" ]] && nmcli connection modify "$conn" 802-11-wireless.powersave 3 || true
  done < <(nmcli -t -f NAME,TYPE connection show | awk -F: '$2=="802-11-wireless"{print $1}')

  echo "[4/4] Adding low-power hardware flags to $CFG (audio off, LEDs off, PCIe/Hailo off)..."
  cp -n "$CFG" "${CFG}.bak-pre-lowpower"
  cat >> "$CFG" <<EOF
$BEGIN
dtparam=audio=off
dtparam=act_led_trigger=none
dtparam=act_led_activelow=off
dtparam=pwr_led_trigger=none
dtparam=pwr_led_activelow=off
dtparam=pciex1=off
$END
EOF
  echo "Done! Rebooting in 3 seconds (reconnect over SSH in ~30 s)..."
  sleep 3
  reboot
else
  echo "[1/3] Restoring graphical desktop target + wayvnc..."
  systemctl set-default graphical.target
  systemctl enable --now wayvnc 2>/dev/null || true

  echo "[2/3] Restoring default Wi-Fi power save..."
  while IFS= read -r conn; do
    [[ -n "$conn" ]] && nmcli connection modify "$conn" 802-11-wireless.powersave 0 || true
  done < <(nmcli -t -f NAME,TYPE connection show | awk -F: '$2=="802-11-wireless"{print $1}')

  echo "[3/3] Removed ECO-PHYKAI low-power block from $CFG."
  echo "Done! Rebooting in 3 seconds..."
  sleep 3
  reboot
fi

#!/usr/bin/env bash
set -Eeuo pipefail

NS="artex-honeypot-lab"
HOST_IF="ahp-host"
RESOLV_DIR="/etc/netns/${NS}"
RESOLV_FILE="${RESOLV_DIR}/resolv.conf"

[[ "${EUID}" -eq 0 ]] || { echo "Run with sudo: sudo $0" >&2; exit 1; }
if ip netns list | awk '{print $1}' | grep -Fxq "$NS"; then
  pids="$(ip netns pids "$NS")"
  if [[ -n "$pids" ]]; then
    printf 'Stop these lab processes before cleanup:\n%s\n' "$pids" >&2
    exit 1
  fi
  ip netns del "$NS"
else
  echo "Namespace $NS is absent; cleaning leftover lab configuration."
fi

ip link del "$HOST_IF" >/dev/null 2>&1 || true
nft delete table inet artex_lab_host_guard >/dev/null 2>&1 || true
rm -f "$RESOLV_FILE"
rmdir "$RESOLV_DIR" >/dev/null 2>&1 || true
echo "Removed lab network resources and resolver configuration."

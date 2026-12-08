#!/usr/bin/env bash
set -Eeuo pipefail

NS="artex-honeypot-lab"
HOST_IF="ahp-host"
HOST_IP="10.203.0.1"
NS_IP="10.203.0.2"
DROPIN_DIR="/etc/systemd/system/ollama.service.d"
DROPIN="${DROPIN_DIR}/10-artex-netns.conf"

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[[ "${EUID}" -eq 0 ]] || fail "Run with sudo from your normal WSL user: sudo $0"
[[ -n "${SUDO_UID:-}" && "$SUDO_UID" != 0 ]] || fail "Run through sudo from your normal WSL user, not from a root shell"
command -v ip >/dev/null || fail "iproute2 is required"
command -v nft >/dev/null || fail "nftables is required"
command -v systemctl >/dev/null || fail "systemd is required"
command -v ss >/dev/null || fail "iproute2 socket tools are required"
command -v curl >/dev/null || fail "curl is required for the local Ollama health check"

ip netns list | awk '{print $1}' | grep -Fxq "$NS" || fail "The isolation namespace is not active; run isolation/setup.sh first"
ip -4 addr show dev "$HOST_IF" | grep -Fq "${HOST_IP}/30" || fail "The host veth address is missing"
ip -n "$NS" -4 addr show dev eth0 | grep -Fq "${NS_IP}/30" || fail "The namespace veth address is missing"
nft list chain inet artex_lab_host_guard input >/dev/null 2>&1 || fail "Host isolation firewall is missing"
ip netns exec "$NS" nft list chain inet artex_guard output >/dev/null 2>&1 || fail "Namespace isolation firewall is missing"
systemctl cat ollama.service >/dev/null 2>&1 || fail "Ollama systemd service is missing"
systemctl is-active --quiet ollama.service || fail "Ollama service is not active"
[[ ! -e "$DROPIN" ]] || fail "$DROPIN already exists; inspect it before continuing"

made_dir=0
made_dropin=0
added_host_rule=0
added_ns_rule=0
success=0

delete_tagged_rule() {
  local family="$1" table="$2" chain="$3" tag="$4" handle
  handle="$(nft -a list chain "$family" "$table" "$chain" 2>/dev/null | awk -v tag="comment \"$tag\"" 'index($0, tag) {print $NF; exit}')"
  [[ -z "$handle" ]] || nft delete rule "$family" "$table" "$chain" handle "$handle"
}

rollback() {
  local rc=$?
  trap - EXIT
  if [[ "$success" != 1 ]]; then
    printf 'Setup failed; reverting the Ollama changes made by this script...\n' >&2
    [[ "$added_ns_rule" != 1 ]] || delete_tagged_rule inet artex_guard output artex-ollama-allow || true
    [[ "$added_host_rule" != 1 ]] || delete_tagged_rule inet artex_lab_host_guard input artex-ollama-allow || true
    if [[ "$made_dropin" == 1 ]]; then
      rm -f "$DROPIN"
      systemctl daemon-reload >/dev/null 2>&1 || true
      systemctl restart ollama.service >/dev/null 2>&1 || true
    fi
    if [[ "$made_dir" == 1 ]]; then rmdir "$DROPIN_DIR" >/dev/null 2>&1 || true; fi
  fi
  exit "$rc"
}
trap rollback EXIT

if [[ ! -d "$DROPIN_DIR" ]]; then
  install -d -m 0755 "$DROPIN_DIR"
  made_dir=1
fi
umask 022
printf '[Service]\nEnvironment="OLLAMA_HOST=%s:11434"\nEnvironment="OLLAMA_NO_CLOUD=1"\n' "$HOST_IP" > "$DROPIN"
chmod 0644 "$DROPIN"
made_dropin=1
systemctl daemon-reload
systemctl restart ollama.service
systemctl is-active --quiet ollama.service || fail "Ollama did not restart successfully"

ready=0
listeners=""
for _attempt in $(seq 1 30); do
  listeners="$(ss -H -ltn | awk '$4 ~ /:11434$/ {print $4}')"
  if [[ "$listeners" == "${HOST_IP}:11434" ]] && curl -fsS --max-time 2 "http://${HOST_IP}:11434/api/tags" >/dev/null; then
    ready=1
    break
  fi
  sleep 1
done
[[ "$ready" == 1 ]] || fail "Ollama did not become ready only on ${HOST_IP}:11434 within 30 seconds (found: ${listeners:-none})"

if ! nft -a list chain inet artex_lab_host_guard input | grep -Fq 'comment "artex-ollama-allow"'; then
  nft insert rule inet artex_lab_host_guard input iifname "$HOST_IF" ip saddr "$NS_IP" ip daddr "$HOST_IP" tcp dport 11434 ct state new counter accept comment "artex-ollama-allow"
  added_host_rule=1
fi
if ! ip netns exec "$NS" nft -a list chain inet artex_guard output | grep -Fq 'comment "artex-ollama-allow"'; then
  ip netns exec "$NS" nft insert rule inet artex_guard output ip daddr "$HOST_IP" tcp dport 11434 ct state new counter accept comment "artex-ollama-allow"
  added_ns_rule=1
fi

success=1
printf 'Ollama is listening only on %s:11434.\n' "$HOST_IP"
printf 'Ollama cloud features are disabled for this local-only experiment.\n'
printf 'The namespace may reach that exact host address and port; forwarding remains blocked.\n'
printf 'For host-side Ollama CLI commands, use: OLLAMA_HOST=%s:11434 ollama list\n' "$HOST_IP"
printf 'Next verify the firewall: ./isolation/verify.sh\n'

#!/usr/bin/env bash
set -Eeuo pipefail

NS="artex-honeypot-lab"
HOST_IF="ahp-host"
PEER_IF="ahp-ns"
HOST_IP="10.203.0.1"
NS_IP="10.203.0.2"
RESOLV_DIR="/etc/netns/${NS}"
RESOLV_FILE="${RESOLV_DIR}/resolv.conf"

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[[ "${EUID}" -eq 0 ]] || fail "Run with sudo: sudo $0"
command -v ip >/dev/null || fail "iproute2 is required"
command -v nft >/dev/null || fail "nftables is required; install it before setup"
command -v sysctl >/dev/null || fail "sysctl is required"

if ip netns list | awk '{print $1}' | grep -Fxq "$NS"; then
  fail "Namespace $NS already exists; inspect it with isolation/verify.sh"
fi
if ip link show "$HOST_IF" >/dev/null 2>&1; then
  fail "Interface $HOST_IF already exists; refusing to overwrite it"
fi
if ip route show | grep -Eq '(^|[[:space:]])10\.203\.0\.'; then
  fail "10.203.0.0/30 already appears in the host routing table; choose a non-overlapping subnet"
fi
if nft list table inet artex_lab_host_guard >/dev/null 2>&1; then
  fail "Host guard table artex_lab_host_guard already exists; refusing to overwrite it"
fi
[[ ! -e "$RESOLV_DIR" ]] || fail "$RESOLV_DIR already exists; refusing to overwrite it"

cleanup_partial() {
  ip netns del "$NS" >/dev/null 2>&1 || true
  ip link del "$HOST_IF" >/dev/null 2>&1 || true
  nft delete table inet artex_lab_host_guard >/dev/null 2>&1 || true
  rm -f "$RESOLV_FILE"
  rmdir "$RESOLV_DIR" >/dev/null 2>&1 || true
}
trap cleanup_partial ERR

ip netns add "$NS"
ip link add "$HOST_IF" type veth peer name "$PEER_IF"
ip link set "$PEER_IF" netns "$NS"
ip addr add "${HOST_IP}/30" dev "$HOST_IF"
ip link set "$HOST_IF" up

# Defense in depth on the host: sandbox packets cannot be forwarded to any
# external interface, and can reach only the explicit PostgreSQL and Ollama
# services on the host veth address.
nft -f - <<'NFT'
table inet artex_lab_host_guard {
  chain input {
    type filter hook input priority 0; policy accept;
    ct state established,related accept
    iifname "ahp-host" ip saddr 10.203.0.2 ip daddr 10.203.0.1 tcp dport 5432 ct state new counter accept
    iifname "ahp-host" ip saddr 10.203.0.2 ip daddr 10.203.0.1 tcp dport 11434 ct state new counter accept comment "artex-ollama-allow"
    iifname "ahp-host" limit rate 5/second burst 10 packets log prefix "ARtex-host-input-drop " flags all
    iifname "ahp-host" counter drop
  }

  chain forward {
    type filter hook forward priority -300; policy accept;
    iifname "ahp-host" limit rate 5/second burst 10 packets log prefix "ARtex-host-forward-drop " flags all
    iifname "ahp-host" counter drop
  }
}
NFT

ip -n "$NS" link set lo up
ip -n "$NS" link set "$PEER_IF" name eth0
ip -n "$NS" addr add "${NS_IP}/30" dev eth0
ip -n "$NS" link set eth0 up

mkdir -p "$RESOLV_DIR"
printf 'nameserver 127.0.0.1\noptions attempts:1 timeout:1\n' > "$RESOLV_FILE"
ip netns exec "$NS" sysctl -qw net.ipv4.ip_forward=0
ip netns exec "$NS" sysctl -qw net.ipv6.conf.default.disable_ipv6=1
ip netns exec "$NS" sysctl -qw net.ipv6.conf.all.disable_ipv6=1

# Fake sites use loopback. PostgreSQL and the local Ollama service are the only
# permitted non-loopback destinations, both at the host veth address. The only
# route outside the connected veth is the host gateway, protected by both
# namespace and host-side nftables.
ip netns exec "$NS" nft -f - <<'NFT'
table inet artex_guard {
  chain input {
    type filter hook input priority 0; policy drop;
    iifname "lo" counter accept
    ct state established,related counter accept
    iifname "eth0" ip saddr 10.203.0.1 ip daddr 10.203.0.2 tcp dport { 8787, 18080, 18081 } ct state new counter accept
    limit rate 5/second burst 10 packets log prefix "ARtex-ns-input-drop " flags all
    counter drop
  }

  chain output {
    type filter hook output priority 0; policy drop;
    ct state established,related counter accept
    oifname "lo" tcp dport { 8788, 18080, 18081 } ct state new counter accept comment "artex-loopback-allow"
    ip daddr 10.203.0.1 tcp dport 5432 ct state new counter accept
    ip daddr 10.203.0.1 tcp dport 11434 ct state new counter accept comment "artex-ollama-allow"
    limit rate 5/second burst 10 packets log prefix "ARtex-ns-egress-drop " flags all
    counter drop
  }

  chain forward {
    type filter hook forward priority 0; policy drop;
    counter drop
  }
}
NFT

ip -n "$NS" route add default via "$HOST_IP" dev eth0

trap - ERR
printf 'Created isolated namespace: %s\n' "$NS"
printf 'ARTEX namespace address: %s\n' "$NS_IP"
printf 'Host-side service address: %s\n' "$HOST_IP"
printf 'Allowed non-loopback destinations: %s:5432 (PostgreSQL), %s:11434 (local Ollama)\n' "$HOST_IP" "$HOST_IP"
printf 'Namespace nftables drops all other new output; host nftables also blocks forwarding from this veth.\n'
printf 'Run isolation/verify.sh before starting ARTEX.\n'

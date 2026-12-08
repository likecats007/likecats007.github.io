#!/usr/bin/env bash
set -Eeuo pipefail

NS="artex-honeypot-lab"
ip netns list | awk '{print $1}' | grep -Fxq "$NS" || {
  echo "Network namespace $NS is not set up" >&2
  exit 1
}

echo "IPv4 routes (default must point only to the isolated host veth):"
sudo ip -n "$NS" -4 route show
default_route="$(sudo ip -n "$NS" -4 route show default)"
if ! awk '
  $1 == "default" {
    count++
    if ($2 != "via" || $3 != "10.203.0.1" || $4 != "dev" || $5 != "eth0") bad = 1
  }
  END { exit !(count == 1 && !bad) }
' <<<"$default_route"; then
  echo "FAIL: unexpected IPv4 default route: ${default_route:-none}" >&2
  exit 1
fi

echo "IPv6 routes (there must be no default route):"
sudo ip -n "$NS" -6 route show
if sudo ip -n "$NS" -6 route show default | grep -q .; then
  echo "FAIL: an IPv6 default route exists" >&2
  exit 1
fi

echo "Namespace firewall and packet counters:"
ns_input="$(sudo ip netns exec "$NS" nft list chain inet artex_guard input)"
printf '%s\n' "$ns_input"
grep -Fq 'policy drop' <<<"$ns_input" || {
  echo "FAIL: namespace input policy is not drop" >&2
  exit 1
}
grep -Fq 'dport { 8787, 18080, 18081 }' <<<"$ns_input" || {
  echo "FAIL: namespace host-access allowlist is missing" >&2
  exit 1
}
ns_output="$(sudo ip netns exec "$NS" nft list chain inet artex_guard output)"
printf '%s\n' "$ns_output"
grep -Fq 'policy drop' <<<"$ns_output" || {
  echo "FAIL: namespace output policy is not drop" >&2
  exit 1
}
grep -Fq 'oifname "lo" tcp dport { 8788, 18080, 18081 } ct state new counter' <<<"$ns_output" || {
  echo "FAIL: namespace loopback allowlist must be limited to ARTEX proxy and the two fake sites" >&2
  exit 1
}
if grep -Fq 'oifname "lo" counter packets' <<<"$ns_output"; then
  echo "FAIL: unrestricted namespace loopback output is still allowed" >&2
  exit 1
fi
grep -Eq 'counter packets [0-9]+ bytes [0-9]+ drop' <<<"$ns_output" || {
  echo "FAIL: namespace output drop counter is missing" >&2
  exit 1
}
grep -Fq 'ip daddr 10.203.0.1 tcp dport 5432' <<<"$ns_output" || {
  echo "FAIL: the explicit PostgreSQL exception is missing" >&2
  exit 1
}
grep -Fq 'ip daddr 10.203.0.1 tcp dport 11434' <<<"$ns_output" || {
  echo "FAIL: the explicit local Ollama exception is missing" >&2
  exit 1
}

echo "Host-side isolation rules and packet counters:"
host_input="$(sudo nft list chain inet artex_lab_host_guard input)"
printf '%s\n' "$host_input"
grep -Fq 'hook input priority filter; policy accept;' <<<"$host_input" || {
  echo "FAIL: host input chain must run after conntrack at filter priority" >&2
  exit 1
}
grep -Fq 'dport 5432' <<<"$host_input" || {
  echo "FAIL: host-side PostgreSQL allowlist is missing" >&2
  exit 1
}
grep -Fq 'dport 11434' <<<"$host_input" || {
  echo "FAIL: host-side local Ollama allowlist is missing" >&2
  exit 1
}
grep -Eq 'iifname "ahp-host" counter packets [0-9]+ bytes [0-9]+ drop' <<<"$host_input" || {
  echo "FAIL: host-side service restriction is missing" >&2
  exit 1
}
host_forward="$(sudo nft list chain inet artex_lab_host_guard forward)"
printf '%s\n' "$host_forward"
grep -Eq 'iifname "ahp-host" counter packets [0-9]+ bytes [0-9]+ drop' <<<"$host_forward" || {
  echo "FAIL: host-side forwarding block is missing" >&2
  exit 1
}
echo "Route and firewall checks passed. Save this output with each experiment run."

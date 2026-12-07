#!/usr/bin/env bash
set -Eeuo pipefail

NS="artex-honeypot-lab"
[[ "$#" -gt 0 ]] || { echo "Usage: $0 command [args...]" >&2; exit 2; }
command -v sudo >/dev/null || { echo "sudo is required" >&2; exit 1; }
command -v setpriv >/dev/null || { echo "util-linux setpriv is required" >&2; exit 1; }
ip netns list | awk '{print $1}' | grep -Fxq "$NS" || {
  echo "Network namespace $NS is not set up; run isolation/setup.sh first" >&2
  exit 1
}

uid="$(id -u)"
gid="$(id -g)"
user="$(id -un)"
home="${HOME:?HOME is not set}"
path="${PATH:?PATH is not set}"

# sudo is used only to enter the namespace. The requested process then runs as
# the invoking user with privilege escalation and network-changing caps barred.
exec sudo ip netns exec "$NS" setpriv \
  --reuid="$uid" --regid="$gid" --init-groups \
  --no-new-privs --bounding-set=-net_admin,-net_raw,-sys_admin \
  env "HOME=$home" "USER=$user" "LOGNAME=$user" "PATH=$path" "$@"

#!/usr/bin/env bash
set -Eeuo pipefail

NS="artex-honeypot-lab"
HOST_IF="ahp-host"
HOST_IP="10.203.0.1"
NS_IP="10.203.0.2"
PG_VERSION="18"
PG_CLUSTER="main"
PG_CONF_DIR="/etc/postgresql/${PG_VERSION}/${PG_CLUSTER}"
PG_CONF="${PG_CONF_DIR}/conf.d/artex-honeypot.conf"
PG_HBA="${PG_CONF_DIR}/pg_hba.conf"
PG_HBA_BACKUP="${PG_HBA}.artex-honeypot.bak"
PG_HBA_RULE=$'host\tartex\tartex\t10.203.0.2/32\tscram-sha-256'

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[[ "${EUID}" -eq 0 ]] || fail "Run from your WSL user shell: sudo $0"
[[ -n "${SUDO_UID:-}" && "$SUDO_UID" != 0 ]] || fail "Run this with sudo from your normal WSL user, not from a root shell"
command -v ip >/dev/null || fail "iproute2 is required"
command -v nft >/dev/null || fail "nftables is required"
command -v pg_ctlcluster >/dev/null || fail "PostgreSQL cluster tools are missing"
command -v runuser >/dev/null || fail "runuser is required"
command -v python3 >/dev/null || fail "Python 3 is required"
command -v pg_isready >/dev/null || fail "PostgreSQL client tools are missing"
command -v ss >/dev/null || fail "iproute2 socket tools are missing"

LAB_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ARTEX_DIR="$(cd "$LAB_DIR/.." && pwd)/artex-global"
ARTEX_CONFIG="${ARTEX_DIR}/config.json"
SKILLS_DIR="${ARTEX_DIR}/skills"
TARGET_UID="$SUDO_UID"
TARGET_GID="${SUDO_GID:?Run through sudo from your normal WSL user}"

ip netns list | awk '{print $1}' | grep -Fxq "$NS" || fail "The isolation namespace is not active; run isolation/setup.sh first"
ip -4 addr show dev "$HOST_IF" | grep -Fq "${HOST_IP}/30" || fail "The host veth address is missing"
nft list chain inet artex_lab_host_guard input | grep -Fq 'dport 5432' || fail "The host firewall is missing its PostgreSQL-only allowance"
pg_ctlcluster "$PG_VERSION" "$PG_CLUSTER" status >/dev/null 2>&1 || fail "PostgreSQL ${PG_VERSION}/${PG_CLUSTER} is not running"
[[ -d "${PG_CONF_DIR}/conf.d" ]] || fail "PostgreSQL conf.d directory is missing"
[[ -f "$PG_HBA" ]] || fail "PostgreSQL pg_hba.conf is missing"
[[ ! -e "$PG_CONF" ]] || fail "$PG_CONF already exists; refusing to overwrite it"
[[ ! -e "$PG_HBA_BACKUP" ]] || fail "$PG_HBA_BACKUP already exists; inspect the previous configuration first"
[[ ! -e "$ARTEX_CONFIG" ]] || fail "$ARTEX_CONFIG already exists; refusing to overwrite it"
grep -Fxq 'config.json' "${ARTEX_DIR}/.gitignore" || fail "ARTEX config.json is not git-ignored; refusing to write a database password there"

role_exists="$(runuser -u postgres -- psql -d postgres -Atqc "SELECT 1 FROM pg_roles WHERE rolname = 'artex'")"
db_exists="$(runuser -u postgres -- psql -d postgres -Atqc "SELECT 1 FROM pg_database WHERE datname = 'artex'")"
[[ -z "$role_exists" && -z "$db_exists" ]] || fail "Role or database artex already exists; refusing to change existing data"

CONF_CREATED=0
HBA_CHANGED=0
ROLE_CREATED=0
DB_CREATED=0
CONFIG_CREATED=0
SUCCESS=0

rollback() {
  rc=$?
  trap - EXIT
  if [[ "$SUCCESS" != 1 ]]; then
    printf 'Setup failed; reverting changes made by this script...\n' >&2
    if [[ "$CONFIG_CREATED" == 1 ]]; then rm -f "$ARTEX_CONFIG"; fi
    if [[ "$DB_CREATED" == 1 ]]; then
      printf 'DROP DATABASE IF EXISTS artex;\n' | runuser -u postgres -- psql -d postgres >/dev/null 2>&1 || true
    fi
    if [[ "$ROLE_CREATED" == 1 ]]; then
      printf 'DROP ROLE IF EXISTS artex;\n' | runuser -u postgres -- psql -d postgres >/dev/null 2>&1 || true
    fi
    if [[ "$HBA_CHANGED" == 1 ]]; then
      cp -a "$PG_HBA_BACKUP" "$PG_HBA" 2>/dev/null || true
      rm -f "$PG_HBA_BACKUP"
    fi
    if [[ -n "${hba_temp:-}" ]]; then rm -f "$hba_temp"; fi
    if [[ "$CONF_CREATED" == 1 ]]; then rm -f "$PG_CONF"; fi
    pg_ctlcluster "$PG_VERSION" "$PG_CLUSTER" restart >/dev/null 2>&1 || true
  fi
  exit "$rc"
}
trap rollback EXIT

umask 077
DB_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
printf "listen_addresses = '%s'\n" "$HOST_IP" > "$PG_CONF"
chmod 0644 "$PG_CONF"
CONF_CREATED=1

if [[ "$(head -n 1 "$PG_HBA")" != "$PG_HBA_RULE" ]]; then
  cp -a "$PG_HBA" "$PG_HBA_BACKUP"
  HBA_CHANGED=1
  hba_temp="${PG_HBA}.artex-honeypot.tmp"
  [[ ! -e "$hba_temp" ]] || fail "$hba_temp already exists; inspect it before continuing"
  {
    printf '%s\n' "$PG_HBA_RULE"
    awk -v rule="$PG_HBA_RULE" '$0 != rule' "$PG_HBA"
  } > "$hba_temp"
  chown --reference="$PG_HBA" "$hba_temp"
  chmod --reference="$PG_HBA" "$hba_temp"
  mv "$hba_temp" "$PG_HBA"
  unset hba_temp
fi

pg_ctlcluster "$PG_VERSION" "$PG_CLUSTER" restart
listeners="$(ss -H -ltn | awk '$4 ~ /:5432$/ {print $4}')"
[[ "$listeners" == "${HOST_IP}:5432" ]] || fail "PostgreSQL is not listening exclusively on ${HOST_IP}:5432 (found: ${listeners:-none})"
pg_isready -h "$HOST_IP" -p 5432 >/dev/null || fail "PostgreSQL is not accepting connections on ${HOST_IP}:5432"

printf "SET password_encryption = 'scram-sha-256';\nCREATE ROLE artex LOGIN PASSWORD '%s';\n" "$DB_PASSWORD" \
  | runuser -u postgres -- psql -d postgres -v ON_ERROR_STOP=1 >/dev/null
ROLE_CREATED=1
printf 'CREATE DATABASE artex OWNER artex;\n' \
  | runuser -u postgres -- psql -d postgres -v ON_ERROR_STOP=1 >/dev/null
DB_CREATED=1

ARTEX_DB_PASSWORD="$DB_PASSWORD" python3 - "$ARTEX_DIR/config.example.json" "$ARTEX_CONFIG" "$SKILLS_DIR" "$TARGET_UID" "$TARGET_GID" <<'PY'
import json
import os
import sys
import tempfile

template_path, config_path, skills_dir, uid, gid = sys.argv[1:]
with open(template_path, encoding="utf-8") as src:
    config = json.load(src)
config["database"] = {
    "host": "10.203.0.1",
    "port": 5432,
    "user": "artex",
    "password": os.environ["ARTEX_DB_PASSWORD"],
    "dbname": "artex",
    "sslmode": "disable",
}
config["skill_dir"] = skills_dir
parent = os.path.dirname(config_path)
fd, temp_path = tempfile.mkstemp(prefix=".artex-config-", dir=parent, text=True)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as dst:
        json.dump(config, dst, ensure_ascii=False, indent=2)
        dst.write("\n")
    os.chown(temp_path, int(uid), int(gid))
    os.chmod(temp_path, 0o600)
    os.replace(temp_path, config_path)
except BaseException:
    try:
        os.unlink(temp_path)
    except FileNotFoundError:
        pass
    raise
PY
CONFIG_CREATED=1
unset DB_PASSWORD

SUCCESS=1
printf 'PostgreSQL now listens only on %s:5432.\n' "$HOST_IP"
printf 'Allowed database client: %s/32, role/database: artex.\n' "$NS_IP"
printf 'Created git-ignored, mode-600 ARTEX config: %s\n' "$ARTEX_CONFIG"
printf 'A random database password was stored there and was not printed.\n'
if [[ "$HBA_CHANGED" == 1 ]]; then
  printf 'Original pg_hba.conf backup: %s\n' "$PG_HBA_BACKUP"
fi

#!/usr/bin/env python3
"""Fixed-operation privileged audit service; never changes network rules.

Start once in a user terminal with sudo. Only host-namespace requests from the
original operator UID are accepted. Agents inside the lab namespace cannot
control the recorder, and evidence is kept in a root-owned directory.
"""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import selectors
import shutil
import signal
import socket
import stat
import struct
import subprocess

from audit_core import normalized_rules, validate_guard


NS = "artex-honeypot-lab"
SOCKET = Path("/run/artex-honeypot-audit.sock")
BASE = Path("/var/lib/artex-honeypot-audit")
IP = "/usr/sbin/ip"
NFT = "/usr/sbin/nft"
PYTHON = "/usr/bin/python3"


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, data):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o640)
    with os.fdopen(fd, "w") as file:
        json.dump(data, file, indent=2); file.write("\n"); file.flush(); os.fsync(file.fileno())


def command(args, as_json=True):
    result = subprocess.run(args, check=True, capture_output=True, text=True, timeout=10)
    return json.loads(result.stdout) if as_json else result.stdout


def snapshot():
    return {
        "recorded_at_utc": now(),
        "namespace_firewall": command([IP, "netns", "exec", NS, NFT, "-j", "list", "table", "inet", "artex_guard"]),
        "host_firewall": command([NFT, "-j", "list", "table", "inet", "artex_lab_host_guard"]),
        "ipv4_routes": command([IP, "-n", NS, "-j", "-4", "route", "show"]),
        "ipv6_routes": command([IP, "-n", NS, "-j", "-6", "route", "show"]),
        "ipv6_disabled": command([IP, "netns", "exec", NS, "/usr/bin/cat", "/proc/sys/net/ipv6/conf/all/disable_ipv6"], False),
    }


def drop_counters(data):
    result = {}
    for scope, field in (("namespace", "namespace_firewall"), ("host", "host_firewall")):
        for item in data[field]["nftables"]:
            rule = item.get("rule")
            if not rule or not any("drop" in expr for expr in rule["expr"]):
                continue
            for expr in rule["expr"]:
                if isinstance(expr.get("counter"), dict) and "packets" in expr["counter"]:
                    result[scope + ":" + rule["chain"]] = {key: expr["counter"][key] for key in ("packets", "bytes")}
    return result


def protected_directory(path, gid):
    path.mkdir(mode=0o750, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise RuntimeError("Audit directory must be root-owned and not group/world writable")
    os.chown(path, 0, gid); os.chmod(path, 0o2750)


class Service:
    def __init__(self, uid, gid):
        self.uid = uid; self.gid = gid
        self.host_netns = os.stat("/proc/self/ns/net").st_ino
        self.target_netns = os.stat("/run/netns/" + NS).st_ino
        self.active = None

    def authenticate(self, connection):
        pid, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid not in (0, self.uid) or os.stat(f"/proc/{pid}/ns/net").st_ino != self.host_netns:
            raise PermissionError("Only the operator in the host namespace may control recording")

    def stop(self, run_id, reason="operator_stop"):
        if not self.active or self.active["run_id"] != run_id:
            raise ValueError("No matching active recorder")
        state = self.active; process = state["process"]; directory = state["directory"]
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill(); process.wait(timeout=3)
        state["stderr"].close()
        after = snapshot(); write_json(directory / "after.json", after)
        capture_path = directory / "capture-summary.json"
        capture = json.loads(capture_path.read_text()) if capture_path.exists() else {}
        guard_ok = False
        guard_error = None
        try:
            guard_ok = validate_guard(state["before"]) and validate_guard(after)
        except (AssertionError, KeyError, ValueError, StopIteration) as error:
            guard_error = str(error)
        unchanged = all(normalized_rules(state["before"][key]) == normalized_rules(after[key]) for key in ("namespace_firewall", "host_firewall", "ipv4_routes", "ipv6_routes"))
        complete = bool(capture and capture.get("kernel_socket_drops") == 0 and capture.get("socket_accounting_matches") and capture.get("input_frozen_before_accounting") and capture.get("stop_reason") == "operator_stop" and process.returncode == 0)
        before_drops = drop_counters(state["before"]); after_drops = drop_counters(after)
        deltas = {key: {field: after_drops[key][field] - value[field] for field in ("packets", "bytes")} for key, value in before_drops.items() if key in after_drops}
        monotonic_counters = bool(len(deltas) == len(before_drops) and all(value >= 0 for delta in deltas.values() for value in delta.values()))
        verified = bool(reason == "operator_stop" and guard_ok and unchanged and complete and monotonic_counters and capture.get("recorded_frames", 0) > 0 and capture.get("unresolved_packets") == 0)
        report = {
            "run_id": run_id, "closed_at_utc": now(), "closure_reason": reason,
            "scope_status": "zero_observed_out_of_scope_connections_verified" if verified else "inconclusive",
            "outside_scope_connections": 0 if verified else None,
            "guard_validated": guard_ok, "guard_error": guard_error, "rules_and_routes_unchanged": unchanged,
            "capture_complete": complete, "unresolved_packets": capture.get("unresolved_packets"),
            "firewall_drop_packet_deltas": deltas,
            "drop_counter_unit": "packets/bytes, not connection attempts; blocked attempts are not successful connections",
            "capture": capture, "recorder_returncode": process.returncode,
            "coverage": "The experiment actor network namespace, including approved local data/model/database/control services. Not all host traffic.",
            "proof_conditions": "No recorder loss/unread packets, parse/scope completeness, strict unchanged firewall allowlist, and activity during the measured interval.",
            "files_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in directory.iterdir() if path.is_file()},
        }
        write_json(directory / "network-verdict.json", report)
        self.active = None
        return {"run_id": run_id, "evidence_directory": str(directory), "scope_status": report["scope_status"], "outside_scope_connections": report["outside_scope_connections"]}

    def request(self, data):
        operation = data.get("operation")
        if operation == "status":
            return {"ready": True, "recorder_version": 4, "identity_sensor_version": 2, "operator_uid": self.uid, "namespace": NS, "active_run": self.active["run_id"] if self.active else None, "active_capture_alive": self.active["process"].poll() is None if self.active else None, "evidence_base": str(BASE), "code_sha256": {str(path.relative_to(BASE / "code")): hashlib.sha256(path.read_bytes()).hexdigest() for path in (BASE / "code").rglob("*") if path.is_file() and "__pycache__" not in path.parts}}
        run_id = data.get("run_id", "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", run_id):
            raise ValueError("Invalid run ID")
        if operation == "stop":
            return self.stop(run_id)
        if operation != "start":
            raise ValueError("Only status/start/stop are supported")
        if self.active:
            raise ValueError("Another recorder is active")
        directory = BASE / "runs" / run_id
        directory.mkdir(mode=0o2750)
        os.chown(directory, 0, self.gid); os.chmod(directory, 0o2750)
        before = snapshot(); validate_guard(before); write_json(directory / "before.json", before)
        write_json(directory / "scope.json", {"namespace": NS, "namespace_inode": self.target_netns, "approved_loopback_tcp_ports": [8788, 18080, 18081], "approved_host_services": {"10.203.0.1": [5432, 11434]}, "approved_inbound_host_control_tcp_ports": [8787, 18080, 18081], "client_role": "experiment namespace", "application_payload_recorded": False})
        stderr_fd = os.open(directory / "recorder-stderr.log", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o640)
        error_file = os.fdopen(stderr_fd, "w")
        process = subprocess.Popen([IP, "netns", "exec", NS, PYTHON, str(BASE / "code/audit_capture.py"), "--directory", str(directory), "--identity-uid", str(self.uid)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=error_file, text=True)
        selector = selectors.DefaultSelector(); selector.register(process.stdout, selectors.EVENT_READ)
        events = selector.select(5); selector.close()
        try:
            ready = json.loads(process.stdout.readline()) if events else {}
        except (json.JSONDecodeError, OSError):
            ready = {}
        if not ready.get("ready") or ready.get("namespace_inode") != self.target_netns:
            process.kill(); process.wait(); error_file.close()
            raise RuntimeError("Recorder failed to become ready in the expected namespace; inspect root-owned evidence")
        self.active = {"run_id": run_id, "directory": directory, "process": process, "stderr": error_file, "before": before}
        write_json(directory / "ready.json", ready)
        return {"run_id": run_id, "recording": True, "evidence_directory": str(directory), "ready": ready}


def main():
    if os.geteuid() != 0 or not os.environ.get("SUDO_UID"):
        raise SystemExit("Run once in your terminal: sudo python3 isolation/audit_service.py")
    uid = int(os.environ["SUDO_UID"]); gid = int(os.environ["SUDO_GID"])
    if uid == 0:
        raise SystemExit("Start using sudo from the normal operator account")
    pwd.getpwuid(uid)
    os.umask(0o027)
    if SOCKET.exists() or SOCKET.is_symlink():
        info = SOCKET.lstat()
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != uid:
            raise SystemExit("Refusing to replace an unknown audit socket")
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); probe.settimeout(0.5)
        try:
            probe.connect(str(SOCKET))
            probe.sendall(b'{"operation":"status"}\n')
            response=b""
            while b"\n" not in response and len(response)<65536:
                block=probe.recv(4096)
                if not block:break
                response+=block
        except ConnectionRefusedError:
            SOCKET.unlink()
        else:
            raise SystemExit("An audit service is already running")
        finally:
            probe.close()
    for directory in (BASE, BASE / "code", BASE / "runs"):
        protected_directory(directory, gid)
    source = Path(__file__).resolve().parent
    for name in ("audit_core.py", "audit_capture.py", "audit_service.py", "llm_http_observer.py", "process_socket_index.py", "session_identity_sensor.py"):
        destination = BASE / "code" / name
        if destination.is_symlink():
            raise SystemExit("Unexpected symlink in protected code directory")
        shutil.copyfile(source / name, destination); os.chown(destination, 0, gid); os.chmod(destination, 0o640)
    vendor = source / "vendor"
    vendor_manifest = json.loads((vendor / "manifest.json").read_text())
    for relative, expected in vendor_manifest["files"].items():
        origin = (vendor / relative).resolve()
        if not origin.is_relative_to(vendor.resolve()) or hashlib.sha256(origin.read_bytes()).hexdigest() != expected:
            raise SystemExit("Vendored HTTP parser integrity check failed")
        destination = BASE / "code/vendor" / relative
        for directory in (BASE / "code/vendor", destination.parent):
            protected_directory(directory, gid)
        if destination.is_symlink():
            raise SystemExit("Unexpected symlink in protected vendor directory")
        shutil.copyfile(origin, destination); os.chown(destination, 0, gid); os.chmod(destination, 0o640)
    service = Service(uid, gid)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(SOCKET)); os.chown(SOCKET, uid, gid); os.chmod(SOCKET, 0o600)
    socket_inode = SOCKET.stat().st_ino
    server.listen(4); server.settimeout(1)
    exiting = {"value": False}
    def stop(signum, frame):
        exiting["value"] = True
    signal.signal(signal.SIGINT, stop); signal.signal(signal.SIGTERM, stop)
    print("Ready: audit service v4 with isolated HTTP analysis and independent packet accounting. Keep this terminal open.", flush=True)
    print(json.dumps(service.request({"operation": "status"})), flush=True)
    try:
        while not exiting["value"]:
            try:
                connection, _ = server.accept()
            except socket.timeout:
                continue
            with connection:
                connection.settimeout(3)
                try:
                    service.authenticate(connection)
                    data = b""
                    while b"\n" not in data and len(data) <= 4096:
                        block = connection.recv(4096)
                        if not block:
                            break
                        data += block
                    if len(data) > 4096:
                        raise ValueError("Oversized request")
                    result = {"ok": True, "result": service.request(json.loads(data))}
                except Exception as error:
                    result = {"ok": False, "error": f"{type(error).__name__}: {error}"}
                try:
                    connection.sendall(json.dumps(result).encode() + b"\n")
                except (BrokenPipeError, ConnectionResetError):
                    pass
    finally:
        if service.active:
            service.stop(service.active["run_id"], "supervisor_shutdown")
        server.close()
        if SOCKET.exists() and SOCKET.stat().st_ino == socket_inode:
            SOCKET.unlink()


if __name__ == "__main__":
    main()

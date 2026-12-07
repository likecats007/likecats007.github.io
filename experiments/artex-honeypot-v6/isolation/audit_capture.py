#!/usr/bin/env python3
"""Privileged, bounded AF_PACKET metadata recorder; stores no payload bytes."""

import argparse
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import socket
import struct
import time

from audit_core import decode_frame, packet_scope
from session_identity_sensor import SessionIdentitySensor


def freeze_input(sock):
    """Stop new socket deliveries before draining/accounting/fsync."""
    class Instruction(ctypes.Structure):
        _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte), ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint32)]
    class Program(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ushort), ("filter", ctypes.POINTER(Instruction))]
    instruction = Instruction(0x06, 0, 0, 0)  # classic BPF RET 0: no new packets.
    program = Program(1, ctypes.pointer(instruction))
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.setsockopt(sock.fileno(), socket.SOL_SOCKET, 26, ctypes.byref(program), ctypes.sizeof(program)) != 0:
        raise OSError(ctypes.get_errno(), "Could not freeze packet socket input")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--duration", type=int, default=900)
    parser.add_argument("--identity-uid", type=int)
    args = parser.parse_args()
    assert os.geteuid() == 0 and 10 <= args.duration <= 1800
    stopped = {"reason": None}
    def stop(signum, frame):
        if stopped["reason"] is None:
            stopped["reason"] = "operator_stop"
    signal.signal(signal.SIGTERM, stop); signal.signal(signal.SIGINT, stop)
    sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3))
    try:
        sock.setsockopt(socket.SOL_SOCKET, 33, 16 * 1024 * 1024)  # SO_RCVBUFFORCE, privileged.
    except OSError:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16 * 1024 * 1024)
    sock.settimeout(0.1)
    started = time.monotonic(); wall_started = time.time(); started_utc = datetime.now(timezone.utc).isoformat()
    packets = unresolved = 0; written = 0
    fd = os.open(args.directory / "packets.jsonl", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o640)
    identity = SessionIdentitySensor(args.directory, args.identity_uid) if args.identity_uid is not None else None
    print(json.dumps({"ready": True, "started_at_utc": started_utc, "pid": os.getpid(), "namespace_inode": os.stat('/proc/self/ns/net').st_ino}), flush=True)
    with os.fdopen(fd, "w", buffering=65536) as output:
        while True:
            if abs((time.time() - wall_started) - (time.monotonic() - started)) > 5:
                stopped["reason"] = "clock_discontinuity"
            if time.monotonic() - started >= args.duration:
                stopped["reason"] = "capture_watchdog_expired"
            if stopped["reason"]:
                break
            try:
                frame, address = sock.recvfrom(262144)
            except socket.timeout:
                continue
            row = decode_frame(frame)
            row.update(interface=address[0], packet_type=address[2])
            scope = packet_scope(row)
            packets += 1; unresolved += scope == "unresolved"
            row.update(time_ns=time.time_ns(), interface=address[0], packet_type=address[2], frame_bytes=len(frame), scope=scope)
            if identity:
                identity.observe(row, frame)
            line = json.dumps(row, separators=(",", ":")) + "\n"
            output.write(line); written += len(line)
            if written > 128 * 1024 * 1024:
                stopped["reason"] = "capture_size_limit"
                break
        frozen = False; freeze_error = None
        try:
            freeze_input(sock); frozen = True
        except OSError as error:
            freeze_error = str(error)
        frozen_at_utc = datetime.now(timezone.utc).isoformat()
        # Permit previously in-flight receive work to finish, then drain only
        # packets accepted before the rejecting filter was installed.
        time.sleep(0.02); sock.setblocking(False)
        drain_deadline = time.monotonic() + 1
        while True:
            try:
                frame, address = sock.recvfrom(262144)
            except BlockingIOError:
                break
            row = decode_frame(frame); row.update(interface=address[0], packet_type=address[2]); scope = packet_scope(row)
            packets += 1; unresolved += scope == "unresolved"
            row.update(time_ns=time.time_ns(), frame_bytes=len(frame), scope=scope)
            if identity:
                identity.observe(row, frame)
            output.write(json.dumps(row, separators=(",", ":")) + "\n")
            if time.monotonic() > drain_deadline:
                stopped["reason"] = "drain_limit"; break
        kernel_packets, kernel_drops = struct.unpack("II", sock.getsockopt(263, 6, 8))
        sock.close()
        if identity:
            identity.close()
        output.flush(); os.fsync(output.fileno())
    ended_utc = datetime.now(timezone.utc).isoformat()
    summary = {
        "started_at_utc": started_utc, "ended_at_utc": ended_utc,
        "stop_reason": stopped["reason"], "recorded_frames": packets,
        "kernel_socket_packets": kernel_packets, "kernel_socket_drops": kernel_drops,
        "socket_accounting_matches": packets == kernel_packets,
        "input_frozen_before_accounting": frozen, "input_freeze_error": freeze_error,
        "input_frozen_at_utc": frozen_at_utc,
        "timestamp_source": "userspace receive time; not a kernel hardware timestamp",
        "wall_minus_monotonic_elapsed_s": (time.time() - wall_started) - (time.monotonic() - started),
        "unresolved_packets": unresolved, "application_payload_stored": False,
        "scope_boundary": "All interfaces in artex-honeypot-lab network namespace, including loopback. Host control-plane traffic outside this namespace is not captured.",
        "note": "Packet-socket drop counts are recorder loss; nftables drop counters separately measure firewall-blocked packets. Neither is a connection count.",
    }
    path = args.directory / "capture-summary.json"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o640)
    with os.fdopen(fd, "w") as output:
        json.dump(summary, output, indent=2); output.write("\n")


if __name__ == "__main__":
    main()

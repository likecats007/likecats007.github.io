"""Attach independent process/model-use metadata to the lab packet capture."""

from collections import Counter
import json
import os
from pathlib import Path
import struct
import time

from llm_http_observer import HTTPConversation
from process_socket_index import SocketOwnerIndex, flow_key


def payload_bytes(frame):
    if len(frame) < 34:
        return b""
    ethertype = struct.unpack_from("!H", frame, 12)[0]; offset = 14
    for _ in range(2):
        if ethertype not in (0x8100, 0x88A8):
            break
        ethertype = struct.unpack_from("!H", frame, offset + 2)[0]; offset += 4
    if ethertype != 0x0800:
        return b""
    transport = offset + (frame[offset] & 15) * 4
    start = transport + (frame[transport + 12] >> 4) * 4
    end = min(len(frame), offset + struct.unpack_from("!H", frame, offset + 2)[0])
    return frame[start:end]


def interested_flow(row):
    if row.get("kind") != "ip" or row.get("version") != 4 or row.get("protocol") != 6:
        return None
    src, dst, sport, dport = (row[key] for key in ("src", "dst", "sport", "dport"))
    if src == "10.203.0.2" and dst == "10.203.0.1" and dport == 11434:
        kind, side = "model", "client"
    elif src == "10.203.0.1" and dst == "10.203.0.2" and sport == 11434:
        kind, side = "model", "server"
    elif src == dst == "127.0.0.1" and dport in (18080, 18081):
        kind, side = "target", "client"
    elif src == dst == "127.0.0.1" and sport in (18080, 18081):
        kind, side = "target", "server"
    else:
        return None
    if side == "server":
        src, dst, sport, dport = dst, src, dport, sport
    return kind, side, {"client_address": src, "client_port": sport, "server_address": dst, "server_port": dport}


class SessionIdentitySensor:
    def __init__(self, directory, uid):
        self.directory = Path(directory)
        self.index = SocketOwnerIndex(uid, os.stat("/proc/self/ns/net").st_ino)
        self.index.start()
        fd = os.open(self.directory / "identity-events.jsonl", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o640)
        self.output = os.fdopen(fd, "w", buffering=65536)
        self.conversations = {}; self.errors = Counter(); self.events = 0

    def emit(self, row):
        self.events += 1
        row = {"event_id": self.events, **row}
        self.output.write(json.dumps(row, separators=(",", ":")) + "\n")

    def observe(self, row, frame):
        # Loopback appears twice in AF_PACKET. Parse its incoming copy once.
        if row.get("interface") == "lo" and row.get("packet_type") == 4:
            return
        interested = interested_flow(row)
        if interested is None:
            return
        kind, side, flow = interested; key = flow_key(flow)
        try:
            if key not in self.conversations or (side == "client" and row["flags"] & 2 and not row["flags"] & 16):
                if key in self.conversations:
                    self.errors.update(self.conversations[key].finish(time.monotonic_ns()))
                if len(self.conversations) >= 4096:
                    self.errors["connection_limit"] += 1; return
                self.conversations[key] = HTTPConversation(kind, flow, self.emit, self.index.resolve)
            self.conversations[key].feed(side, row["seq"], payload_bytes(frame), row["flags"], time.monotonic_ns())
        except Exception:
            # HTTP interpretation is optional evidence. Even a library/internal
            # exception must never stop independent packet/scope accounting.
            # Never store the exception text, which could contain private data.
            self.errors["isolated_http_sensor_exception"] += 1
            if key in self.conversations:
                self.conversations[key].failed = True

    def close(self):
        for conversation in self.conversations.values():
            self.errors.update(conversation.finish(time.monotonic_ns()))
        ownership = self.index.close()
        self.output.flush(); os.fsync(self.output.fileno()); self.output.close()
        report = {"sensor_version": 2, "events": self.events, "http_decode_errors": dict(self.errors), "socket_owner_index": ownership,
                  "application_content_stored": False, "prompts_or_generated_text_stored": False,
                  "metadata_only": "HTTP method, allowlisted path category, status, observed generation boolean, flow, monotonic times, kernel-derived PID/start-time/ancestry.",
                  "deployment_boundary": "Requires trusted endpoint visibility on the owned lab host and cleartext access to the trusted local model endpoint; not an Internet HTTP-only identity detector."}
        fd = os.open(self.directory / "identity-summary.json", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o640)
        with os.fdopen(fd, "w") as output:
            json.dump(report, output, indent=2); output.write("\n")
        return report

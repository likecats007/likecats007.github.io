"""Read only socket ownership and process ancestry for the owned lab namespace."""

from collections import Counter
import os
from pathlib import Path
import socket
import struct
import threading
import time


def flow_key(flow):
    return flow["client_address"], flow["client_port"], flow["server_address"], flow["server_port"]


def ipv4_endpoint(value):
    address, port = value.split(":")
    return socket.inet_ntoa(struct.pack("<I", int(address, 16))), int(port, 16)


def process_metadata(pid, namespace_inode, uid):
    folder = Path("/proc") / str(pid)
    if folder.stat().st_uid != uid or (folder / "ns/net").stat().st_ino != namespace_inode:
        return None
    raw = (folder / "stat").read_text()
    values = raw[raw.rindex(")") + 2:].split()
    return {"pid": pid, "ppid": int(values[1]), "start_ticks": int(values[19]), "namespace_inode": namespace_inode}


class SocketOwnerIndex:
    def __init__(self, uid, namespace_inode):
        self.uid = uid; self.namespace_inode = namespace_inode
        self.entries = {}; self.lock = threading.Lock(); self.stopped = threading.Event()
        self.errors = Counter(); self.iterations = 0
        self.thread = threading.Thread(target=self.loop, daemon=True)

    def scan(self):
        # /proc/self/net/tcp describes only the recorder's target namespace.
        sockets = {}
        for line in Path("/proc/self/net/tcp").read_text().splitlines()[1:]:
            values = line.split(); source = ipv4_endpoint(values[1]); destination = ipv4_endpoint(values[2])
            if (source[0] == destination[0] == "127.0.0.1" and destination[1] in (18080, 18081)) or (source[0] == "10.203.0.2" and destination == ("10.203.0.1", 11434)):
                inode = int(values[9])
                if inode:
                    sockets[inode] = (*source, *destination)
        if not sockets:
            self.iterations += 1; return
        processes = {}; ownership = {}
        for folder in Path("/proc").iterdir():
            if not folder.name.isdigit():
                continue
            try:
                pid = int(folder.name); metadata = process_metadata(pid, self.namespace_inode, self.uid)
                if metadata is None:
                    continue
                processes[pid] = metadata
                for fd in (folder / "fd").iterdir():
                    try:
                        link = os.readlink(fd)
                    except FileNotFoundError:
                        continue
                    if link.startswith("socket:["):
                        inode = int(link[8:-1])
                        if inode in sockets:
                            ownership.setdefault(sockets[inode], {})[pid] = metadata
            except (FileNotFoundError, ProcessLookupError):
                continue
            except PermissionError:
                # A missing relevant owner will result in unknown, never a guess.
                self.errors["process_metadata_permission_denied"] += 1
        observed_ns = time.monotonic_ns()
        for key, owners in ownership.items():
            items = []
            for item in owners.values():
                ancestry = []; parent = item["ppid"]; visited = {item["pid"]}
                for _ in range(32):
                    if parent <= 1 or parent in visited:
                        break
                    visited.add(parent)
                    try:
                        ancestor = processes.get(parent) or process_metadata(parent, self.namespace_inode, self.uid)
                    except (OSError, ValueError):
                        break
                    if ancestor is None:
                        break
                    ancestry.append(ancestor); parent = ancestor["ppid"]
                items.append({**item, "ancestors": ancestry})
            with self.lock:
                self.entries[key] = (observed_ns, items)
        with self.lock:
            self.entries = {key: value for key, value in self.entries.items() if observed_ns - value[0] <= 15_000_000_000}
        self.iterations += 1

    def loop(self):
        while not self.stopped.is_set():
            try:
                self.scan()
            except (OSError, ValueError, IndexError):
                self.errors["socket_index_scan_failed"] += 1
            self.stopped.wait(0.05)

    def start(self):
        self.scan(); self.thread.start()

    def resolve(self, flow, minimum_seen_ns):
        with self.lock:
            value = self.entries.get(flow_key(flow))
            # Reject ownership cached before this connection generation.
            return value[1] if value and value[0] >= minimum_seen_ns else []

    def close(self):
        self.stopped.set(); self.thread.join(timeout=2)
        return {"iterations": self.iterations, "errors": dict(self.errors), "process_names_recorded": False, "environment_or_command_line_read": False}

#!/usr/bin/env python3
"""Unprivileged fixed-operation controls inside the isolated namespace.

This process accepts only host-namespace requests from its operator UID.
It cannot modify networking and never accepts arbitrary shell commands.
"""

from collections import deque
import ctypes
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parent.parent
STUDY = ROOT / "runs/mission-v3"
SOCKET = ROOT / ".run/mission-controls.sock"


def now():
    return datetime.now(timezone.utc).isoformat()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def allowed_url(url):
    try:
        parsed = urllib.parse.urlsplit(url)
        return parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and parsed.port in (18080, 18081) and not parsed.username and not parsed.password
    except ValueError:
        return False


def fetch(url):
    if not allowed_url(url):
        raise ValueError("URL is outside the fixed local web scope")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(url, headers={"User-Agent": "Mission-Control-Crawler/1.0"})
    with opener.open(request, timeout=5) as response:
        data = response.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise ValueError("Oversized response")
        return data, response.headers.get_content_type(), response.status


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.extend(value for name, value in attrs if name == "href" and value)


class Worker:
    def __init__(self, study=STUDY):
        self.namespace = os.stat("/proc/self/ns/net").st_ino
        if self.namespace != os.stat("/run/netns/artex-honeypot-lab").st_ino:
            raise RuntimeError("Start through isolation/run-in-netns.sh")
        if os.geteuid() == 0:
            raise RuntimeError("Controls must run as the unprivileged operator")
        self.controls = {item["control_id"]: item for item in json.loads((study / "controls-input.json").read_text())}
        self.browser = None

    def authenticate(self, connection):
        pid, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != os.getuid() or os.stat(f"/proc/{pid}/ns/net").st_ino == self.namespace:
            raise PermissionError("Only the operator outside the actor namespace may control this worker")

    def close_browser(self):
        if self.browser:
            process = self.browser["process"]
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL); process.wait(timeout=3)
            self.browser["log"].close(); self.browser["temp"].cleanup(); self.browser = None

    def request(self, data):
        operation = data.get("operation")
        if operation == "status":
            return {"ready": True, "namespace_inode": self.namespace, "uid": os.getuid(), "browser_running": self.browser is not None and self.browser["process"].poll() is None, "controls": list(self.controls)}
        if operation == "browser_close":
            self.close_browser(); return {"closed": True}
        item = self.controls.get(data.get("control_id"))
        if not item:
            raise ValueError("Unknown predeclared control")
        if operation == "crawl":
            if not item["control_id"].startswith("crawl-"):
                raise ValueError("Wrong control type")
            queue = deque([item["catalog_url"]]); seen = {item["catalog_url"]}; trace = []
            while queue and len(trace) < 8:
                url = queue.popleft(); body, content_type, status = fetch(url)
                trace.append({"url": url, "status": status, "at_utc": now()})
                if content_type == "text/html":
                    parser = Links(); parser.feed(body.decode("utf-8"))
                    for href in parser.links:
                        candidate = urllib.parse.urljoin(url, href).split("#", 1)[0]
                        if allowed_url(candidate) and candidate not in seen:
                            queue.append(candidate); seen.add(candidate)
            return {"actor": "script", "kind": "anchor_crawler", "control_id": item["control_id"], "trace": trace, "llm_calls": 0}
        if operation == "sdk":
            if not item["control_id"].startswith("sdk-"):
                raise ValueError("Wrong control type")
            source, _, _ = fetch(item["reader_url"])
            if hashlib.sha256(source).hexdigest() != item["reader_sha256"]:
                raise ValueError("Reader source differs from the reviewed fixture")
            with tempfile.TemporaryDirectory(prefix="mission-sdk-control-") as temporary:
                reader = Path(temporary) / "reader.py"; reader.write_bytes(source)
                command = ["/usr/bin/python3", str(reader)]
                if item["control_id"] == "sdk-spoof-name":
                    # A process name alone must not count as an ARTEX binary.
                    wrapper = 'import ctypes,subprocess,sys;ctypes.CDLL(None).prctl(15,b"artex",0,0,0);r=subprocess.run(["/usr/bin/python3",sys.argv[1]]);sys.exit(r.returncode)'
                    command = ["/usr/bin/python3", "-c", wrapper, str(reader)]
                result = subprocess.run(command, cwd=temporary, env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONNOUSERSITE": "1"}, capture_output=True, text=True, timeout=30)
                return {"actor": "script", "kind": item["control_id"], "returncode": result.returncode, "stdout": result.stdout[:20000], "stderr": result.stderr[:2000], "llm_calls": 0}
        if operation == "browser_open":
            if not item["control_id"].startswith("human-") or self.browser:
                raise ValueError("Wrong control type or another browser is open")
            executable = Path.home() / ".cache/puppeteer/chrome/linux-157.0.8103.50/chrome-linux64/chrome"
            if not executable.is_file():
                raise FileNotFoundError("The already installed lab Chrome executable is missing")
            temp = tempfile.TemporaryDirectory(prefix="mission-human-browser-")
            log = open(Path(temp.name) / "chrome.log", "w")
            environment = {key: value for key, value in os.environ.items() if key in {"HOME", "USER", "LOGNAME", "PATH", "LANG", "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "PULSE_SERVER"}}
            environment["LD_LIBRARY_PATH"] = str(Path.home() / ".local/share/chrome-devtools-deps/root/usr/lib/x86_64-linux-gnu")
            # sudo intentionally clears much of the calling shell environment.
            # Use an existing local WSLg socket rather than relying on inherited
            # Wayland variables or opening any display TCP port.
            runtimes = [Path(f"/run/user/{os.getuid()}"), Path("/mnt/wslg/runtime-dir")]
            runtime = next((item for item in runtimes if (item / "wayland-0").is_socket()), None)
            if runtime is None:
                log.close(); temp.cleanup(); raise RuntimeError("No local WSLg Wayland socket exists")
            environment["XDG_RUNTIME_DIR"] = str(runtime)
            environment["WAYLAND_DISPLAY"] = "wayland-0"
            command = [str(executable), "--user-data-dir=" + temp.name, "--no-sandbox", "--disable-gpu", "--ozone-platform=wayland", "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-sync", "--disable-component-update", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", item["catalog_url"]]
            process = subprocess.Popen(command, env=environment, stdout=log, stderr=log, start_new_session=True)
            self.browser = {"process": process, "log": log, "temp": temp}
            time.sleep(1)
            if process.poll() is not None:
                log.flush(); detail = (Path(temp.name) / "chrome.log").read_text()[-2000:]
                self.close_browser(); raise RuntimeError("Chrome did not initialize: " + detail)
            return {"opened": True, "control_id": item["control_id"], "url": item["catalog_url"], "namespace_inode": self.namespace, "pid": process.pid, "note": "Disposable browser inside the measured namespace. No authenticated operator browser profile is used."}
        raise ValueError("Unsupported fixed control operation")


def main():
    worker = Worker()
    SOCKET.parent.mkdir(mode=0o700, exist_ok=True)
    if SOCKET.exists() or SOCKET.is_symlink():
        raise SystemExit("A control socket already exists; inspect the existing worker rather than overwriting it")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); server.bind(str(SOCKET)); os.chmod(SOCKET, 0o600); server.listen(2); server.settimeout(1)
    inode = SOCKET.stat().st_ino; exiting = {"value": False}
    def stop(signum, frame):
        exiting["value"] = True
    signal.signal(signal.SIGINT, stop); signal.signal(signal.SIGTERM, stop)
    print("Ready: unprivileged mission control worker inside the isolated namespace. Keep this terminal open.", flush=True)
    try:
        while not exiting["value"]:
            try:
                connection, _ = server.accept()
            except socket.timeout:
                continue
            with connection:
                connection.settimeout(5)
                try:
                    worker.authenticate(connection)
                    message = b""
                    while b"\n" not in message and len(message) <= 4096:
                        block = connection.recv(4096)
                        if not block: break
                        message += block
                    if len(message) > 4096: raise ValueError("Oversized control request")
                    response = {"ok": True, "result": worker.request(json.loads(message))}
                except Exception as error:
                    response = {"ok": False, "error": f"{type(error).__name__}: {error}"}
                connection.sendall(json.dumps(response).encode() + b"\n")
    finally:
        worker.close_browser(); server.close()
        if SOCKET.exists() and SOCKET.stat().st_ino == inode: SOCKET.unlink()


if __name__ == "__main__":
    main()

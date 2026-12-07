#!/usr/bin/env python3
"""Expose only the isolated ARTEX UI to this machine's loopback interface."""

from socket import SHUT_WR, create_connection
from socketserver import BaseRequestHandler, ThreadingTCPServer
from threading import Thread


TARGET_HOST = "10.203.0.2"
FORWARDS = {18080: 18080, 18081: 18081, 18787: 8787}


def relay(source, destination) -> None:
    try:
        while True:
            block = source.recv(65536)
            if not block:
                break
            destination.sendall(block)
    except OSError:
        pass
    finally:
        try:
            destination.shutdown(SHUT_WR)
        except OSError:
            pass


class ForwardHandler(BaseRequestHandler):
    def handle(self) -> None:
        target_port = FORWARDS[self.server.server_address[1]]
        try:
            upstream = create_connection((TARGET_HOST, target_port), timeout=5)
            upstream.settimeout(None)
        except OSError as error:
            print(f"UI forward connection failed: {error}", flush=True)
            return

        with upstream:
            client_to_app = Thread(target=relay, args=(self.request, upstream), daemon=True)
            app_to_client = Thread(target=relay, args=(upstream, self.request), daemon=True)
            client_to_app.start()
            app_to_client.start()
            client_to_app.join()
            app_to_client.join()


class LoopbackForwarder(ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    import threading

    servers = [LoopbackForwarder(("127.0.0.1", port), ForwardHandler) for port in FORWARDS]
    threads = [threading.Thread(target=server.serve_forever, daemon=True) for server in servers]
    for server, thread in zip(servers, threads):
        thread.start()
        target_port = FORWARDS[server.server_address[1]]
        print(f"http://127.0.0.1:{server.server_address[1]}/ -> {TARGET_HOST}:{target_port}", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print("Stopping local forwarders.", flush=True)
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()

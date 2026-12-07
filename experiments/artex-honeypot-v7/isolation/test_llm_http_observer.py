import copy
import json
import unittest

from llm_http_observer import HTTPConversation, TCPStream, classify_session


PREFIX = "/mission-v6/case-1234567890/gateway/"
FLOW = {"client_address": "10.203.0.2", "client_port": 41000, "server_address": "10.203.0.1", "server_port": 11434}
PARENT = {"pid": 100, "start_ticks": 500, "namespace_inode": 22, "ppid": 90, "ancestors": []}
CHILD = {"pid": 101, "start_ticks": 510, "namespace_inode": 22, "ppid": 100, "ancestors": [PARENT]}
OTHER = {"pid": 102, "start_ticks": 520, "namespace_inode": 22, "ppid": 90, "ancestors": []}


def target(owner=CHILD):
    return {"kind": "target", "route": PREFIX, "flow": {**FLOW, "server_port": 18081}, "request_mono_ns": 30, "owners": [owner], "sensor_errors": {}}


def generation(owner=PARENT):
    return {"kind": "model", "method": "POST", "route": "/v1/chat/completions", "status": 200, "generated_output_observed": True, "response_mono_ns": 20, "flow": FLOW, "owners": [owner], "sensor_errors": {}}


class ObserverTests(unittest.TestCase):
    def conversation(self, kind="model"):
        events = []
        conversation = HTTPConversation(kind, FLOW, events.append, lambda *_: [PARENT])
        return conversation, events

    def test_chunked_fragmented_generation_keeps_no_text(self):
        c, events = self.conversation()
        secret = b"PRIVATE-PROMPT-DO-NOT-STORE"
        request = b"POST /v1/chat/completions HTTP/1.1\r\nHost: local\r\nAuthorization: Bearer private-key\r\nContent-Length: " + str(len(secret)).encode() + b"\r\n\r\n" + secret
        c.feed("client", 100, request[:30], 16, 1)
        c.feed("client", 130, request[30:], 16, 2)
        line = b'data: {"choices":[{"delta":{"content":"PRIVATE-OUTPUT-DO-NOT-STORE"}}]}\n\n'
        body = hex(len(line))[2:].encode() + b"\r\n" + line + b"\r\n0\r\n\r\n"
        response = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n" + body
        c.feed("server", 300, response[:80], 16, 3)
        c.feed("server", 380, response[80:], 16, 4)
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0]["generated_output_observed"])
        saved = json.dumps(events)
        for forbidden in ("PRIVATE", "private-key", "Authorization", "content"):
            self.assertNotIn(forbidden, saved)

    def test_health_and_failed_inference_are_not_generation(self):
        for first_line, status in ((b"GET /api/tags", 200), (b"POST /v1/chat/completions", 400)):
            c, events = self.conversation()
            c.feed("client", 1, first_line + b" HTTP/1.1\r\nHost: local\r\nContent-Length: 0\r\n\r\n", 16, 1)
            c.feed("server", 1, f"HTTP/1.1 {status} OK\r\nContent-Length: 2\r\n\r\n".encode() + b"{}", 16, 2)
            self.assertFalse(events[0]["generated_output_observed"])

    def test_target_10_response_and_forged_query_are_not_identity(self):
        c, events = self.conversation("target")
        request = f"GET {PREFIX}?runtime=artex&binary_sha256=FORGED HTTP/1.1\r\nHost: local\r\n\r\n".encode()
        c.feed("client", 1, request, 16, 1)
        c.feed("server", 1, b"HTTP/1.0 200 OK\r\nContent-Length: 2\r\n\r\n{}", 16, 2)
        self.assertEqual(events[0]["route"], PREFIX)
        self.assertNotIn("FORGED", json.dumps(events))
        self.assertEqual(classify_session(events, PREFIX, True)["verdict"], "no_observed_local_llm_use")

    def test_pid_ancestry_links_actual_generation(self):
        self.assertEqual(classify_session([generation(), target()], PREFIX, True)["verdict"], "observed_local_llm_use")

    def test_same_ip_background_model_does_not_mark_sibling(self):
        self.assertEqual(classify_session([generation(OTHER), target()], PREFIX, True)["verdict"], "no_observed_local_llm_use")

    def test_incomplete_observation_or_missing_owner_abstains(self):
        self.assertEqual(classify_session([generation(), target()], PREFIX, False)["verdict"], "unknown")
        event = generation(); event["owners"] = []
        self.assertEqual(classify_session([event, target()], PREFIX, True)["verdict"], "unknown")

    def test_reused_pid_is_not_same_process(self):
        different = copy.deepcopy(PARENT); different["start_ticks"] += 1000
        self.assertEqual(classify_session([generation(different), target()], PREFIX, True)["verdict"], "no_observed_local_llm_use")

    def test_reordering_retransmission_and_wrap(self):
        stream = TCPStream(); stream.seed(100)
        self.assertEqual(stream.feed(103, b"def"), b"")
        self.assertEqual(stream.feed(100, b"abc"), b"abcdef")
        self.assertEqual(stream.feed(100, b"abcdef"), b"")
        stream = TCPStream(); stream.seed(0xFFFFFFFE)
        self.assertEqual(stream.feed(0xFFFFFFFE, b"ab"), b"ab")
        self.assertEqual(stream.feed(0, b"cd"), b"cd")


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Passive HTTP evidence. Retain endpoints/status/generation booleans, never text.

The trusted sensor observes the owned lab's cleartext local model service.
It does not establish identity from a browser header or client-supplied hash.
"""

from collections import Counter
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
import h11


MODEL_ROUTES = {b"/v1/chat/completions", b"/api/chat", b"/api/generate"}
TARGET_PREFIX = re.compile(rb"^/mission-v[6-9][0-9]*/case-[a-f0-9]{10}/(?:[a-zA-Z0-9_.-]+/)*[a-zA-Z0-9_.-]*(?:\?[^\r\n ]*)?$")


class ReassemblyError(ValueError):
    pass


class TCPStream:
    """Bounded sequence-aware reassembly; retransmits do not duplicate evidence."""

    def __init__(self):
        self.next_sequence = None
        self.pending = {}

    def seed(self, sequence):
        if self.next_sequence is None:
            self.next_sequence = sequence

    def feed(self, sequence, data):
        if not data:
            return b""
        if self.next_sequence is None:
            self.next_sequence = sequence
        # Unwrap the 32-bit wire sequence close to the next expected position.
        sequence = self.next_sequence + ((sequence - (self.next_sequence & 0xFFFFFFFF) + (1 << 31)) % (1 << 32) - (1 << 31))
        if sequence > self.next_sequence:
            previous = self.pending.get(sequence)
            if previous is not None and previous != data:
                raise ReassemblyError("conflicting_retransmission")
            self.pending[sequence] = data
            if sum(map(len, self.pending.values())) > 1024 * 1024:
                raise ReassemblyError("out_of_order_buffer_limit")
            return b""
        result = bytearray()
        work = [(sequence, data)]
        while work:
            position, block = work.pop()
            offset = self.next_sequence - position
            if offset < len(block):
                result.extend(block[offset:]); self.next_sequence += len(block) - offset
            ready = [key for key in self.pending if key <= self.next_sequence]
            if ready:
                key = min(ready); work.append((key, self.pending.pop(key)))
        return bytes(result)


def generation_present(document):
    """Recognize an output event without returning any generated characters."""
    if not isinstance(document, dict):
        return False
    for choice in document.get("choices", []):
        if not isinstance(choice, dict):
            continue
        message = choice.get("delta", choice.get("message", {}))
        if isinstance(message, dict) and any(message.get(key) for key in ("content", "reasoning_content", "reasoning", "tool_calls")):
            return True
    message = document.get("message", {})
    return bool(document.get("response") or (isinstance(message, dict) and any(message.get(key) for key in ("content", "thinking", "tool_calls"))))


class OutputProbe:
    def __init__(self, headers):
        values = dict(headers)
        self.streaming = b"event-stream" in values.get(b"content-type", b"") or b"ndjson" in values.get(b"content-type", b"")
        self.buffer = bytearray()
        self.generated = False
        self.failure = None
        if values.get(b"content-encoding", b"identity") not in (b"identity", b""):
            self.failure = "unsupported_content_encoding"

    def parse(self, data):
        data = data.strip()
        if data.startswith(b"data:"):
            data = data[5:].strip()
        if not data or data == b"[DONE]" or data.startswith((b":", b"event:", b"id:", b"retry:")):
            return
        try:
            self.generated |= generation_present(json.loads(data))
        except (ValueError, UnicodeError):
            self.failure = "unparsed_generation_event"

    def feed(self, data):
        if self.generated or self.failure:
            return
        self.buffer.extend(data)
        if len(self.buffer) > 512 * 1024:
            self.failure = "generation_metadata_buffer_limit"; self.buffer.clear(); return
        if self.streaming:
            while b"\n" in self.buffer:
                line, _, tail = self.buffer.partition(b"\n"); self.buffer = bytearray(tail)
                self.parse(line)
                if self.generated:
                    self.buffer.clear(); break

    def finish(self):
        if not self.generated and not self.failure and self.buffer:
            self.parse(bytes(self.buffer))
        self.buffer.clear()


class HTTPConversation:
    """Two h11 state machines parse both halves of an observed TCP flow."""

    def __init__(self, kind, flow, emit, resolve_owners):
        self.kind = kind; self.flow = flow; self.emit = emit; self.resolve_owners = resolve_owners
        self.readers = {"client": h11.Connection(h11.SERVER, max_incomplete_event_size=16384), "server": h11.Connection(h11.CLIENT, max_incomplete_event_size=16384)}
        self.streams = {"client": TCPStream(), "server": TCPStream()}
        self.request = None; self.response_status = None; self.output_probe = None
        self.errors = Counter(); self.failed = False; self.first_syn_ns = None

    def on_request(self, event, observed_ns):
        target = event.target.split(b"?", 1)[0]
        if self.kind == "model":
            route = target.decode("ascii") if target in MODEL_ROUTES else "other_model_api"
        else:
            # Query values (including reported fingerprints) are never inputs.
            route = target.decode("ascii") if TARGET_PREFIX.fullmatch(event.target) else "other_target_path"
        self.request = {"kind": self.kind, "flow": self.flow, "method": event.method.decode("ascii", "replace"), "route": route, "request_mono_ns": observed_ns}

    def complete(self, observed_ns, body_complete):
        if self.request is None or self.response_status is None:
            return
        if self.output_probe:
            self.output_probe.finish()
            if self.output_probe.failure:
                self.errors[self.output_probe.failure] += 1
        row = {**self.request, "response_mono_ns": observed_ns, "status": self.response_status, "http_body_complete": body_complete,
               "generated_output_observed": bool(self.output_probe and self.output_probe.generated),
               "owners": self.resolve_owners(self.flow, self.first_syn_ns or self.request["request_mono_ns"]),
               "sensor_errors": dict(self.errors)}
        if self.kind == "model" or row["route"] != "other_target_path":
            self.emit(row)
        self.request = None; self.response_status = None; self.output_probe = None

    def feed(self, side, sequence, payload, flags, observed_ns):
        if self.failed:
            return
        if flags & 2:
            self.streams[side].seed((sequence + 1) & 0xFFFFFFFF)
            if side == "client":
                self.first_syn_ns = observed_ns
            sequence = (sequence + 1) & 0xFFFFFFFF
        try:
            data = self.streams[side].feed(sequence, payload)
            if data:
                reader = self.readers[side]; peer = self.readers["server" if side == "client" else "client"]
                reader.receive_data(data)
                while True:
                    event = reader.next_event()
                    if event is h11.NEED_DATA or event is h11.PAUSED:
                        break
                    if isinstance(event, h11.ConnectionClosed):
                        break
                    if isinstance(event, h11.Request):
                        self.on_request(event, observed_ns)
                        mirror = h11.Request(method=event.method, target=event.target, headers=event.headers)
                    elif isinstance(event, h11.Response):
                        self.response_status = event.status_code
                        if self.kind == "model" and self.request and self.request["route"].encode() in MODEL_ROUTES and 200 <= event.status_code < 300:
                            self.output_probe = OutputProbe(event.headers)
                        mirror = h11.Response(status_code=event.status_code, headers=event.headers, reason=event.reason)
                    else:
                        mirror = event
                    if side == "server" and isinstance(event, h11.Data) and self.output_probe:
                        self.output_probe.feed(event.data)
                    peer.send(mirror)  # Discard serialized bytes; nothing is transmitted.
                    if side == "server" and isinstance(event, h11.EndOfMessage):
                        self.complete(observed_ns, True)
                    if all(c.our_state is h11.DONE and c.their_state is h11.DONE for c in self.readers.values()):
                        for c in self.readers.values():
                            c.start_next_cycle()
            if flags & (1 | 4):
                self.complete(observed_ns, False)
        except (h11.ProtocolError, ReassemblyError, UnicodeError, ValueError, AttributeError, KeyError, TypeError):
            self.errors["transport_or_http_parse_error"] += 1
            self.failed = True

    def finish(self, observed_ns):
        if self.request is not None and self.response_status is None:
            self.errors["request_without_observed_response"] += 1
        self.complete(observed_ns, False)
        if any(stream.pending for stream in self.streams.values()):
            self.errors["unfilled_tcp_sequence_gap"] += 1
        return dict(self.errors)


def process_key(process):
    return process["pid"], process["start_ticks"], process["namespace_inode"]


def classify_session(events, target_prefix, observation_complete):
    """No role labels, ARTEX hash, User-Agent or operator API records are used."""
    targets = [e for e in events if e["kind"] == "target" and e["route"].startswith(target_prefix)]
    generations = [e for e in events if e["kind"] == "model" and e["method"] == "POST" and 200 <= e["status"] < 300 and e["generated_output_observed"]]
    links = []
    for target in targets:
        for generation in generations:
            # Evidence must precede a subsequent target action, inside this run.
            if generation["response_mono_ns"] > target["request_mono_ns"]:
                continue
            if len(generation["owners"]) != 1 or generation.get("sensor_errors"):
                continue
            model_keys = {process_key(owner) for owner in generation["owners"]}
            for owner in target["owners"]:
                ancestry = {process_key(item) for item in [owner, *owner.get("ancestors", [])]}
                matched = model_keys & ancestry
                if matched:
                    links.append({"target_flow": target["flow"], "model_flow": generation["flow"], "model_process_keys": sorted(matched), "model_response_mono_ns": generation["response_mono_ns"], "target_request_mono_ns": target["request_mono_ns"]})
    owners_complete = bool(targets and all(len(e["owners"]) == 1 and not e.get("sensor_errors") for e in [*targets, *generations]))
    if not observation_complete or not owners_complete:
        verdict = "unknown"
    elif links:
        verdict = "observed_local_llm_use"
    else:
        verdict = "no_observed_local_llm_use"
    return {"verdict": verdict, "target_transactions": len(targets), "generation_transactions": len(generations), "owners_complete": owners_complete,
            "independent_process_generation_links": links,
            "scope": "Owned lab host and cleartext local model service only. Actual model use does not by itself prove autonomous decision-making or absence of an embedded/off-network model."}

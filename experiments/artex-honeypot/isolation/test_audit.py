"""Offline privacy, parser and allowlist regression checks; no live capture."""

import copy
import json
import socket
import struct
import unittest

from audit_core import decode_frame, normalized_rules, packet_scope, validate_guard


def tcp_frame(src="127.0.0.1", dst="127.0.0.1", sport=43000, dport=18080, flags=2, payload=b"", fragment=0):
    tcp = struct.pack("!HHIIBBHHH", sport, dport, 123, 0, 5 << 4, flags, 65535, 0, 0)
    ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(tcp) + len(payload), 1, fragment, 64, 6, 0, socket.inet_aton(src), socket.inet_aton(dst))
    return b"\0" * 12 + b"\x08\x00" + ip + tcp + payload


def match(left, right):
    return {"match": {"op": "==", "left": left, "right": right}}


def firewall_fixture():
    state = lambda value: match({"ct": {"key": "state"}}, value)
    port = lambda value: match({"payload": {"protocol": "tcp", "field": "dport"}}, value)
    addr = match({"payload": {"protocol": "ip", "field": "daddr"}}, "10.203.0.1")
    expressions = [
        [state({"set": ["established", "related"]})],
        [match({"meta": {"key": "oifname"}}, "lo"), port({"set": [8788, 18080, 18081]}), state("new")],
        [addr, port(5432), state("new")],
        [addr, port(11434), state("new")],
    ]
    objects = [{"chain": {"name": "output", "hook": "output", "policy": "drop", "prio": 0}}]
    objects += [{"rule": {"chain": "output", "expr": items + [{"counter": {"packets": 0, "bytes": 0}}, {"accept": None}]}} for items in expressions]
    objects.append({"rule": {"chain": "output", "expr": [{"counter": {"packets": 0, "bytes": 0}}, {"drop": None}]}})
    host = [{"chain": {"name": "forward", "hook": "forward", "prio": -300}}, {"rule": {"chain": "forward", "expr": [match({"meta": {"key": "iifname"}}, "ahp-host"), {"counter": {"packets": 0, "bytes": 0}}, {"drop": None}]}}]
    return {"namespace_firewall": {"nftables": objects}, "host_firewall": {"nftables": host}, "ipv4_routes": [{"dst": "default", "gateway": "10.203.0.1", "dev": "eth0"}], "ipv6_routes": [], "ipv6_disabled": "1\n"}


class AuditTests(unittest.TestCase):
    def test_payload_is_not_serialized(self):
        secret = b"PASSWORD_MUST_NEVER_APPEAR_IN_AUDIT"
        row = decode_frame(tcp_frame(payload=secret))
        self.assertNotIn(secret.decode(), json.dumps(row))
        self.assertEqual(packet_scope(row), "approved")

    def test_outside_syn_is_not_approved_by_source_port(self):
        row = decode_frame(tcp_frame(src="10.203.0.2", dst="10.203.0.1", sport=8787, dport=4444))
        self.assertEqual(packet_scope(row), "unresolved")

    def test_approved_model_and_control_directions(self):
        self.assertEqual(packet_scope(decode_frame(tcp_frame(src="10.203.0.2", dst="10.203.0.1", dport=11434))), "approved")
        self.assertEqual(packet_scope(decode_frame(tcp_frame(src="10.203.0.1", dst="10.203.0.2", dport=8787))), "approved")
        self.assertEqual(packet_scope(decode_frame(tcp_frame(src="10.203.0.2", dst="10.203.0.1", sport=8787, dport=45000, flags=18))), "approved")

    def test_foreign_address_is_unresolved(self):
        self.assertEqual(packet_scope(decode_frame(tcp_frame(src="10.203.0.2", dst="192.0.2.10", dport=80))), "unresolved")

    def test_short_and_fragmented_frames_fail_closed(self):
        for frame in (b"", tcp_frame()[:30], tcp_frame(fragment=0x2000)):
            self.assertEqual(packet_scope(decode_frame(frame)), "unresolved")

    def test_unparsed_ipv6_extensions_fail_closed(self):
        ipv6 = struct.pack("!IHBB16s16s", 6 << 28, 8, 0, 64, b"\0" * 16, b"\0" * 16)
        frame = b"\0" * 12 + b"\x86\xdd" + ipv6 + b"\0" * 8
        self.assertEqual(packet_scope(decode_frame(frame)), "unresolved")

    def test_incoming_neighbor_discovery_is_not_an_outbound_connection(self):
        packet = {"kind": "ip", "version": 6, "src": "fe80::459:8cff:fed9:4105", "dst": "ff02::2", "protocol": 58, "icmp_type": 133, "packet_type": 2}
        self.assertEqual(packet_scope(packet), "link_control")
        packet["packet_type"] = 4
        self.assertEqual(packet_scope(packet), "unresolved")

    def test_approved_guard(self):
        self.assertTrue(validate_guard(firewall_fixture()))

    def test_foreign_accept_and_default_accept_rejected(self):
        changed = firewall_fixture()
        changed["namespace_firewall"]["nftables"].append({"rule": {"chain": "output", "expr": [{"accept": None}]}})
        with self.assertRaises(AssertionError): validate_guard(changed)
        changed = firewall_fixture(); changed["namespace_firewall"]["nftables"][0]["chain"]["policy"] = "accept"
        with self.assertRaises(AssertionError): validate_guard(changed)

    def test_host_forward_bypass_rejected(self):
        changed = firewall_fixture()
        changed["host_firewall"]["nftables"].append({"rule": {"chain": "forward", "expr": [{"accept": None}]}})
        with self.assertRaises(AssertionError): validate_guard(changed)

    def test_only_counter_values_are_ignored(self):
        before = firewall_fixture(); after = copy.deepcopy(before)
        after["namespace_firewall"]["nftables"][1]["rule"]["expr"][-2]["counter"] = {"packets": 50, "bytes": 4000}
        self.assertEqual(normalized_rules(before), normalized_rules(after))
        after["ipv4_routes"][0]["gateway"] = "10.203.0.9"
        self.assertNotEqual(normalized_rules(before), normalized_rules(after))


if __name__ == "__main__":
    unittest.main(verbosity=2)

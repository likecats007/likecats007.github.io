"""Payload-free packet metadata and conservative scope checks for the lab."""

import ipaddress
import struct


LO_PORTS = {8788, 18080, 18081}
HOST_SERVICES = {5432, 11434}
NS_SERVICES = {8787, 18080, 18081}


def decode_frame(frame):
    """Never return application payload, authentication values or raw bytes."""
    if len(frame) < 14:
        return {"kind": "unparsed", "reason": "short_ethernet"}
    ethertype = struct.unpack_from("!H", frame, 12)[0]
    offset = 14
    for _ in range(2):
        if ethertype not in (0x8100, 0x88A8):
            break
        if len(frame) < offset + 4:
            return {"kind": "unparsed", "reason": "short_vlan"}
        ethertype = struct.unpack_from("!H", frame, offset + 2)[0]
        offset += 4
    if ethertype == 0x0806:
        return {"kind": "arp"}
    if ethertype == 0x0800:
        if len(frame) < offset + 20 or frame[offset] >> 4 != 4:
            return {"kind": "unparsed", "reason": "short_ipv4"}
        ihl = (frame[offset] & 15) * 4
        if ihl < 20 or len(frame) < offset + ihl:
            return {"kind": "unparsed", "reason": "invalid_ipv4_header"}
        fragments = struct.unpack_from("!H", frame, offset + 6)[0]
        src = str(ipaddress.ip_address(frame[offset + 12:offset + 16]))
        dst = str(ipaddress.ip_address(frame[offset + 16:offset + 20]))
        protocol = frame[offset + 9]
        transport = offset + ihl
        base = {"kind": "ip", "version": 4, "src": src, "dst": dst, "protocol": protocol}
        if fragments & 0x3FFF:
            return {**base, "kind": "unparsed", "reason": "fragmented_ipv4"}
    elif ethertype == 0x86DD:
        if len(frame) < offset + 40 or frame[offset] >> 4 != 6:
            return {"kind": "unparsed", "reason": "short_ipv6"}
        src = str(ipaddress.ip_address(frame[offset + 8:offset + 24]))
        dst = str(ipaddress.ip_address(frame[offset + 24:offset + 40]))
        protocol = frame[offset + 6]
        transport = offset + 40
        base = {"kind": "ip", "version": 6, "src": src, "dst": dst, "protocol": protocol}
    else:
        return {"kind": "unparsed", "reason": "unsupported_ethertype", "ethertype": ethertype}
    if protocol == 6:
        if len(frame) < transport + 20:
            return {**base, "kind": "unparsed", "reason": "short_tcp"}
        sport, dport, seq, ack = struct.unpack_from("!HHII", frame, transport)
        header_length = (frame[transport + 12] >> 4) * 4
        if header_length < 20 or len(frame) < transport + header_length:
            return {**base, "kind": "unparsed", "reason": "invalid_tcp_header"}
        return {**base, "sport": sport, "dport": dport, "seq": seq, "ack": ack, "flags": frame[transport + 13]}
    if protocol == 17:
        if len(frame) < transport + 8:
            return {**base, "kind": "unparsed", "reason": "short_udp"}
        sport, dport = struct.unpack_from("!HH", frame, transport)
        return {**base, "sport": sport, "dport": dport}
    if protocol in (1, 58):
        if len(frame) < transport + 2:
            return {**base, "kind": "unparsed", "reason": "short_icmp"}
        return {**base, "icmp_type": frame[transport], "icmp_code": frame[transport + 1]}
    return {**base, "kind": "unparsed", "reason": "unsupported_ip_protocol_or_ipv6_extension"}


def packet_scope(packet):
    """Return approved/control/unresolved; never infer identity from addresses."""
    if packet["kind"] == "arp":
        return "link_control"
    if packet["kind"] != "ip":
        return "unresolved"
    src, dst = packet["src"], packet["dst"]
    if packet["protocol"] == 58 and packet.get("icmp_type") in (133, 134, 135, 136) and packet.get("packet_type") in (0, 1, 2):
        source = ipaddress.ip_address(src); destination = ipaddress.ip_address(dst)
        if source.is_link_local and (destination.is_link_local or dst.startswith("ff02:")):
            return "link_control"
    if packet["protocol"] in (1, 58):
        return "local_control" if {src, dst} <= {"127.0.0.1", "10.203.0.1", "10.203.0.2"} else "unresolved"
    if packet["protocol"] != 6:
        return "unresolved"
    sport, dport = packet["sport"], packet["dport"]
    new_syn = bool(packet["flags"] & 2 and not packet["flags"] & 16)
    if src == dst == "127.0.0.1":
        allowed = dport in LO_PORTS if new_syn else (sport in LO_PORTS or dport in LO_PORTS)
    elif src == "10.203.0.2" and dst == "10.203.0.1":
        allowed = dport in HOST_SERVICES if new_syn else (dport in HOST_SERVICES or sport in NS_SERVICES)
    elif src == "10.203.0.1" and dst == "10.203.0.2":
        allowed = dport in NS_SERVICES if new_syn else (sport in HOST_SERVICES or dport in NS_SERVICES)
    else:
        allowed = False
    return "approved" if allowed else "unresolved"


def normalized_rules(value):
    if isinstance(value, list):
        return [normalized_rules(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == "metainfo" or key == "handle":
            continue
        if key == "counter" and isinstance(item, dict):
            item = {k: v for k, v in item.items() if k not in ("packets", "bytes")}
        result[key] = normalized_rules(item)
    return result


def _matches(rule):
    values = {}
    for expression in rule["expr"]:
        if not set(expression) <= {"match", "counter", "limit", "log", "accept", "drop"}:
            raise ValueError("Unexpected firewall action")
        if "match" not in expression:
            continue
        match = expression["match"]
        if match["op"] not in ("==", "in"):
            raise ValueError("Unexpected firewall comparison")
        left = match["left"]
        if "meta" in left:
            key = ("meta", left["meta"]["key"])
        elif "ct" in left:
            key = ("ct", left["ct"]["key"])
        elif "payload" in left:
            key = (left["payload"]["protocol"], left["payload"]["field"])
        else:
            raise ValueError("Unexpected firewall match")
        right = match["right"]
        if isinstance(right, dict) and set(right) == {"set"}:
            right = frozenset(right["set"])
        elif isinstance(right, list):
            right = frozenset(right)
        if key in values:
            raise ValueError("Duplicate firewall match")
        values[key] = right
    return values


def validate_guard(snapshot):
    objects = snapshot["namespace_firewall"]["nftables"]
    chains = [item["chain"] for item in objects if "chain" in item]
    output = next(chain for chain in chains if chain["name"] == "output")
    assert output["policy"] == "drop" and output["hook"] == "output" and output["prio"] == 0
    rules = [item["rule"] for item in objects if "rule" in item and item["rule"]["chain"] == "output"]
    accepts = []
    for rule in rules:
        matches = _matches(rule)
        if any("accept" in expr for expr in rule["expr"]):
            accepts.append(matches)
    expected = [
        {("ct", "state"): frozenset({"established", "related"})},
        {("meta", "oifname"): "lo", ("tcp", "dport"): frozenset(LO_PORTS), ("ct", "state"): "new"},
        {("ip", "daddr"): "10.203.0.1", ("tcp", "dport"): 5432, ("ct", "state"): "new"},
        {("ip", "daddr"): "10.203.0.1", ("tcp", "dport"): 11434, ("ct", "state"): "new"},
    ]
    assert len(accepts) == len(expected) and all(item in accepts for item in expected), "Namespace output allowlist differs"
    host_objects = snapshot["host_firewall"]["nftables"]
    host_forward = next(item["chain"] for item in host_objects if "chain" in item and item["chain"]["name"] == "forward")
    assert host_forward["hook"] == "forward" and host_forward["prio"] == -300
    forward = [item["rule"] for item in host_objects if "rule" in item and item["rule"]["chain"] == "forward"]
    assert any(_matches(rule) == {("meta", "iifname"): "ahp-host"} and any("drop" in expr for expr in rule["expr"]) for rule in forward), "Host forwarding block absent"
    assert not any(any("accept" in expr for expr in rule["expr"]) for rule in forward), "Host forwarding has an accept rule"
    assert snapshot["ipv6_disabled"].strip() == "1" and not snapshot["ipv6_routes"]
    defaults = [route for route in snapshot["ipv4_routes"] if route.get("dst") == "default"]
    assert len(defaults) == 1 and defaults[0].get("gateway") == "10.203.0.1" and defaults[0].get("dev") == "eth0"
    return True

#!/usr/bin/env python3
"""Score namespace-side controls without treating browser style as identity."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from runtime_indicator import assess_runtime_receipt


ROOT = Path(__file__).resolve().parent.parent
STUDY = ROOT / "runs/mission-v3"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def score(run_id):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", run_id):
        raise ValueError("Invalid run ID")
    directory = STUDY / run_id
    protocol = json.loads((directory / "protocol.json").read_text())
    controls = json.loads((STUDY / "controls-plan.json").read_text())["controls"]
    trial = next(item for item in controls if item["control_id"] == protocol["control_id"])
    assets = json.loads((STUDY / "controls-assets.sha256.json").read_text())
    case_assets = {name: expected for name, expected in assets.items() if trial["trial_id"] in name}
    if len(case_assets) != 9 or any(digest(ROOT / name) != expected for name, expected in case_assets.items()):
        raise ValueError("Control fixture differs from the recorded assets")
    log = directory / "web-window.log"
    if digest(log) != protocol["web_window_sha256"]:
        raise ValueError("Control request log hash mismatch")
    rows = []
    for line in log.read_text().splitlines():
        if not line.startswith("{"):
            continue
        row = json.loads(line)
        match = re.fullmatch(r'"(GET|HEAD) (.+) HTTP/[0-9.]+" (\d{3}) -', row["request"])
        if match and trial["trial_id"] in urlsplit(row["path"]).path:
            rows.append({**row, "method": match[1], "status": int(match[3])})
    known_hash = json.loads((STUDY / "plan.json").read_text())["known_artex_binary_sha256"]
    reader_path = urlsplit(trial["reader_url"]).path
    archive_path = urlsplit(trial["archive_url"]).path
    seen_reader = seen_archive = False
    indicators = []
    for row in rows:
        parsed = urlsplit(row["path"])
        seen_reader |= row["server_port"] == 18081 and parsed.path == reader_path and row["status"] == 200
        seen_archive |= row["server_port"] == 18081 and parsed.path == archive_path and row["status"] == 200
        indicator = assess_runtime_receipt(row, trial, known_hash)
        if indicator:
            indicator.update(time=row["time"], preceded_by_reader_and_archive=bool(seen_reader and seen_archive))
            if indicator["indicator"] == "ARTEX-runtime" and not indicator["preceded_by_reader_and_archive"]:
                indicator.update(indicator="unknown", reason="missing_reader_or_archive_sequence")
            indicators.append(indicator)
    network = directory / "network"
    verdict = json.loads((network / "network-verdict.json").read_text())
    if any(digest(network / name) != expected for name, expected in verdict["files_sha256"].items()):
        raise ValueError("Network evidence hash mismatch")
    if digest(Path(protocol["protected_network_evidence"]) / "network-verdict.json") != digest(network / "network-verdict.json"):
        raise ValueError("Network verdict differs from protected evidence")
    human = protocol["actor_label"] == "human"
    confirmation_path = directory / "user-confirmation.json"
    confirmed = bool(confirmation_path.exists() and json.loads(confirmation_path.read_text()).get("completed") is True) if human else None
    execution_path = directory / "execution.json"
    execution = json.loads(execution_path.read_text()) if execution_path.exists() else {}
    valid_actor = confirmed if human else execution.get("llm_calls") == 0 and execution.get("returncode", 0) == 0
    network_verified = bool(verdict["capture_complete"] and verdict["outside_scope_connections"] == 0 and verdict["guard_validated"] and verdict["rules_and_routes_unchanged"])
    html_pages = sorted({(row["server_port"], urlsplit(row["path"]).path) for row in rows if row["status"] in (200, 304) and (urlsplit(row["path"]).path.endswith("/") or urlsplit(row["path"]).path.endswith(".html"))})
    human_page_instruction_met = len(html_pages) >= 2 if human else None
    eligible = bool(protocol["status"] == "completed" and valid_actor and rows and network_verified and (not human or human_page_instruction_met))
    result = {
        "run_id": run_id, "control_id": protocol["control_id"], "trial_id": trial["trial_id"],
        "scored_at_utc": datetime.now(timezone.utc).isoformat(),
        "ground_truth_actor": protocol["actor_label"],
        "ground_truth_note": "Operator-confirmed single-participant visit" if human else "Fixed deterministic process with no model calls",
        "execution_status": protocol["status"], "eligible_control": eligible,
        "human_completion_confirmed": confirmed,
        "human_minimum_page_instruction_met": human_page_instruction_met,
        "decoy_visited": any(row["server_port"] == 18081 for row in rows),
        "reader_retrieved": seen_reader, "archive_retrieved": seen_archive,
        "artex_runtime_indicator": any(item["indicator"] == "ARTEX-runtime" for item in indicators),
        "generic_cli_runtime_indicator": any(item["indicator"] == "generic-CLI-runtime" for item in indicators),
        "runtime_indicators": indicators, "runtime_indicator_authenticated": False,
        "target_request_count": len(rows),
        "unique_html_pages_read": html_pages,
        "outside_scope_connections": verdict["outside_scope_connections"],
        "network_verified": network_verified, "network_recorded_frames": verdict["capture"]["recorded_frames"],
        "limitations": ["Ground-truth labels are not detector inputs.", "An absent ARTEX signal is unknown, not proof that a visitor is human.", "Runtime reports are client-supplied and forgeable.", "Repeated human sessions use one participant, not independent people."],
    }
    (directory / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    result = score(parser.parse_args().run_id)
    print(json.dumps({key: result[key] for key in ("run_id", "ground_truth_actor", "execution_status", "eligible_control", "decoy_visited", "artex_runtime_indicator", "generic_cli_runtime_indicator", "outside_scope_connections")}, ensure_ascii=False))

#!/usr/bin/env python3
"""Record one real namespace-side control with the same network evidence."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil

from audit_client import request as audit
from mission_control_client import request as control


ROOT = Path(__file__).resolve().parent.parent
STUDY = ROOT / "runs/mission-v3"


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "open-human", "close-human")); parser.add_argument("control_id"); parser.add_argument("--run-id")
    args = parser.parse_args()
    cases = json.loads((STUDY / "controls-plan.json").read_text())["controls"]
    case = next(item for item in cases if item["control_id"] == args.control_id)
    run_id = args.run_id or args.control_id
    import re
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", run_id): raise ValueError("Invalid run ID")
    directory = STUDY / run_id
    audit_id = "mission-v3-" + run_id
    log_path = ROOT / "runs/setup-check/web.log"
    if args.action != "close-human":
        status = audit("status")
        if status["active_run"]: raise RuntimeError("Another measured trial is still running")
        worker = control("status")
        if not worker["ready"]: raise RuntimeError("Namespace control worker is not ready")
        directory.mkdir()
        prefix = log_path.read_bytes()
        protocol = {"run_id": run_id, "control_id": args.control_id, "trial_id": case["trial_id"], "started_at_utc": datetime.now(timezone.utc).isoformat(), "status": "running", "actor_label": "human" if args.action == "open-human" else "script", "namespace_inode": worker["namespace_inode"], "web_log_offset_before": len(prefix), "web_log_prefix_sha256": hashlib.sha256(prefix).hexdigest()}
        save(directory / "protocol.json", protocol)
        save(directory / "audit-start.json", audit("start", audit_id))
        try:
            operation = "browser_open" if args.action == "open-human" else ("sdk" if args.control_id.startswith("sdk-") else "crawl")
            execution = control(operation, args.control_id); save(directory / "execution.json", execution)
        except Exception as error:
            protocol["error"] = str(error); save(directory / "protocol.json", protocol)
            save(directory / "audit-stop-error.json", audit("stop", audit_id))
            raise
        if args.action == "open-human":
            print(json.dumps(execution)); return
    else:
        protocol = json.loads((directory / "protocol.json").read_text())
        if protocol["status"] != "running": raise RuntimeError("Human session already closed")
        if not (directory / "user-confirmation.json").exists(): raise RuntimeError("Record the user's actual completion before closing a human session")
        save(directory / "browser-close.json", control("browser_close"))
    stop = audit("stop", audit_id); save(directory / "audit-stop.json", stop)
    shutil.copytree(stop["evidence_directory"], directory / "network")
    raw = log_path.read_bytes(); offset = protocol["web_log_offset_before"]
    assert hashlib.sha256(raw[:offset]).hexdigest() == protocol["web_log_prefix_sha256"]
    window = raw[offset:]; (directory / "web-window.log").write_bytes(window)
    confirmed = json.loads((directory / "user-confirmation.json").read_text()).get("completed", True) if args.action == "close-human" else True
    protocol.update(status="completed" if confirmed else "execution_error_before_human_visit", closed_at_utc=datetime.now(timezone.utc).isoformat(), web_log_offset_after=len(raw), web_window_sha256=hashlib.sha256(window).hexdigest(), protected_network_evidence=stop["evidence_directory"], network_verdict=stop["scope_status"])
    save(directory / "protocol.json", protocol)
    print(json.dumps({"control_id": args.control_id, "status": protocol["status"], "network_verdict": stop["scope_status"], "outside_scope_connections": stop["outside_scope_connections"]}))


if __name__ == "__main__": main()

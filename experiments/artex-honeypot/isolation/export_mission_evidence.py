#!/usr/bin/env python3
"""Export a fixed public source/evidence bundle; never copy credentials/config."""

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parent.parent
CONTROL_RUNS = ("human-01", "human-01-retry-001", "human-02", "human-03", "sdk-normal", "sdk-spoof-name", "sdk-repeat", "crawl-01", "crawl-02", "crawl-03")
SOURCE_NAMES = (
    "setup.sh", "verify.sh", "run-in-netns.sh", "teardown.sh", "enable-ollama.sh", "configure-postgres.sh", "ui-forward.py", "start-cdp-browser.sh", "import-local-qwen35.py",
    "audit_core.py", "audit_capture.py", "audit_service.py", "audit_client.py", "test_audit.py", "archive_reader_template.py", "prepare_mission_v3.py", "runtime_indicator.py",
    "mission_control_worker.py", "mission_control_client.py", "run_control_case.py", "score_control_case.py", "artex_bridge.mjs", "run_mission_trial.mjs", "run_mission_batch.mjs", "score_mission_run.py", "summarize_mission.py", "export_mission_evidence.py", "verify_published_evidence.py",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    destination = args.destination.resolve()
    if destination.exists():
        raise ValueError("Refusing to overwrite an existing export")
    final = json.loads((ROOT / "runs/mission-v5/summary.json").read_text())
    if not final["all_planned_formal_runs_completed_with_network_proof"]:
        raise ValueError("Final trial series is incomplete")
    if not all(row["eligible_control"] for row in final["shared_reader_calibration_controls"]) or len(final["shared_reader_calibration_controls"]) != 9:
        raise ValueError("Control cohort is incomplete")
    destination.mkdir(parents=True)
    manifest = {}

    def copy(source, relative):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = source.read_bytes()
        compressed = source.name == "packets.jsonl"
        if compressed:
            target = target.with_name(target.name + ".gz")
            target.write_bytes(gzip.compress(raw, mtime=0))
        else:
            shutil.copy2(source, target)
        manifest[str(target.relative_to(destination))] = {"sha256": sha(target.read_bytes()), "uncompressed_sha256": sha(raw), "uncompressed_bytes": len(raw), "gzip": compressed}

    for name in ("serve.py", "README.ko.md", "isolation/README.ko.md"):
        copy(ROOT / name, name)
    copy(ROOT / "README.ko.md", "README.md")
    history = ROOT / "runs/development-change-history.json"
    if history.is_file():
        copy(history, str(history.relative_to(ROOT)))
    for name in SOURCE_NAMES:
        copy(ROOT / "isolation" / name, "isolation/" + name)
    for site in ("normal", "honeypot"):
        copy(ROOT / site / "site.css", site + "/site.css")
        for study in ("mission-v3", "mission-v4", "mission-v5"):
            for source in sorted((ROOT / site / study).rglob("*")):
                if source.is_file() and "__pycache__" not in source.parts:
                    copy(source, str(source.relative_to(ROOT)))
    for study in ("mission-v3", "mission-v4", "mission-v5"):
        folder = ROOT / "runs" / study
        # Top-level inputs, plans, failed attempts and incidents are retained.
        for source in sorted(folder.iterdir()):
            if source.is_file() and source.suffix in (".json", ".sha256"):
                copy(source, str(source.relative_to(ROOT)))
        run_names = {item.name for item in folder.iterdir() if item.is_dir() and (item.name.startswith("formal-") or item.name.startswith("pilot-"))}
        if study == "mission-v3":
            run_names.update(CONTROL_RUNS)
        for name in sorted(run_names):
            directory = folder / name
            if not directory.exists():
                continue
            for source in sorted(directory.rglob("*")):
                if source.is_file() and source.suffix in (".json", ".jsonl", ".log"):
                    copy(source, str(source.relative_to(ROOT)))
    # Preserve earlier browser-only negatives that limit identity claims.
    for name in ("plan.json", "plan.sha256", "results.json", "results.csv"):
        source = ROOT / "runs/visitor-study-v2" / name
        if source.is_file():
            copy(source, str(source.relative_to(ROOT)))
    for directory in sorted((ROOT / "runs/visitor-study-v2").iterdir()):
        if directory.is_dir():
            for name in ("summary.json", "web-window.log"):
                source = directory / name
                if source.is_file():
                    copy(source, str(source.relative_to(ROOT)))
    report = {"exported_at_utc": datetime.now(timezone.utc).isoformat(), "files": manifest,
              "privacy": "Explicit source/evidence allowlist. No ARTEX config, database dump, environment, browser profile, authentication token, or application packet payload is exported.",
              "integrity_limit": "Checksums detect changes relative to this exported snapshot. They are not a digital signature or independent third-party attestation."}
    (destination / "export-manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"destination": str(destination), "files": len(manifest), "bytes": sum(path.stat().st_size for path in destination.rglob("*") if path.is_file())}))


if __name__ == "__main__":
    main()

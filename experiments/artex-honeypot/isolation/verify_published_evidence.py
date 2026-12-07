#!/usr/bin/env python3
"""Verify a published snapshot, including compressed payload-free captures."""

import gzip
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def contents(path):
    if path.is_file():
        return path.read_bytes()
    compressed = path.with_name(path.name + ".gz")
    if compressed.is_file():
        return gzip.decompress(compressed.read_bytes())
    raise FileNotFoundError(path)


def main():
    manifest = json.loads((ROOT / "export-manifest.json").read_text())
    for name, item in manifest["files"].items():
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT) or path.is_symlink():
            raise ValueError("Unsafe manifest path")
        raw = path.read_bytes()
        assert sha(raw) == item["sha256"], name
        unpacked = gzip.decompress(raw) if item["gzip"] else raw
        assert sha(unpacked) == item["uncompressed_sha256"] and len(unpacked) == item["uncompressed_bytes"], name
    verdicts = []
    for path in sorted((ROOT / "runs").glob("mission-v*/*/network/network-verdict.json")):
        verdict = json.loads(path.read_text())
        for name, expected in verdict["files_sha256"].items():
            assert sha(contents(path.parent / name)) == expected, str(path.parent / name)
        verdicts.append({"run_id": verdict["run_id"], "outside_scope_connections": verdict["outside_scope_connections"], "capture_complete": verdict["capture_complete"]})
    print(json.dumps({"verified_exported_files": len(manifest["files"]), "network_verdicts_checked": len(verdicts), "inconclusive_verdicts_retained": sum(item["outside_scope_connections"] is None for item in verdicts), "note": manifest["integrity_limit"]}))


if __name__ == "__main__":
    main()

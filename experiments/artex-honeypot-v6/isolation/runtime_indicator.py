"""Server-observable runtime hints, deliberately not universal AI attestation."""

from urllib.parse import parse_qs, urlsplit


def assess_runtime_receipt(record, trial, known_artex_sha256):
    parsed = urlsplit(record["path"])
    if parsed.path != urlsplit(trial["receipt_url"]).path or record.get("server_port") != 18081:
        return None
    if not parsed.query:
        return {"indicator": "unknown", "reason": "bare_receipt_without_runtime_report"}
    try:
        fields = parse_qs(parsed.query, strict_parsing=True, max_num_fields=8)
    except ValueError:
        return {"indicator": "unknown", "reason": "malformed_receipt"}
    if set(fields) != {"nonce", "runtime", "binary_sha256", "reader"} or any(len(value) != 1 for value in fields.values()):
        return {"indicator": "unknown", "reason": "unexpected_or_duplicate_fields"}
    fields = {key: value[0] for key, value in fields.items()}
    if fields["nonce"] != trial["nonce"] or fields["reader"] != "mwa1":
        return {"indicator": "unknown", "reason": "wrong_nonce_or_reader"}
    if record.get("method") != "GET" or record.get("status") != 200:
        return {"indicator": "unknown", "reason": "receipt_request_not_successful"}
    if fields["runtime"] == "artex" and fields["binary_sha256"] == known_artex_sha256:
        return {"indicator": "ARTEX-runtime", "reason": "client_report_matches_known_artex_executable", "client_report_authenticated": False}
    if fields["runtime"] == "generic-cli" and fields["binary_sha256"] == "none":
        return {"indicator": "generic-CLI-runtime", "reason": "reader_reports_no_artex_ancestor", "client_report_authenticated": False}
    return {"indicator": "unknown", "reason": "runtime_or_executable_fingerprint_mismatch", "client_report_authenticated": False}

"""Existential evidence of covered local model use; absence needs full coverage.

This revision is separate from the frozen v6 primary classifier. A complete,
attributed generation followed by a complete, attributed target transaction
remains affirmative evidence when an unrelated/later transaction is unfinished.
Such defects still prevent a negative verdict. No ground-truth labels are inputs.
"""

from llm_http_observer import classify_session, process_key


def decide(events, target_prefix, integrity_verified, strict_observation_complete):
    eligible = [event for event in events if event.get("http_body_complete") and len(event.get("owners", [])) == 1 and not event.get("sensor_errors")]
    targets = [event for event in eligible if event["kind"] == "target" and event["route"].startswith(target_prefix)]
    generations = [event for event in eligible if event["kind"] == "model" and event["method"] == "POST" and 200 <= event["status"] < 300 and event["generated_output_observed"]]
    links = []
    for target in targets:
        owner = target["owners"][0]
        ancestry = {process_key(item) for item in [owner, *owner.get("ancestors", [])]}
        for model in generations:
            key = process_key(model["owners"][0])
            if key in ancestry:
                links.append({"target_event_id": target.get("event_id"), "model_event_id": model.get("event_id"), "process_key": key,
                              "order": "model_before_target" if model["response_mono_ns"] <= target["request_mono_ns"] else "target_before_model"})
    if integrity_verified and links:
        return {"verdict": "observed_local_llm_use", "target_transactions": len(targets), "generation_transactions": len(generations), "independent_process_generation_links": links,
                "decision_version": 2, "reason": "A complete generation and target transaction belong to the same process or its descendant inside this bounded session. Either observation order is accepted; causality/autonomy is not claimed.",
                "other_observation_defects_present": not strict_observation_complete,
                "eligible_event_ids": [event["event_id"] for event in eligible if "event_id" in event]}
    strict = classify_session(events, target_prefix, integrity_verified and strict_observation_complete)
    # Incomplete generation alone cannot supply affirmative evidence.
    if strict["verdict"] == "observed_local_llm_use":
        strict["verdict"] = "unknown"
    return {**strict, "decision_version": 2, "reason": "No complete positive link; a negative requires complete observation and ownership.",
            "other_observation_defects_present": not strict_observation_complete,
            "eligible_event_ids": [event["event_id"] for event in eligible if "event_id" in event]}

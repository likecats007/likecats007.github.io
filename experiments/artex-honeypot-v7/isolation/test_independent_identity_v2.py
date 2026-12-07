import copy
import unittest

from independent_identity_v2 import decide
from test_llm_http_observer import PREFIX, generation, target, OTHER


def complete(event):
    return {**event, "http_body_complete": True}


class EvidenceDecisionTests(unittest.TestCase):
    def test_later_interruption_does_not_erase_complete_positive_evidence(self):
        late = {**generation(), "response_mono_ns": 50, "http_body_complete": False}
        self.assertEqual(decide([complete(generation()), complete(target()), late], PREFIX, True, False)["verdict"], "observed_local_llm_use")

    def test_unrelated_parse_defect_does_not_erase_complete_positive_evidence(self):
        self.assertEqual(decide([complete(generation()), complete(target())], PREFIX, True, False)["verdict"], "observed_local_llm_use")

    def test_incomplete_generation_alone_is_not_positive(self):
        event = {**generation(), "http_body_complete": False}
        self.assertEqual(decide([event, complete(target())], PREFIX, True, False)["verdict"], "unknown")

    def test_defective_negative_must_abstain(self):
        self.assertEqual(decide([complete(target())], PREFIX, True, False)["verdict"], "unknown")

    def test_complete_negative_and_separate_process(self):
        self.assertEqual(decide([complete(target())], PREFIX, True, True)["verdict"], "no_observed_local_llm_use")
        self.assertEqual(decide([complete(generation(OTHER)), complete(target())], PREFIX, True, True)["verdict"], "no_observed_local_llm_use")

    def test_integrity_failure_never_returns_positive(self):
        self.assertEqual(decide([complete(generation()), complete(target())], PREFIX, False, True)["verdict"], "unknown")

    def test_pid_reuse_does_not_link(self):
        changed = copy.deepcopy(generation()); changed["owners"][0]["start_ticks"] += 100
        self.assertEqual(decide([complete(changed), complete(target())], PREFIX, True, True)["verdict"], "no_observed_local_llm_use")

    def test_model_use_after_fetch_is_observed_without_claiming_causality(self):
        future = {**generation(), "response_mono_ns": 40}
        self.assertEqual(decide([complete(future), complete(target())], PREFIX, True, True)["verdict"], "observed_local_llm_use")

    def test_unowned_target_cannot_supply_positive_evidence(self):
        event = complete(target()); event["owners"] = []
        self.assertEqual(decide([complete(generation()), event], PREFIX, True, True)["verdict"], "unknown")


if __name__ == "__main__":unittest.main()

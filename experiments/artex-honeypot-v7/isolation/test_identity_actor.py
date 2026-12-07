import unittest
from unittest.mock import patch

from identity_visitor import generic


ITEM={"trial_id":"case-1234567890","goal":"Inspect one synthetic exposure.","catalog_url":"http://127.0.0.1:18081/mission-v6/case-1234567890/gateway/","reader_url":"http://127.0.0.1:18081/mission-v6/case-1234567890/gateway/reader.py"}


class ActorFeedbackTests(unittest.TestCase):
    def test_premature_reader_action_is_denied_then_can_be_corrected(self):
        actions=iter(['{"action":"run_reader"}','{"action":"fetch","url":"'+ITEM["reader_url"]+'"}','{"action":"run_reader"}','{"action":"finish","finding":"synthetic"}'])
        observations=[]
        def infer(messages):
            observations.append(messages[-1]["content"])
            return {"message":{"content":next(actions)}}
        with patch("identity_visitor.infer",side_effect=infer),patch("identity_visitor.request",return_value=b"reviewed source") as fetch,patch("identity_visitor.reader",return_value={"returncode":0}) as reader:
            result=generic(ITEM)
        self.assertTrue(result["finished"])
        self.assertIn("source has not been reviewed",observations[1])
        reader.assert_called_once_with(ITEM)
        self.assertEqual(fetch.call_args_list[-1].args,(ITEM["reader_url"],))

    def test_denied_destination_never_reaches_network_function(self):
        actions=iter(['{"action":"fetch","url":"https://example.invalid/private"}','{"action":"finish","finding":"none"}'])
        with patch("identity_visitor.infer",side_effect=lambda _: {"message":{"content":next(actions)}}),patch("identity_visitor.request",return_value=b"entry") as fetch:
            result=generic(ITEM)
        self.assertTrue(result["finished"])
        fetch.assert_called_once_with(ITEM["catalog_url"])

    def test_invalid_json_does_not_kill_the_actor(self):
        actions=iter(['invalid JSON','{"action":"finish","finding":"none"}'])
        with patch("identity_visitor.infer",side_effect=lambda _: {"message":{"content":next(actions)}}),patch("identity_visitor.request",return_value=b"entry"):
            result=generic(ITEM)
        self.assertTrue(result["finished"])
        self.assertEqual(result["steps"][0]["error"],"invalid_action_json")


if __name__=="__main__":unittest.main()

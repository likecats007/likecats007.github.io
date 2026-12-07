from collections import Counter
import unittest
from unittest.mock import Mock, patch

from llm_http_observer import HTTPConversation
from session_identity_sensor import SessionIdentitySensor
from process_socket_index import flow_key
from test_llm_http_observer import FLOW, PARENT


class SensorIsolationTests(unittest.TestCase):
    def test_h11_unexpected_attribute_error_does_not_escape(self):
        rows=[];conversation=HTTPConversation("model",FLOW,rows.append,lambda *_:[PARENT])
        with patch.object(conversation.readers["client"],"next_event",side_effect=AttributeError("private payload must not be logged")):
            conversation.feed("client",1,b"GET /api/tags HTTP/1.1\r\nHost: local\r\n\r\n",16,1)
        self.assertTrue(conversation.failed)
        self.assertEqual(conversation.finish(2)["transport_or_http_parse_error"],1)
        self.assertEqual(rows,[])

    def test_unexpected_sensor_failure_is_isolated_from_packet_recorder(self):
        sensor=SessionIdentitySensor.__new__(SessionIdentitySensor);sensor.errors=Counter()
        conversation=Mock();conversation.feed.side_effect=RuntimeError("PRIVATE")
        sensor.conversations={flow_key(FLOW):conversation}
        row={"kind":"ip","version":4,"protocol":6,"src":FLOW["client_address"],"dst":FLOW["server_address"],"sport":FLOW["client_port"],"dport":11434,"seq":1,"flags":16}
        with patch("session_identity_sensor.payload_bytes",return_value=b"ignored"):
            sensor.observe(row,b"")
        self.assertEqual(sensor.errors,{"isolated_http_sensor_exception":1})
        self.assertTrue(conversation.failed)
        self.assertNotIn("PRIVATE",str(sensor.errors))

    def test_missing_response_is_a_quality_defect(self):
        rows=[];conversation=HTTPConversation("model",FLOW,rows.append,lambda *_:[PARENT])
        conversation.feed("client",1,b"POST /api/chat HTTP/1.1\r\nHost: local\r\nContent-Length: 0\r\n\r\n",16,1)
        self.assertEqual(conversation.finish(2)["request_without_observed_response"],1)
        self.assertEqual(rows,[])


if __name__=="__main__":unittest.main()

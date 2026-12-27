import unittest

from common.framing import encode_frame
from common.pdu_codec import (
    HEADER_BYTES,
    PDUCodecError,
    decode_pdu,
    encode_pdu,
    illustrative_pdu,
)
from common.telemetry_messages import encode_message, make_message
from laptop_c.supervisor import Supervisor
from laptop_c.telemetry_collector import TelemetryCollector
from tools.frame_inspector import (
    FrameInspectionError,
    inspect_binary_pdu,
    inspect_tcp_frame,
    inspect_tcp_stream,
)
from common.config import load_network_config


class TestIllustrativePDUCodec(unittest.TestCase):
    def test_round_trip_and_fixed_header_layout(self):
        pdu, payload = illustrative_pdu()
        encoded = encode_pdu(pdu, payload)

        self.assertEqual(len(encoded), HEADER_BYTES + len(payload))
        self.assertEqual(HEADER_BYTES, 42)
        self.assertEqual(encoded[:4], b"SRP1")
        self.assertEqual(encoded[4], 1)
        self.assertEqual(decode_pdu(encoded)["payload"], payload)
        decoded = decode_pdu(encoded)
        for field, value in pdu.items():
            self.assertEqual(decoded[field], value)

    def test_rejects_bad_payload_lengths_and_truncated_frames(self):
        pdu, payload = illustrative_pdu()
        with self.assertRaises(PDUCodecError):
            encode_pdu(pdu, payload[:-1])
        with self.assertRaises(PDUCodecError):
            decode_pdu(encode_pdu(pdu, payload)[:-1])

    def test_binary_inspector_identifies_illustrative_format(self):
        pdu, payload = illustrative_pdu()
        result = inspect_binary_pdu(encode_pdu(pdu, payload))
        self.assertEqual(result["format"], "illustrative binary PDU")
        self.assertEqual(result["header_bytes"], HEADER_BYTES)
        self.assertEqual(result["payload_hex"], "de ad be ef")
        self.assertEqual(result["pdu_id"], 42)


class TestActualTCPFrameInspector(unittest.TestCase):
    def _frame(self, seq):
        message = make_message(
            "TELEMETRY_A", "A", "C", "run-inspector",
            {"pdu_count": 2}, seq=seq, timestamp=1_729_700_000.0,
            message_id=f"msg-{seq}",
        )
        return encode_frame(encode_message(message))

    def test_inspects_actual_length_prefixed_json_and_pdu_metadata(self):
        frame = self._frame(3)
        result = inspect_tcp_frame(frame)
        self.assertEqual(result["frame_bytes"], len(frame))
        self.assertEqual(result["declared_payload_bytes"], len(frame) - 4)
        self.assertEqual(result["length_prefix_hex"], frame[:4].hex(" "))
        self.assertEqual(result["message_type"], "TELEMETRY_A")
        self.assertEqual(result["source"], "A")

    def test_inspects_multiple_frames_and_rejects_partial_capture(self):
        stream = self._frame(1) + self._frame(2)
        self.assertEqual(len(inspect_tcp_stream(stream)), 2)
        with self.assertRaises(FrameInspectionError):
            inspect_tcp_stream(stream[:-1])

    def test_laptop_c_dashboard_state_receives_actual_frame_inspection(self):
        cfg = load_network_config(None)
        sup = Supervisor(run_id="run-inspector")
        collector = TelemetryCollector(
            cfg, run_id="run-inspector", on_message=sup.on_message
        )
        message = make_message(
            "TELEMETRY_A", "A", "C", "run-inspector",
            {"mock": True}, seq=0, message_id="frame-test",
        )
        wire_frame = encode_frame(encode_message(message))

        self.assertTrue(
            collector.process_raw(
                "A", wire_frame[4:], wire_frame=wire_frame
            )
        )
        inspection = sup.get_view()["snapshot"]["packet_inspector"]
        self.assertEqual(inspection["source"], "A")
        self.assertEqual(inspection["message_type"], "TELEMETRY_A")
        self.assertEqual(inspection["frame_bytes"], len(wire_frame))
        self.assertIn(wire_frame[:4].hex(" "), inspection["payload_hex_preview"])


if __name__ == "__main__":
    unittest.main()

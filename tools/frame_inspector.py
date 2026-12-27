"""Inspect captured length-prefixed TCP frames or illustrative binary PDUs."""

import argparse
import json
from pathlib import Path
from typing import Dict, List

from common.framing import FrameDecoder, FramingError, encode_frame
from common.pdu_codec import HEADER_BYTES, PDUCodecError, decode_pdu

DEFAULT_PREVIEW_BYTES = 128


class FrameInspectionError(ValueError):
    """Raised for incomplete, malformed, or ambiguous captured frames."""


def _payload_details(payload: bytes) -> Dict:
    try:
        message = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"payload_format": "binary_or_unknown"}
    if not isinstance(message, dict):
        return {"payload_format": "json", "json_top_level": type(message).__name__}

    pdu_list = message.get("pdus")
    details = {
        "payload_format": "json",
        "message_type": message.get(
            "msg_type", message.get("message_type", message.get("type"))
        ),
        "source": message.get("source", message.get("src")),
        "destination": message.get("destination", message.get("dst")),
        "run_id": message.get("run_id"),
    }
    if isinstance(pdu_list, list):
        details["pdu_count"] = len(pdu_list)
        details["pdu_ids"] = [
            item.get("pdu_id")
            for item in pdu_list[:10]
            if isinstance(item, dict) and "pdu_id" in item
        ]
    return details


def inspect_tcp_frame(
    frame: bytes,
    preview_bytes: int = DEFAULT_PREVIEW_BYTES,
    max_bytes: int = 1_048_576,
) -> Dict:
    """Inspect one captured four-byte-length-prefixed TCP application frame."""
    if not isinstance(frame, bytes):
        raise FrameInspectionError("frame must be bytes")
    if preview_bytes < 0:
        raise FrameInspectionError("preview_bytes must be non-negative")
    decoder = FrameDecoder(max_bytes)
    try:
        payloads = decoder.feed(frame)
    except FramingError as exc:
        raise FrameInspectionError(str(exc)) from exc
    if decoder.buffered:
        raise FrameInspectionError(
            f"captured frame is incomplete ({decoder.buffered} trailing bytes)"
        )
    if len(payloads) != 1:
        raise FrameInspectionError(
            f"expected exactly one frame, found {len(payloads)}"
        )
    payload = payloads[0]
    preview = frame[:preview_bytes]
    return {
        "frame_bytes": len(frame),
        "length_prefix_bytes": 4,
        "declared_payload_bytes": len(payload),
        "length_prefix_hex": frame[:4].hex(" "),
        "payload_hex_preview": preview.hex(" "),
        "preview_truncated": len(frame) > len(preview),
        **_payload_details(payload),
    }


def inspect_tcp_stream(
    stream: bytes,
    preview_bytes: int = DEFAULT_PREVIEW_BYTES,
    max_bytes: int = 1_048_576,
) -> List[Dict]:
    """Inspect every complete length-prefixed frame in a captured TCP stream."""
    decoder = FrameDecoder(max_bytes)
    try:
        payloads = decoder.feed(stream)
    except FramingError as exc:
        raise FrameInspectionError(str(exc)) from exc
    if decoder.buffered:
        raise FrameInspectionError(
            f"captured stream ends with {decoder.buffered} incomplete bytes"
        )
    if not payloads:
        raise FrameInspectionError("capture contains no complete frames")
    return [
        inspect_tcp_frame(encode_frame(payload, max_bytes), preview_bytes, max_bytes)
        for payload in payloads
    ]


def inspect_binary_pdu(raw: bytes) -> Dict:
    """Decode the documented illustrative binary PDU format."""
    pdu = decode_pdu(raw)
    payload = pdu.pop("payload")
    return {
        "format": "illustrative binary PDU",
        "header_bytes": HEADER_BYTES,
        "frame_bytes": len(raw),
        "payload_hex": payload.hex(" "),
        **pdu,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="captured length-prefixed TCP stream")
    source.add_argument("--hex", dest="hex_bytes", help="captured TCP stream as hex")
    source.add_argument("--pdu-hex", help="illustrative binary PDU as hex")
    parser.add_argument(
        "--preview-bytes",
        type=int,
        default=DEFAULT_PREVIEW_BYTES,
        help="maximum frame bytes shown in each TCP hex preview",
    )
    args = parser.parse_args(argv)
    try:
        if args.pdu_hex is not None:
            result = inspect_binary_pdu(bytes.fromhex(args.pdu_hex))
        else:
            raw = (
                args.input.read_bytes()
                if args.input is not None
                else bytes.fromhex(args.hex_bytes)
            )
            result = inspect_tcp_stream(raw, preview_bytes=args.preview_bytes)
    except (OSError, ValueError, PDUCodecError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

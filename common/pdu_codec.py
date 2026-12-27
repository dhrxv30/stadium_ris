"""Illustrative compact binary encoding for the simulator's logical PDU fields.

The current A/B data plane still transports JSON batches inside length-prefixed
TCP frames. This codec is a documented binary example and is not that wire format.
"""

import math
import struct
from typing import Mapping

MAGIC = b"SRP1"
VERSION = 1
HEADER = struct.Struct(">4sBBHQIIIBBBBHd")
HEADER_BYTES = HEADER.size

_DIRECTIONS = {"UL": 1, "DL": 2}
_DIRECTION_NAMES = {value: key for key, value in _DIRECTIONS.items()}
_SERVICE_CLASSES = {
    "realtime": 0,
    "streaming": 1,
    "interactive": 2,
    "background": 3,
}
_SERVICE_CLASS_NAMES = {
    value: key for key, value in _SERVICE_CLASSES.items()
}


class PDUCodecError(ValueError):
    """Raised for invalid or malformed illustrative binary PDUs."""


def _uint(value, bits: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PDUCodecError(f"{field} must be an integer")
    if not 0 <= value < 2 ** bits:
        raise PDUCodecError(f"{field} must be in 0..{2 ** bits - 1}")
    return value


def _zone_index(value, field: str) -> int:
    zone = _uint(value, 8, field)
    if zone > 4:
        raise PDUCodecError(f"{field} must be a zero-based zone index from 0 to 4")
    return zone


def encode_pdu(pdu: Mapping, payload: bytes) -> bytes:
    """Encode PDU metadata and explicit payload bytes using the illustrative layout."""
    if not isinstance(pdu, Mapping):
        raise PDUCodecError("PDU must be a mapping")
    if not isinstance(payload, bytes):
        raise PDUCodecError("payload must be bytes")

    direction = pdu.get("direction")
    if direction not in _DIRECTIONS:
        raise PDUCodecError(f"unsupported direction {direction!r}")
    service_class = pdu.get("service_class")
    if service_class not in _SERVICE_CLASSES:
        raise PDUCodecError(f"unsupported service class {service_class!r}")
    gen_time = pdu.get("gen_time")
    if isinstance(gen_time, bool) or not isinstance(gen_time, (int, float)):
        raise PDUCodecError("gen_time must be a finite non-negative number")
    try:
        gen_time = float(gen_time)
    except OverflowError as exc:
        raise PDUCodecError(
            "gen_time must be a finite non-negative number"
        ) from exc
    if not math.isfinite(gen_time) or gen_time < 0:
        raise PDUCodecError("gen_time must be a finite non-negative number")

    payload_size = _uint(pdu.get("payload_size"), 16, "payload_size")
    if payload_size != len(payload):
        raise PDUCodecError(
            f"payload_size={payload_size} does not match {len(payload)} payload bytes"
        )
    try:
        header = HEADER.pack(
            MAGIC,
            VERSION,
            _DIRECTIONS[direction],
            0,
            _uint(pdu.get("pdu_id"), 64, "pdu_id"),
            _uint(pdu.get("seq_num"), 32, "seq_num"),
            _uint(pdu.get("src_device"), 32, "src_device"),
            _uint(pdu.get("dst_device"), 32, "dst_device"),
            _zone_index(pdu.get("src_zone"), "src_zone"),
            _zone_index(pdu.get("dst_zone"), "dst_zone"),
            _uint(pdu.get("priority"), 8, "priority"),
            _SERVICE_CLASSES[service_class],
            payload_size,
            gen_time,
        )
    except (KeyError, struct.error) as exc:
        raise PDUCodecError(f"invalid PDU header: {exc}") from exc
    return header + payload


def decode_pdu(raw: bytes) -> dict:
    """Decode one complete illustrative binary PDU; reject truncation or trailing bytes."""
    if not isinstance(raw, bytes):
        raise PDUCodecError("encoded PDU must be bytes")
    if len(raw) < HEADER_BYTES:
        raise PDUCodecError(
            f"encoded PDU is truncated: need at least {HEADER_BYTES} bytes"
        )

    (
        magic,
        version,
        direction_code,
        flags,
        pdu_id,
        seq_num,
        src_device,
        dst_device,
        src_zone,
        dst_zone,
        priority,
        service_class_code,
        payload_size,
        gen_time,
    ) = HEADER.unpack_from(raw)
    if magic != MAGIC:
        raise PDUCodecError(f"invalid PDU magic {magic!r}")
    if version != VERSION:
        raise PDUCodecError(f"unsupported PDU version {version}")
    if flags != 0:
        raise PDUCodecError(f"unsupported PDU flags 0x{flags:04x}")
    if direction_code not in _DIRECTION_NAMES:
        raise PDUCodecError(f"unsupported direction code {direction_code}")
    if service_class_code not in _SERVICE_CLASS_NAMES:
        raise PDUCodecError(
            f"unsupported service class code {service_class_code}"
        )
    if len(raw) != HEADER_BYTES + payload_size:
        raise PDUCodecError(
            f"payload length mismatch: header says {payload_size}, "
            f"frame contains {len(raw) - HEADER_BYTES}"
        )
    if src_zone > 4 or dst_zone > 4:
        raise PDUCodecError("zone fields must be zero-based indices from 0 to 4")
    if not math.isfinite(gen_time) or gen_time < 0:
        raise PDUCodecError("gen_time must be finite and non-negative")

    return {
        "version": version,
        "direction": _DIRECTION_NAMES[direction_code],
        "pdu_id": pdu_id,
        "seq_num": seq_num,
        "src_device": src_device,
        "dst_device": dst_device,
        "src_zone": src_zone,
        "dst_zone": dst_zone,
        "priority": priority,
        "service_class": _SERVICE_CLASS_NAMES[service_class_code],
        "payload_size": payload_size,
        "gen_time": gen_time,
        "payload": raw[HEADER_BYTES:],
    }


def illustrative_pdu() -> tuple:
    """Return one explicitly illustrative PDU and payload for docs and examples."""
    pdu = {
        "pdu_id": 42,
        "seq_num": 7,
        "src_device": 1001,
        "dst_device": 2002,
        "src_zone": 2,
        "dst_zone": 2,
        "direction": "UL",
        "priority": 1,
        "service_class": "streaming",
        "payload_size": 4,
        "gen_time": 1.25,
    }
    return pdu, bytes.fromhex("DE AD BE EF")

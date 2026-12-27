# Packet Inspector

## What is inspected

The current application transport is a four-byte, big-endian payload length
followed by a UTF-8 JSON message. `tools.frame_inspector` inspects complete
captures in this format, reports the length prefix and payload size, and
decodes the JSON envelope when possible. It does not claim to inspect Ethernet,
IP, or radio frames.

Laptop C's Packet Inspector panel shows a bounded hex preview of the latest
validated TCP application frame actually received from Laptop A or B. Because
the collector's frame reader has already removed the four-byte prefix, C
reconstructs that prefix from the exact payload length; the result is the
original canonical frame bytes. The CLI can inspect a full capture supplied
as a file or hex string.

```powershell
python -m tools.frame_inspector --input capture.bin
python -m tools.frame_inspector --hex "00000002 7b7d"
```

`--input` expects a byte-for-byte capture of the length-prefixed TCP application
stream. The `--hex` form accepts the same bytes with or without whitespace.

## Illustrative binary PDU

`common.pdu_codec` defines a compact binary example for a logical PDU. It is
for documentation, round-trip tests, and inspection only. It is **not** the
format transmitted by the current A/B PDU data plane: those batches remain
JSON objects inside the existing length-prefixed TCP framing. The binary
example includes explicit illustrative payload bytes and must not be presented
as captured simulator traffic.

All multibyte integers and the IEEE-754 binary64 generation time use
big-endian byte order. The fixed header is 42 bytes:

| Offset | Size | Field | Encoding |
|---:|---:|---|---|
| 0 | 4 | Magic | ASCII `SRP1` |
| 4 | 1 | Version | `1` |
| 5 | 1 | Direction | `1` = UL, `2` = DL |
| 6 | 2 | Flags | Reserved; must be zero |
| 8 | 8 | PDU ID | Unsigned integer |
| 16 | 4 | Sequence number | Unsigned integer |
| 20 | 4 | Source device | Unsigned integer |
| 24 | 4 | Destination device | Unsigned integer |
| 28 | 1 | Source zone index | Zero-based, `0` through `4` |
| 29 | 1 | Destination zone index | Zero-based, `0` through `4` |
| 30 | 1 | Priority | Unsigned integer |
| 31 | 1 | Service class | `0` realtime, `1` streaming, `2` interactive, `3` background |
| 32 | 2 | Payload size | Unsigned byte count |
| 34 | 8 | Generation time | Seconds, IEEE-754 binary64 |
| 42 | variable | Payload | Exactly `payload_size` bytes |

Example illustrative PDU hex, including a four-byte example body:

```text
53 52 50 31 01 01 00 00 00 00 00 00 00 00 00 2a
00 00 00 07 00 00 03 e9 00 00 07 d2 02 02 01 01
00 04 3f f4 00 00 00 00 00 00 de ad be ef
```

Inspect the example with:

```powershell
python -m tools.frame_inspector --pdu-hex "5352503101010000000000000000002a00000007000003e9000007d20202010100043ff4000000000000deadbeef"
```

The payload bytes `DE AD BE EF` are illustrative, not generated user traffic.

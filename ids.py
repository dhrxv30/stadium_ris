"""common/ids.py - the ONE translation point for zone and panel IDs.

Internally every ID is a plain int (zones 1..5, panels 1..32).
At message boundaries IDs are strings: "Z1".."Z5", "P1".."P32".
Everything else in the project imports these functions; nobody builds "Z%d" by hand.
If you already have common/ids.py, keep yours and make sure it exposes the same names.
"""
from __future__ import annotations

import re
from typing import List

NUM_ZONES = 5
NUM_PANELS = 32
ZONE_LABEL_PATTERN = r"^Z[1-5]$"
PANEL_LABEL_PATTERN = r"^P([1-9]|[12][0-9]|3[0-2])$"   # for JSON schemas


class IdError(ValueError):
    """Raised for an ID that is out of range or badly formed."""


def _check_int(value, lo: int, hi: int, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise IdError(f"{what} must be an int, got {value!r}")
    if not lo <= value <= hi:
        raise IdError(f"{what} {value} out of range {lo}..{hi}")
    return value


def _parse(label, prefix: str, lo: int, hi: int, what: str) -> int:
    m = re.fullmatch(prefix + r"([1-9]\d*)", label) if isinstance(label, str) else None
    if not m:
        raise IdError(f"{what} label must look like {prefix}<n> (no leading zeros), got {label!r}")
    return _check_int(int(m.group(1)), lo, hi, what)


def zone_to_label(zone: int) -> str:
    return f"Z{_check_int(zone, 1, NUM_ZONES, 'zone')}"


def label_to_zone(label: str) -> int:
    return _parse(label, "Z", 1, NUM_ZONES, "zone")


def panel_to_label(panel: int) -> str:
    return f"P{_check_int(panel, 1, NUM_PANELS, 'panel')}"


def label_to_panel(label: str) -> int:
    return _parse(label, "P", 1, NUM_PANELS, "panel")


def coerce_zone(value) -> int:
    """Accept an int or a 'Z<n>' label and return the int (use at message boundaries)."""
    return label_to_zone(value) if isinstance(value, str) else _check_int(value, 1, NUM_ZONES, "zone")


def coerce_panel(value) -> int:
    return label_to_panel(value) if isinstance(value, str) else _check_int(value, 1, NUM_PANELS, "panel")


def all_zones() -> List[int]:
    return list(range(1, NUM_ZONES + 1))


def all_panels() -> List[int]:
    return list(range(1, NUM_PANELS + 1))

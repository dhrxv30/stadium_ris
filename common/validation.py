"""Validation of incoming messages and of YAML configuration."""
import math
import re
from pathlib import Path

import yaml

from common.constants import (LOG_LEVELS, NODES, PROTOCOL_VERSION, ZONE_IDS,
                               MSG_RIS_COMMAND, MSG_RIS_ACK,
                               MSG_TELEMETRY_EVENT, MSG_CONTROLLER_STATE)
from common.schemas import ENVELOPE_OPTIONAL, ENVELOPE_REQUIRED, PAYLOAD_SCHEMAS
from common.ids import PANEL_LABEL_PATTERN
from common.ids import label_to_panel
from common.codebook import DEFAULT as CODEBOOK

ZONE_RE = re.compile(r"^Z[1-5]$")
PANEL_RE = re.compile(PANEL_LABEL_PATTERN)


class ValidationError(ValueError):
    pass


class ConfigError(ValueError):
    pass


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _type_ok(value, expected):
    if expected is int:
        return _is_int(value)
    if expected is float:
        return _is_num(value)
    return isinstance(value, expected)


def validate_message(msg: dict, expected_version: int = PROTOCOL_VERSION) -> None:
    """Raise ValidationError describing the first problem found."""
    for key, typ in ENVELOPE_REQUIRED.items():
        if key not in msg:
            raise ValidationError(f"missing envelope field '{key}'")
        if not _type_ok(msg[key], typ):
            raise ValidationError(f"envelope field '{key}' must be {typ.__name__}")
    for key, typ in ENVELOPE_OPTIONAL.items():
        if msg.get(key) is not None and not _type_ok(msg[key], typ):
            raise ValidationError(f"envelope field '{key}' must be {typ.__name__}")

    if msg["version"] != expected_version:
        raise ValidationError(f"protocol version {msg['version']} != {expected_version}")
    if msg["src"] not in NODES or msg["dst"] not in NODES:
        raise ValidationError("src/dst must be one of A, B, C")
    if msg.get("zone_id") is not None and not ZONE_RE.match(msg["zone_id"]):
        raise ValidationError(f"invalid zone_id '{msg['zone_id']}'")
    if msg.get("panel_id") is not None and not PANEL_RE.match(msg["panel_id"]):
        raise ValidationError(f"invalid panel_id '{msg['panel_id']}'")

    schema = PAYLOAD_SCHEMAS.get(msg["type"])
    if schema is None:
        raise ValidationError(f"unknown message type '{msg['type']}'")
    if schema["requires_zone_id"] and msg.get("zone_id") is None:
        raise ValidationError(f"{msg['type']} requires envelope zone_id")

    payload = msg["payload"]
    for key, typ in schema["required"].items():
        if payload.get(key) is None:
            raise ValidationError(f"missing payload field '{key}'")
        if not _type_ok(payload[key], typ):
            raise ValidationError(f"payload field '{key}' must be {typ.__name__}")
    for key, typ in schema["optional"].items():
        if payload.get(key) is not None and not _type_ok(payload[key], typ):
            raise ValidationError(f"payload field '{key}' must be {typ.__name__}")

    _semantic_checks(msg["type"], payload)


def _semantic_checks(msg_type, p):
    if msg_type == "FEEDBACK_REPORT":
        if p["seq"] < 0:
            raise ValidationError("seq must be >= 0")
        if p["window_end"] < p["window_start"]:
            raise ValidationError("window_end < window_start")
        for k in ("queue_occupancy", "queue_capacity", "generated", "delivered", "dropped"):
            if p[k] < 0:
                raise ValidationError(f"{k} must be >= 0")
        if p["queue_capacity"] == 0 or p["queue_occupancy"] > p["queue_capacity"]:
            raise ValidationError("queue_occupancy must be <= queue_capacity (> 0)")
        if p.get("per") is not None and not 0.0 <= p["per"] <= 1.0:
            raise ValidationError("per must be within 0..1")
        if p.get("traffic_rate_pps") is not None and p["traffic_rate_pps"] < 0:
            raise ValidationError("traffic_rate_pps must be >= 0")
    elif msg_type == MSG_RIS_COMMAND:
        try:
            label_to_panel(p["target_panel_id"])
            CODEBOOK.coerce_index(p["codebook"])
            CODEBOOK.check_version(p["codebook_version"])
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if p["config_version"] < 0:
            raise ValidationError("config_version must be >= 0")
        if p["expires_ts"] <= p["created_ts"]:
            raise ValidationError("expires_ts must be after created_ts")
    elif msg_type == MSG_RIS_ACK:
        try:
            label_to_panel(p["panel_id"])
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if p["status"] not in ("ACKED", "REJECTED"):
            raise ValidationError("RIS_ACK status must be ACKED or REJECTED")
    # TELEMETRY_EVENT and CONTROLLER_STATE have flexible payloads; no extra checks here


# ----------------------------------------------------------------- configuration
def load_config(config_dir, overrides=None) -> dict:
    """Load network/stadium/ris YAML (and optional traffic.yaml), apply CLI overrides, validate."""
    config_dir = Path(config_dir)
    cfg = {}
    for name in ("network", "stadium", "ris"):
        path = config_dir / f"{name}.yaml"
        if not path.is_file():
            raise ConfigError(f"config file not found: {path}")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                cfg[name] = yaml.safe_load(fh) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"{path}: invalid YAML: {exc}") from exc
    # traffic.yaml is optional (used by Laptop A; B/C tolerate its absence)
    traffic_path = config_dir / "traffic.yaml"
    if traffic_path.is_file():
        try:
            with open(traffic_path, "r", encoding="utf-8") as fh:
                cfg["traffic"] = yaml.safe_load(fh) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"{traffic_path}: invalid YAML: {exc}") from exc
    _apply_overrides(cfg, overrides or {})
    errors = _validate_config(cfg)
    if errors:
        raise ConfigError("invalid configuration:\n  - " + "\n  - ".join(errors))
    return cfg


def _apply_overrides(cfg, ov):
    net = cfg["network"]
    if ov.get("host") is not None:
        net.setdefault("laptop_b", {})["host"] = ov["host"]
    if ov.get("port") is not None:
        net.setdefault("laptop_b", {})["port"] = ov["port"]
    run = net.setdefault("run", {})
    for key in ("seed", "duration_s", "log_level", "status_interval_s", "output_dir"):
        if ov.get(key) is not None:
            run[key] = ov[key]


def _validate_config(cfg) -> list:
    errs = []
    net, stad, ris = cfg["network"], cfg["stadium"], cfg["ris"]

    if net.get("protocol_version") != PROTOCOL_VERSION:
        errs.append(f"network.protocol_version must be {PROTOCOL_VERSION}")
    for node in ("laptop_a", "laptop_b", "laptop_c"):
        n = net.get(node)
        if not isinstance(n, dict) or not isinstance(n.get("host"), str):
            errs.append(f"network.{node}.host must be a string")
            continue
        if not _is_int(n.get("port")) or not 0 <= n["port"] <= 65535:
            errs.append(f"network.{node}.port must be an integer 0-65535 (0 = ephemeral, tests only)")
    for key in ("max_message_bytes",):
        if not _is_int(net.get(key)) or net[key] <= 0:
            errs.append(f"network.{key} must be a positive integer")
    for key in ("connect_timeout_s", "reconnect_interval_s", "idle_timeout_s"):
        if not _is_num(net.get(key)) or net[key] <= 0:
            errs.append(f"network.{key} must be a positive number")
    run = net.get("run", {})
    if not _is_int(run.get("seed")):
        errs.append("network.run.seed must be an integer")
    if not _is_num(run.get("status_interval_s")) or run["status_interval_s"] <= 0:
        errs.append("network.run.status_interval_s must be a positive number")
    if not _is_num(run.get("duration_s")) or run["duration_s"] < 0:
        errs.append("network.run.duration_s must be >= 0 (0 = run until stopped)")
    if run.get("log_level") not in LOG_LEVELS:
        errs.append(f"network.run.log_level must be one of {LOG_LEVELS}")
    if not isinstance(run.get("output_dir"), str):
        errs.append("network.run.output_dir must be a string")

    if stad.get("zones") != ZONE_IDS:
        errs.append(f"stadium.zones must be exactly {ZONE_IDS}")
    for key in ("senders_per_zone", "receivers_per_zone"):
        if not _is_int(stad.get(key)) or stad[key] <= 0:
            errs.append(f"stadium.{key} must be a positive integer")

    pc = ris.get("panel_count")
    zpc = ris.get("zone_panel_counts")
    if not _is_int(pc) or pc <= 0:
        errs.append("ris.panel_count must be a positive integer")
    if (not isinstance(zpc, list) or len(zpc) != len(ZONE_IDS)
            or not all(_is_int(x) and x >= 0 for x in zpc)):
        errs.append("ris.zone_panel_counts must be a list of 5 non-negative integers")
    elif _is_int(pc) and sum(zpc) != pc:
        errs.append(f"ris.zone_panel_counts sums to {sum(zpc)}, expected panel_count={pc}")
    cs = ris.get("codebook_size")
    if not _is_int(cs) or cs != len(CODEBOOK):
        errs.append(
            f"ris.codebook_size must match the shared codebook size {len(CODEBOOK)}"
        )
    ic = ris.get("initial_codebook_index")
    if not _is_int(ic) or (_is_int(cs) and not 0 <= ic < cs):
        errs.append("ris.initial_codebook_index must be within 0..codebook_size-1")
    if not _is_num(ris.get("stale_after_s")) or ris["stale_after_s"] <= 0:
        errs.append("ris.stale_after_s must be a positive number")
    return errs
"""Schema validation for incoming messages. Returns (ok, error_string)."""
import math
import re
import time
from .constants import PROTOCOL_VERSION, MESSAGE_TYPES, MODULES, ZONE_IDS, NUM_PANELS

_REQUIRED = {
    "protocol_version": int, "msg_type": str, "message_id": str, "source": str,
    "destination": str, "timestamp": (int, float), "run_id": str, "payload": dict,
}
_PANEL_RE = re.compile(PANEL_LABEL_PATTERN)


def normalize_message(msg):
    """Normalize envelope fields across team schemas."""
    if not isinstance(msg, dict):
        return msg
    if "protocol_version" not in msg and "version" in msg:
        msg["protocol_version"] = msg["version"]
    if "msg_type" not in msg:
        if "type" in msg:
            msg["msg_type"] = msg["type"]
        elif "message_type" in msg:
            msg["msg_type"] = msg["message_type"]
    if "source" not in msg and "src" in msg:
        msg["source"] = msg["src"]
    if msg.get("source") in ("LAPTOP_A", "node_a", "laptop_a"):
        msg["source"] = "A"
    elif msg.get("source") in ("LAPTOP_B", "node_b", "laptop_b"):
        msg["source"] = "B"
    elif msg.get("source") in ("LAPTOP_C", "node_c", "laptop_c"):
        msg["source"] = "C"
    if "destination" not in msg:
        if "dst" in msg:
            msg["destination"] = msg["dst"]
        elif msg.get("message_type") or msg.get("source") in ("A", "LAPTOP_A", "B", "LAPTOP_B"):
            msg["destination"] = "C"
    if msg.get("destination") in ("LAPTOP_C", "node_c", "laptop_c"):
        msg["destination"] = "C"
    if "timestamp" not in msg:
        if "ts" in msg:
            msg["timestamp"] = msg["ts"]
        elif "sim_time" in msg or msg.get("message_type"):
            msg["timestamp"] = time.time()
    if "message_id" not in msg:
        if "msg_id" in msg:
            msg["message_id"] = msg["msg_id"]
        elif "id" in msg:
            msg["message_id"] = msg["id"]
        elif msg.get("message_type"):
            msg["message_id"] = f"lap_a_{time.time()}"
    if "run_id" not in msg and msg.get("message_type"):
        msg["run_id"] = "RUN_001"
    if "payload" not in msg:
        if msg.get("msg_type") == "TELEMETRY_UPDATE" and "snapshot" in msg:
            msg["payload"] = {"snapshot": msg["snapshot"]}
        elif msg.get("msg_type") == "LAPTOP_A_INIT":
            msg["payload"] = {k: v for k, v in msg.items() if k not in (
                "protocol_version", "msg_type", "message_id", "source", "destination", "timestamp", "run_id")}
        elif "snapshot" in msg:
            msg["payload"] = {"snapshot": msg["snapshot"]}
    return msg


def validate_telemetry_message(msg, max_clock_skew_s=300.0, now=None):
    """Validate an already-decoded message. Returns (True, '') or (False, reason)."""
    now = time.time() if now is None else now
    if not isinstance(msg, dict):
        return False, "message is not a JSON object"
    normalize_message(msg)
    for k, t in _REQUIRED.items():
        if k not in msg:
            return False, f"missing field '{k}'"
        if isinstance(msg[k], bool) or not isinstance(msg[k], t):
            return False, f"field '{k}' has wrong type"
    if msg["protocol_version"] != PROTOCOL_VERSION:
        return False, (f"unsupported protocol_version {msg['protocol_version']} "
                       f"(expected {PROTOCOL_VERSION})")
    if msg["msg_type"] not in MESSAGE_TYPES:
        return False, f"unknown msg_type '{msg['msg_type']}'"
    if msg["source"] not in MODULES or msg["destination"] not in MODULES:
        return False, "source/destination must be one of A,B,C"
    ts = msg["timestamp"]
    if not math.isfinite(ts) or ts < 0:
        return False, "timestamp not finite/non-negative"
    if ts - now > max_clock_skew_s:
        return False, "timestamp too far in the future"
    if not msg["run_id"] or not msg["message_id"]:
        return False, "empty run_id or message_id"
    seq = msg.get("seq")
    if seq is not None and (isinstance(seq, bool) or not isinstance(seq, int) or seq < 0):
        return False, "seq must be a non-negative int or null"
    z = msg.get("zone_id")
    if z is not None and z not in ZONE_IDS:
        return False, f"invalid zone_id '{z}'"
    p = msg.get("panel_id")
    if p is not None:
        if not _PANEL_RE.fullmatch(str(p)):
            return False, f"invalid panel_id '{p}'"
    return True, ""

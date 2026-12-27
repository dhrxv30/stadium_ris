"""ControllerB: Full B2–B8 TCP listener, message handling, scheduler,
RIS optimizer, OOB controller, closed-loop engine, and reporting for Laptop B.

Real network: A → B messages travel over TCP on the LAN.
Simulated: zones, channel values, the OOB radio link, and RIS configurations
           are all software models.  Nothing is claimed as a physical measurement.
"""
import asyncio
import json
import logging
import time
import uuid
from collections import Counter
from pathlib import Path

import numpy as np

from common.constants import (MSG_FEEDBACK_REPORT, MSG_HEARTBEAT, PROTOCOL_VERSION)
from common import ids
from common.codebook import DEFAULT as CODEBOOK
from common.framing import FrameDecoder, FramingError, encode_frame
from common.messages import MessageError, decode_message
from common.validation import ValidationError, validate_message

from laptop_b.zone_manager import ZoneManager, CongestionPolicy
from laptop_b.ris_channel import PanelRegistry, ChannelModelParams
from laptop_b.ris_optimizer import RISOptimizer, OptimizerPolicy
from laptop_b.oob_controller import OOBController, OOBChannelParams
from laptop_b.scheduler import CongestionScheduler, CongestionSchedulerPolicy, make_scheduler
from laptop_b.closed_loop import ClosedLoopEngine, _DEFAULT_ZONE_CENTERS, _DEFAULT_NLOS
from laptop_b.ris_policies import RISPPolicyController
from laptop_b.report_writer import ReportWriter
from laptop_b.zone_manager import ACCEPTED, NA

NA_STR = "N/A"


class ControllerB:
    def __init__(self, cfg, run_id, clock=time.time, logger=None, mode="listen"):
        self.cfg = cfg
        self.run_id = run_id
        self.clock = clock
        self.mode = mode
        self.log = logger or logging.getLogger("laptop_b")

        ris = cfg["ris"]
        net = cfg["network"]
        stad = cfg["stadium"]
        if ris["codebook_size"] != len(CODEBOOK):
            raise ValueError(
                f"ris.codebook_size={ris['codebook_size']} does not match "
                f"shared codebook size {len(CODEBOOK)}"
            )
        canonical_panel_counts = [
            len(CODEBOOK.layout.panels_of(zone))
            for zone in range(1, len(stad["zones"]) + 1)
        ]
        if ris["zone_panel_counts"] != canonical_panel_counts:
            raise ValueError(
                "ris.zone_panel_counts does not match the shared codebook panel layout"
            )
        CODEBOOK.validate_index(ris["initial_codebook_index"])

        # --- Zone manager (B2) ---
        self.zones = ZoneManager(
            zone_ids=stad["zones"],
            stale_after_s=ris["stale_after_s"],
            clock=clock,
            congestion_policy=CongestionPolicy(),
        )

        # --- Panel registry (B4) ---
        self.panels = PanelRegistry.build(
            zone_ids=stad["zones"],
            zone_panel_counts=ris["zone_panel_counts"],
            initial_codebook_index=ris["initial_codebook_index"],
        )

        # --- Scheduler (B3) ---
        sched_type = cfg.get("ris", {}).get("scheduler", "congestion_aware")
        self.scheduler = make_scheduler(sched_type, logger=self.log)

        # --- Channel model + Optimizer (B4/B5) ---
        channel_params = ChannelModelParams(
            freq_hz=cfg.get("ris", {}).get("freq_hz", 3.5e9),
            path_loss_exp=cfg.get("ris", {}).get("path_loss_exp", 2.5),
            ris_elements_per_panel=cfg.get("ris", {}).get("ris_elements_per_panel", 64),
        )
        self.optimizer = RISOptimizer(
            channel_params=channel_params,
            policy=OptimizerPolicy(
                cooldown_s=cfg.get("ris", {}).get("optimizer_cooldown_s", 5.0),
                min_sinr_gain_db=cfg.get("ris", {}).get(
                    "optimizer_min_sinr_gain_db", 0.01
                ),
            ),
            codebook_size=len(CODEBOOK),
            zone_centers=_DEFAULT_ZONE_CENTERS,
            zone_nlos_flags=_DEFAULT_NLOS,
            bs_pos=np.array([0.0, 0.0, 10.0]),
            seed=net["run"]["seed"],
            logger=self.log,
        )
        self.ris_policy = RISPPolicyController(
            name=ris.get("operating_policy", "hysteretic_adaptive"),
            seed=net["run"]["seed"],
            codebook_size=len(CODEBOOK),
        )

        # --- OOB controller (B6) ---
        oob_params = OOBChannelParams(
            delay_s=cfg.get("ris", {}).get("oob_delay_s", 0.05),
            loss_probability=cfg.get("ris", {}).get("oob_loss_prob", 0.05),
            retry_limit=cfg.get("ris", {}).get("oob_retry_limit", 3),
            timeout_s=cfg.get("ris", {}).get("oob_timeout_s", 2.0),
        )
        self.oob = OOBController(
            params=oob_params,
            seed=net["run"]["seed"],
            logger=self.log,
            on_acked=self._on_oob_acked,
            on_failed=self._on_oob_failed,
        )

        # --- Closed-loop engine (B7) ---
        self.closed_loop = ClosedLoopEngine(
            zone_manager=self.zones,
            scheduler=self.scheduler,
            panel_registry=self.panels,
            optimizer=self.optimizer,
            oob_controller=self.oob,
            logger=self.log,
            closed_loop_enabled=(mode != "baseline"),
            optimize_interval_s=cfg.get("ris", {}).get("optimizer_interval_s", 5.0),
            control_update_sender=self.send_control_update,
            ris_policy=self.ris_policy,
        )

        # --- Networking ---
        self.max_bytes = net["max_message_bytes"]
        self.idle_timeout = net["idle_timeout_s"]
        self.stats = Counter()
        self.expected_run_id = None
        self._conns = {}
        self._pending_control_acks = {}
        self._control_send_lock = asyncio.Lock()
        self._server = None
        self._start_ts = clock()
        self.telemetry_c_connected = False

    # ---------------------------------------------------------------- OOB callbacks

    def _on_oob_acked(self, cmd):
        self.log.info("[OOB ACK] cmd=%s panel=%s codebook=%s (simulated)",
                      cmd.cmd_id, ids.panel_to_label(cmd.target_panel_id),
                      CODEBOOK.index_to_label(cmd.codebook_index))

    def _on_oob_failed(self, cmd):
        self.log.warning("[OOB FAIL] cmd=%s panel=%s after %d retries",
                         cmd.cmd_id, ids.panel_to_label(cmd.target_panel_id),
                         cmd.retry_count)

    # ---------------------------------------------------------------- lifecycle

    async def start(self, host, port) -> int:
        self._server = await asyncio.start_server(self._handle_client, host, port)
        actual = self._server.sockets[0].getsockname()[1]
        self.log.info("Laptop B listening on %s:%d (TCP, length-prefixed JSON)", host, actual)
        self.closed_loop.start()
        return actual

    async def stop(self):
        await self.closed_loop.stop()
        if self._server is not None:
            self._server.close()
            for w in list(self._conns):
                w.close()
            await self._server.wait_closed()
            self._server = None
        self.log.info("Laptop B listener stopped")

    # ---------------------------------------------------------------- connection handling

    async def _handle_client(self, reader, writer):
        peer = writer.get_extra_info("peername")
        self._conns[writer] = None
        self.stats["connections_total"] += 1
        self.log.info("connection opened from %s", peer)
        decoder = FrameDecoder(self.max_bytes)
        try:
            while True:
                try:
                    data = await asyncio.wait_for(reader.read(65536), self.idle_timeout)
                except asyncio.TimeoutError:
                    self.log.warning("idle timeout, closing %s", peer)
                    break
                if not data:
                    break
                try:
                    frames = decoder.feed(data)
                except FramingError as exc:
                    self.stats["framing_errors"] += 1
                    self.log.error("framing error from %s: %s; closing connection", peer, exc)
                    break
                for raw in frames:
                    try:
                        incoming = json.loads(raw.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        incoming = None
                    if (
                        isinstance(incoming, dict)
                        and incoming.get("message_type")
                        in ("ACK_RIS_UPDATE", "ACK_SCHEDULING")
                    ):
                        self._handle_control_ack(incoming)
                        src = None
                    else:
                        src = self.handle_frame(raw)
                    if src:
                        self._conns[writer] = src
        except (ConnectionError, OSError) as exc:
            self.log.warning("connection error from %s: %s", peer, exc)
        finally:
            self._conns.pop(writer, None)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
            self.log.info("connection closed from %s", peer)

    async def send_control_update(self, message: dict, timeout_s: float = 5.0) -> bool:
        """Send a control update to A and wait for A to confirm application."""
        update_type = message.get("message_type", "")
        category = (
            "ris" if update_type == "RIS_STATE_UPDATE" else "scheduling"
        )
        writer = next(
            (
                conn for conn, source in self._conns.items()
                if source == "A" and not conn.is_closing()
            ),
            None,
        )
        if writer is None:
            self.stats["control_updates_no_connection"] += 1
            self.stats[f"{category}_updates_no_connection"] += 1
            return False

        update_id = message.get("update_id") or uuid.uuid4().hex
        if not isinstance(update_id, str) or not update_id:
            raise ValueError("control update_id must be a non-empty string")
        message["update_id"] = update_id
        loop = asyncio.get_running_loop()
        ack_future = loop.create_future()
        expected_ack_type = (
            "ACK_RIS_UPDATE"
            if update_type == "RIS_STATE_UPDATE"
            else "ACK_SCHEDULING"
        )

        async with self._control_send_lock:
            self._pending_control_acks[update_id] = (
                ack_future,
                expected_ack_type,
                update_type == "RIS_STATE_UPDATE",
            )
            try:
                raw = json.dumps(
                    message, separators=(",", ":"), allow_nan=False
                ).encode("utf-8")
                writer.write(encode_frame(raw, self.max_bytes))
                await writer.drain()
                status = await asyncio.wait_for(ack_future, timeout=timeout_s)
            except (OSError, asyncio.TimeoutError, ValueError) as exc:
                self.stats["control_updates_failed"] += 1
                self.stats[f"{category}_updates_failed"] += 1
                self.log.warning(
                    "Laptop A control update %s failed: %s", update_id, exc
                )
                return False
            finally:
                self._pending_control_acks.pop(update_id, None)

        if status != "applied":
            self.stats["control_updates_rejected"] += 1
            self.stats[f"{category}_updates_rejected"] += 1
            self.log.warning(
                "Laptop A rejected control update %s (%s)", update_id, status
            )
            return False

        self.stats["control_updates_applied"] += 1
        self.stats[f"{category}_updates_applied"] += 1
        return True

    def _handle_control_ack(self, message: dict) -> None:
        update_id = message.get("update_id")
        pending = self._pending_control_acks.get(update_id)
        if pending is None:
            self.stats["control_acks_unmatched"] += 1
            self.log.warning("unmatched Laptop A control ACK: %s", update_id)
            return
        future, expected_ack_type, verify_codebook = pending
        if future.done():
            return
        if message.get("message_type") != expected_ack_type:
            self.stats["control_acks_malformed"] += 1
            self.log.warning("unexpected ACK type for Laptop A update %s", update_id)
            future.set_result("rejected")
            return
        if (
            verify_codebook
            and message.get("codebook_version") != CODEBOOK.version
        ):
            self.stats["control_acks_malformed"] += 1
            self.log.warning(
                "Laptop A acknowledged RIS update %s with a mismatched codebook version",
                update_id,
            )
            future.set_result("rejected")
            return
        future.set_result(message.get("status", "rejected"))

    # ---------------------------------------------------------------- message handling

    def handle_frame(self, raw: bytes):
        """Process one frame. Never raises. Returns sender label if valid."""
        self.stats["frames_received"] += 1
        try:
            msg = decode_message(raw)
            validate_message(msg, PROTOCOL_VERSION)
        except (MessageError, ValidationError) as exc:
            self.stats["malformed"] += 1
            self.log.warning("malformed message rejected: %s", exc)
            return None

        if msg["dst"] != "B":
            self.stats["malformed"] += 1
            self.log.warning("message addressed to %s received by B; rejected", msg["dst"])
            return None

        if self.expected_run_id is None:
            self.expected_run_id = msg["run_id"]
            self.log.info("adopted run_id %s from %s", msg["run_id"], msg["src"])
        elif msg["run_id"] != self.expected_run_id:
            self.stats["rejected"] += 1
            self.stats["rejected_run_id"] += 1
            self.log.warning("run_id %s != expected %s; rejected", msg["run_id"], self.expected_run_id)
            return msg["src"]

        if msg["type"] == MSG_HEARTBEAT:
            self.stats["heartbeats"] += 1
        elif msg["type"] == MSG_FEEDBACK_REPORT:
            status, reason = self.zones.process_feedback(msg)
            self.stats["feedback_received"] += 1
            if status == ACCEPTED:
                self.stats["feedback_accepted"] += 1
                zone_id = msg.get("zone_id")
                self.log.debug("%s seq=%s accepted", zone_id, msg["payload"]["seq"])
            else:
                self.stats["rejected"] += 1
                key = status.lower()
                self.stats[key] += 1
                self.log.warning("%s feedback %s: %s", msg.get("zone_id"), status, reason)

        return msg["src"]

    # ---------------------------------------------------------------- CSV export (B8)

    def write_reports(self, run_dir: Path):
        """Write all B8 CSV reports to run_dir/."""
        writer = ReportWriter(run_dir, self.run_id)
        elapsed = self.clock() - self._start_ts
        sched = self.scheduler if isinstance(self.scheduler, CongestionScheduler) else None
        if sched is None:
            # baseline scheduler has no history; wrap minimally
            class _FakeSched:
                NAME = "BASELINE"
                decision_history = []
            sched = _FakeSched()
        writer.write_all(
            elapsed_s=elapsed,
            ctrl_stats=dict(self.stats),
            zone_manager=self.zones,
            panel_registry=self.panels,
            oob_controller=self.oob,
            scheduler=sched,
            optimizer=self.optimizer,
            ris_policy=self.ris_policy,
        )
        self.log.info("CSV reports written to %s", run_dir)

    # ---------------------------------------------------------------- reporting

    def link_status(self, node):
        return "CONNECTED" if node in self._conns.values() else "DISCONNECTED"

    def startup_summary(self) -> str:
        lines = [
            "=" * 60,
            f"LAPTOP B - RIS / OOB CONTROLLER   run={self.run_id}   mode={self.mode}",
            "NOTE: RIS panels, channel model, and OOB link are SIMULATED in software.",
            f"Zones: {len(self.zones.zones)}   RIS panels: {self.panels.total} (virtual, passive)",
            f"Scheduler: {getattr(self.scheduler, 'NAME', 'UNKNOWN')}",
            f"RIS operating policy: {self.ris_policy.name} (seed={self.ris_policy.seed})",
            f"OOB: delay={self.oob.params.delay_s}s  loss={self.oob.params.loss_probability:.0%}  "
            f"retries={self.oob.params.retry_limit}",
            "-" * 60,
        ]
        for zid in self.zones.zones:
            panel_ids = [
                ids.panel_to_label(p.panel_id)
                for p in self.panels.by_zone(zid)
            ]
            nlos = "NLoS" if _DEFAULT_NLOS.get(zid) else "LoS"
            lines.append(
                f"  {zid}: {len(panel_ids):2d} panels "
                f"[{panel_ids[0]}..{panel_ids[-1]}]  {nlos}"
            )
        lines.append("=" * 60)
        return "\n".join(lines)

    def status_summary(self) -> str:
        s = self.stats
        elapsed = self.clock() - self._start_ts
        zone_lines = self.zones.zone_summary_lines()
        oob_line = self.oob.stats_summary()
        cl_lines = self.closed_loop.summary_lines()
        sched_line = (self.scheduler.summary_line()
                      if hasattr(self.scheduler, "summary_line")
                      else f"Scheduler[{getattr(self.scheduler,'NAME','?')}]")

        return "\n".join([
            f"[LAPTOP B] RUN={self.run_id} ELAPSED={elapsed:.1f}s",
            f"Laptop A link={self.link_status('A')} | "
            f"Laptop C telemetry={'CONNECTED' if self.telemetry_c_connected else 'DISCONNECTED'}",
            f"Feedback received={s['feedback_received']} accepted={s['feedback_accepted']} | "
            f"Stale/rejected={s['rejected']} | Malformed={s['malformed']} | "
            f"Framing errors={s['framing_errors']}",
            f"Control updates applied={s['control_updates_applied']} | "
            f"rejected={s['control_updates_rejected']} | "
            f"failed={s['control_updates_failed']} | "
            f"no A link={s['control_updates_no_connection']}",
            f"RIS operating policy={self.ris_policy.name} (seed={self.ris_policy.seed})",
            "ZONES:",
            *zone_lines,
            f"RIS panels: total={self.panels.total} | active configs={self.panels.active_configs} | "
            f"pending commands={self.panels.pending_commands}",
            oob_line,
            sched_line,
            "CLOSED-LOOP (simulated):",
            *cl_lines,
        ])

    def telemetry_payload(self) -> dict:
        """Return the controller and RIS state published to Laptop C."""
        latest = self.oob.history[-1] if self.oob.history else None
        last_decision = None
        if latest is not None:
            panel = self.panels.panels.get(latest.target_panel_id)
            applied = panel is not None and panel.config_version >= latest.config_version
            last_decision = {
                "timestamp": latest.created_ts,
                "decision": "RIS_RECONFIGURE" if applied else "RIS_UPDATE_NOT_APPLIED",
                "reason": latest.reason,
                "zone_id": latest.zone_id,
                "panel_id": ids.panel_to_label(latest.target_panel_id),
                "config": CODEBOOK.index_to_label(latest.codebook_index),
            }

        zones = {}
        for zone_id, zone in self.zones.zones.items():
            zones[zone_id] = {
                "congestion_state": zone.congestion_state,
                "queue_occupancy": zone.queue_occupancy,
                "queue_capacity": zone.queue_capacity,
                "sinr_db": zone.mean_sinr_db,
                "per": zone.per,
                "pdr": zone.pdr,
                "last_decision": zone.last_decision,
                "last_ris_update": zone.last_ris_update,
            }

        panels = []
        for panel in self.panels.panels.values():
            status = panel.command_status
            if status == "ACKED":
                status = "APPLIED"
            panels.append({
                "panel_id": ids.panel_to_label(panel.panel_id),
                "zone_id": panel.zone_id,
                "current_config": (
                    CODEBOOK.index_to_label(panel.codebook_index)
                    if panel.codebook_index is not None else None
                ),
                "config_version": panel.config_version,
                "last_update_ts": panel.last_update_ts,
                "command_status": status,
                "health_state": panel.health,
            })

        oob_metrics = dict(self.oob.stats)
        oob_metrics.update({
            "unique_commands": self.oob.stats.get("commands_issued", 0),
            "acknowledged": self.oob.stats.get("commands_acked", 0),
            "acknowledged_commands": self.oob.stats.get("commands_acked", 0),
            "timeouts": self.oob.stats.get("timeouts", 0),
            "a_control_updates_applied": self.stats.get("control_updates_applied", 0),
            "a_control_updates_rejected": self.stats.get("control_updates_rejected", 0),
            "a_ris_updates_applied": self.stats.get("ris_updates_applied", 0),
            "codebook_version": CODEBOOK.version,
            "codebook_fingerprint": CODEBOOK.fingerprint,
            "a_scheduling_updates_applied": self.stats.get(
                "scheduling_updates_applied", 0
            ),
        })
        return {
            "codebook_version": CODEBOOK.version,
            "codebook_fingerprint": CODEBOOK.fingerprint,
            "controller_status": {
                "active_policy": getattr(self.scheduler, "NAME", "UNKNOWN"),
                "ris_policy": self.ris_policy.name,
                "last_decision": last_decision,
            },
            "zones": zones,
            "ris_panels": panels,
            "oob_metrics": oob_metrics,
        }

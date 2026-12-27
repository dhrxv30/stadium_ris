"""Closed-loop decision engine for Laptop B (Stage B7).

Orchestrates the full feedback → schedule → optimize → OOB-command → evaluate cycle.
All channel evaluations and OOB exchanges are SIMULATED IN SOFTWARE.
"""

import asyncio
import logging
import time
import numpy as np
from typing import Optional, List, Dict, Callable, Awaitable
from common import ids
from common.codebook import DEFAULT as CODEBOOK

from laptop_b.zone_manager import ZoneManager, CONGESTION_CONGESTED, CONGESTION_SEVERE
from laptop_b.scheduler import CongestionScheduler, SchedulerDecision
from laptop_b.ris_channel import PanelRegistry, ChannelModelParams
from laptop_b.ris_optimizer import RISOptimizer, OptResult, OptimizerPolicy
from laptop_b.oob_controller import OOBController, OOBChannelParams, OOBCommand
from laptop_b.ris_policies import RISPPolicyController, PolicyAction


# Default stadium geometry (synthetic; configurable via constructor)
_DEFAULT_ZONE_CENTERS = {
    "Z1": np.array([0.0, 100.0, 15.0]),
    "Z2": np.array([100.0, 0.0, 20.0]),
    "Z3": np.array([0.0, -100.0, 15.0]),
    "Z4": np.array([-100.0, 0.0, 20.0]),
    "Z5": np.array([0.0, 0.0, 5.0]),
}

_DEFAULT_NLOS = {
    "Z1": False,
    "Z2": False,
    "Z3": True,    # example: Z3 has NLoS obstruction by default
    "Z4": False,
    "Z5": False,
}


class ClosedLoopEngine:
    """Implements the 12-step closed-loop workflow from the master spec.

    Step 1-3:  Laptop A generates traffic, estimates conditions (handled by A)
    Step 4:    Laptop A sends feedback to B  ← handled by ControllerB._handle_client
    Step 5-6:  B evaluates zones and runs scheduler + optimizer  ← THIS class
    Step 7-8:  B sends OOB command through simulated channel      ← THIS class
    Step 9-10: RIS model applies config; B receives simulated ACK ← THIS class
    Step 11:   Subsequent traffic evaluated with new channel      ← THIS class
    Step 12:   Laptop C records decisions (via telemetry)        ← telemetry publishing
    """

    def __init__(self,
                 zone_manager: ZoneManager,
                 scheduler: CongestionScheduler,
                 panel_registry: PanelRegistry,
                 optimizer: RISOptimizer,
                 oob_controller: OOBController,
                 logger: Optional[logging.Logger] = None,
                 closed_loop_enabled: bool = True,
                 optimize_interval_s: float = 5.0,
                 control_update_sender: Optional[
                     Callable[[dict], Awaitable[bool]]
                 ] = None,
                 ris_policy: Optional[RISPPolicyController] = None):
        self.zones = zone_manager
        self.scheduler = scheduler
        self.panels = panel_registry
        self.optimizer = optimizer
        self.oob = oob_controller
        self.log = logger or logging.getLogger("laptop_b.closed_loop")
        self.closed_loop_enabled = closed_loop_enabled
        self.optimize_interval_s = optimize_interval_s
        self.control_update_sender = control_update_sender
        self.ris_policy = ris_policy or RISPPolicyController(
            seed=optimizer.seed
        )
        self.ris_policy.configure_optimizer(optimizer)

        self._last_optimize_ts: Dict[str, float] = {}
        self._pending_opt_results: Dict[str, OptResult] = {}  # cmd_id -> OptResult
        self._loop_task: Optional[asyncio.Task] = None

    def start(self):
        """Start the background closed-loop task."""
        self._loop_task = asyncio.create_task(self._loop())

    async def stop(self):
        if self._loop_task and not self._loop_task.done():
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass

    async def _loop(self):
        """Periodic closed-loop iteration."""
        while True:
            try:
                await asyncio.sleep(self.optimize_interval_s)
                await self._iterate()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.log.error("Closed-loop iteration error: %s", exc, exc_info=True)

    async def _iterate(self):
        """One closed-loop iteration across all zones."""
        if not self.closed_loop_enabled:
            return

        # Step 5: Evaluate zones; identify zones needing action
        zones_to_act = self.zones.zones_needing_action()
        all_decisions = self.scheduler.decide_all(self.zones)

        for dec in all_decisions:
            zone = self.zones.zones.get(dec.zone_id)
            if zone:
                zone.last_decision = f"{dec.action}(w={dec.token_weight:.2f})"
                zone.last_decision_ts = dec.ts

        if self.control_update_sender:
            zone_weights = {
                decision.zone_id: decision.token_weight
                for decision in all_decisions
            }
            schedule_policy = (
                "weighted"
                if getattr(self.scheduler, "NAME", "") == "CONGESTION_AWARE"
                else "round_robin"
            )
            service_multiplier = (
                self.scheduler.policy.severe_service_multiplier
                if getattr(self.scheduler, "NAME", "") == "CONGESTION_AWARE"
                else 1.0
            )
            schedule_update = {
                "message_type": "SCHEDULING_UPDATE",
                "update_id": f"schedule-{time.time_ns()}",
                "zone_weights": zone_weights,
                "schedule_policy": schedule_policy,
                "zone_service_multipliers": {
                    decision.zone_id: (
                        service_multiplier
                        if decision.congestion_state == CONGESTION_SEVERE
                        else 1.0
                    )
                    for decision in all_decisions
                },
            }
            if not await self.control_update_sender(schedule_update):
                self.log.warning("Laptop A did not acknowledge scheduling update")

        policy_actions = self.ris_policy.plan(
            self.zones, zones_to_act, self.panels
        )
        if not policy_actions:
            self.log.debug(
                "Closed-loop policy %s produced no RIS actions",
                self.ris_policy.name,
            )
            return

        for policy_action in policy_actions:
            zone_id = policy_action.zone_id
            opt_result = None
            codebook_index = policy_action.codebook_index
            if policy_action.mode == "OPTIMIZE":
                zone = self.zones.zones[zone_id]
                opt_result = self.optimizer.optimize_zone(
                    zone_id, self.panels, current_sinr_db=zone.mean_sinr_db
                )
                if opt_result is None:
                    self.ris_policy.complete(
                        policy_action, "SKIPPED_COOLDOWN"
                    )
                    continue
                if opt_result.decision != "APPLY":
                    self.ris_policy.complete(
                        policy_action, "NO_CHANGE", opt_result.selected_codebook
                    )
                    continue
                codebook_index = opt_result.selected_codebook
                if codebook_index is None:
                    raise RuntimeError(
                        f"optimizer selected no codebook for {zone_id}"
                    )
                policy_action.decision.reason = (
                    f"{policy_action.reason}; {opt_result.reason}"
                )

            if codebook_index is None:
                raise RuntimeError(
                    f"RIS policy {self.ris_policy.name} selected no codebook for {zone_id}"
                )

            zone_panels = self.panels.by_zone(zone_id)
            if any(panel.health != "OK" for panel in zone_panels):
                self.log.warning(
                    "Skipping RIS update for %s because a zone panel is unhealthy",
                    zone_id,
                )
                self.ris_policy.complete(
                    policy_action, "PANEL_UNHEALTHY", codebook_index
                )
                continue
            if any(
                not self.oob.can_issue_command(panel.panel_id)
                for panel in zone_panels
            ):
                self.log.info(
                    "Skipping RIS update for %s while a panel command is pending",
                    zone_id,
                )
                self.ris_policy.complete(
                    policy_action, "COMMAND_PENDING", codebook_index
                )
                continue
            commands = []
            for panel in zone_panels:
                cmd = self.oob.issue_command(
                    panel_id=panel.panel_id,
                    zone_id=zone_id,
                    codebook_index=codebook_index,
                    config_version=panel.config_version + 1,
                    reason=policy_action.decision.reason,
                    opt_id=opt_result.opt_id if opt_result is not None else None,
                )
                if cmd is None:
                    self.log.warning(
                        "RIS update for %s could not reserve every panel command",
                        zone_id,
                    )
                    self.ris_policy.complete(
                        policy_action,
                        "COMMAND_RESERVATION_FAILED",
                        codebook_index,
                    )
                    break
                commands.append(cmd)

            if commands:
                asyncio.create_task(
                    self._drive_zone_commands(
                        commands, policy_action, opt_result, zone_id
                    )
                )
            elif self.ris_policy.pending_count:
                self.ris_policy.complete(
                    policy_action, "COMMAND_RESERVATION_FAILED", codebook_index
                )

    async def _drive_zone_commands(
        self,
        commands: List[OOBCommand],
        policy_action: PolicyAction,
        opt_result: Optional[OptResult],
        zone_id: str,
    ):
        """Apply a zone codebook only after all panel and Laptop A acknowledgements."""
        codebook_index = commands[0].codebook_index
        status = "FAILED"
        try:
            successes = await asyncio.gather(
                *(self.oob.transmit_and_await_ack(cmd) for cmd in commands)
            )
            if not all(successes):
                self.log.warning(
                    "RIS zone update failed OOB acknowledgement for %s", zone_id
                )
                if opt_result is not None:
                    opt_result.improved = False
                status = "OOB_FAILED"
                return

            ris_update = {
                "message_type": "RIS_STATE_UPDATE",
                "update_id": f"ris-{commands[0].cmd_id}",
                "cmd_id": commands[0].cmd_id,
                "config_version": commands[0].config_version,
                "zone_id": zone_id,
                "codebook": CODEBOOK.index_to_label(codebook_index),
                "codebook_version": CODEBOOK.version,
                "panels": [
                    {
                        "panel_id": ids.panel_to_label(cmd.target_panel_id),
                        "config_version": cmd.config_version,
                        "target_zones": [zone_id],
                        "active": True,
                    }
                    for cmd in commands
                ],
            }
            if (
                self.control_update_sender
                and not await self.control_update_sender(ris_update)
            ):
                self.log.warning(
                    "Laptop A did not apply RIS zone update %s; B state remains unchanged",
                    zone_id,
                )
                if opt_result is not None:
                    opt_result.improved = False
                status = "A_REJECTED"
                return

            for cmd in commands:
                if not self.panels.apply_config(
                    cmd.target_panel_id, cmd.codebook_index, cmd.cmd_id
                ):
                    self.log.error(
                        "Panel %s acknowledged update but could not apply it",
                        cmd.target_panel_id,
                    )
                    if opt_result is not None:
                        opt_result.improved = False
                    status = "B_APPLY_FAILED"
                    return

            status = "APPLIED"
            self.log.info(
                "Zone %s panels updated to codebook=%s (policy=%s, simulated)",
                zone_id,
                CODEBOOK.index_to_label(codebook_index),
                self.ris_policy.name,
            )
            zone = self.zones.zones.get(zone_id)
            if zone:
                zone.last_ris_update = (
                    f"cb={CODEBOOK.index_to_label(codebook_index)} "
                    f"panels={len(commands)} policy={self.ris_policy.name}"
                )
                zone.last_ris_update_ts = time.time()
            if opt_result is not None:
                self.optimizer.evaluate_post_update(
                    zone_id, opt_result, self.panels
                )
        finally:
            self.ris_policy.complete(
                policy_action, status, codebook_index
            )

    def summary_lines(self) -> List[str]:
        """Return recent closed-loop event lines for terminal display."""
        lines = []
        latest = self.optimizer.latest_results()
        for zid in sorted(latest):
            r = latest[zid]
            imp = ("improved" if r.improved else
                   "degraded" if r.improved is False else
                   "not yet evaluated")
            pre = f"{r.pre_sinr_db:.1f}dB" if r.pre_sinr_db is not None else "N/A"
            post = f"{r.post_sinr_db:.1f}dB" if r.post_sinr_db is not None else "N/A"
            lines.append(
                f"  {zid}: opt={r.decision} cb={r.selected_codebook} "
                f"SINR {pre}->{post} ({imp}) [{r.opt_id[:8]}]"
            )
        return lines if lines else ["  (no optimization results yet)"]

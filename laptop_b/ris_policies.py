"""Reproducible RIS operating policies for Laptop B."""

import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Set

from common.codebook import DEFAULT as CODEBOOK

RIS_POLICY_NAMES = (
    "neutral",
    "static_focus",
    "seeded_random",
    "cyclic_codebook",
    "sinr_greedy",
    "congestion_priority",
    "hysteretic_adaptive",
)

_SEVERITY = {
    "UNKNOWN": 0,
    "NORMAL": 1,
    "MODERATE": 2,
    "CONGESTED": 3,
    "SEVERE": 4,
}


@dataclass
class PolicyDecision:
    timestamp: float
    policy: str
    seed: int
    zone_id: str
    action: str
    selected_codebook: Optional[int]
    status: str
    reason: str


@dataclass
class PolicyAction:
    zone_id: str
    mode: str
    codebook_index: Optional[int]
    reason: str
    decision: PolicyDecision


class RISPPolicyController:
    """Choose and record one of the seven documented RIS operating policies."""

    def __init__(
        self,
        name: str = "hysteretic_adaptive",
        seed: int = 42,
        codebook_size: int = len(CODEBOOK),
    ):
        if name not in RIS_POLICY_NAMES:
            raise ValueError(
                f"unknown RIS policy {name!r}; expected one of {RIS_POLICY_NAMES}"
            )
        if codebook_size != len(CODEBOOK):
            raise ValueError(
                f"codebook_size={codebook_size} does not match shared codebook "
                f"size {len(CODEBOOK)}"
            )
        self.name = name
        self.seed = seed
        self.codebook_size = codebook_size
        self._rng = random.Random(seed)
        self._random_codebooks: Dict[str, int] = {}
        self._cycle_positions: Dict[str, int] = {}
        self._pending_zones: Set[str] = set()
        self._completed_static_zones: Set[str] = set()
        self._neutral_logged = False
        self.decision_history: List[PolicyDecision] = []

    @property
    def pending_count(self) -> int:
        return len(self._pending_zones)

    def configure_optimizer(self, optimizer) -> None:
        """Use a zero-threshold, zero-cooldown greedy search where specified."""
        if self.name in ("sinr_greedy", "congestion_priority"):
            optimizer.policy.min_sinr_gain_db = 0.0
            optimizer.policy.per_penalty_weight = 0.0
            optimizer.policy.cooldown_s = 0.0

    def plan(self, zone_manager, congested_zones, panel_registry) -> List[PolicyAction]:
        if self.name == "neutral":
            if not self._neutral_logged:
                self._record(
                    zone_id="ALL",
                    action="OFF",
                    selected_codebook=0,
                    status="NO_CHANGE",
                    reason="neutral policy keeps all RIS panels at CB_0",
                )
                self._neutral_logged = True
            return []

        if self.name in ("static_focus", "seeded_random"):
            zone_ids = [
                zone_id
                for zone_id in sorted(zone_manager.zones)
                if zone_id not in self._completed_static_zones
                and zone_id not in self._pending_zones
            ]
        elif self.name == "congestion_priority":
            zone_ids = self._priority_zones(zone_manager, congested_zones)
        else:
            zone_ids = list(congested_zones)

        actions = []
        for zone_id in zone_ids:
            if zone_id in self._pending_zones:
                continue
            panels = panel_registry.by_zone(zone_id)
            if not panels:
                self._record(
                    zone_id, "SKIP", None, "NO_PANELS",
                    "no panels are configured for this zone",
                )
                continue

            mode, codebook_index, reason = self._plan_zone(zone_id)
            if mode == "FIXED" and all(
                panel.codebook_index == codebook_index for panel in panels
            ):
                decision = self._record(
                    zone_id, "SET_CODEBOOK", codebook_index, "NO_CHANGE", reason
                )
                if self.name in ("static_focus", "seeded_random"):
                    self._completed_static_zones.add(zone_id)
                continue

            decision = self._record(
                zone_id,
                mode,
                codebook_index,
                "SELECTED",
                reason,
            )
            self._pending_zones.add(zone_id)
            actions.append(
                PolicyAction(zone_id, mode, codebook_index, reason, decision)
            )
        return actions

    def complete(
        self,
        action: PolicyAction,
        status: str,
        selected_codebook: Optional[int] = None,
    ) -> None:
        action.decision.status = status
        if selected_codebook is not None:
            action.decision.selected_codebook = selected_codebook
        self._pending_zones.discard(action.zone_id)

        if (
            self.name in ("static_focus", "seeded_random")
            and status in ("APPLIED", "NO_CHANGE")
        ):
            self._completed_static_zones.add(action.zone_id)
        elif self.name == "cyclic_codebook" and status == "APPLIED":
            current = action.codebook_index or 0
            self._cycle_positions[action.zone_id] = current % (self.codebook_size - 1)

    def _plan_zone(self, zone_id):
        if self.name == "static_focus":
            index = int(zone_id[1:])
            return "FIXED", index, f"static per-zone focus uses CB_{index}"
        if self.name == "seeded_random":
            if zone_id not in self._random_codebooks:
                self._random_codebooks[zone_id] = self._rng.randrange(
                    1, self.codebook_size
                )
            index = self._random_codebooks[zone_id]
            return "FIXED", index, f"seed {self.seed} selected fixed CB_{index}"
        if self.name == "cyclic_codebook":
            position = self._cycle_positions.get(zone_id, 0)
            index = 1 + position
            return "FIXED", index, f"cyclic policy selected CB_{index}"
        return "OPTIMIZE", None, f"{self.name} evaluates the optimizer objective"

    @staticmethod
    def _priority_zones(zone_manager, congested_zones):
        def priority(zone_id):
            zone = zone_manager.zones[zone_id]
            queue_ratio = zone.queue_ratio()
            return (
                -_SEVERITY.get(zone.congestion_state, 0),
                -(queue_ratio if queue_ratio is not None else 0.0),
                zone.pdr if zone.pdr is not None else 1.0,
                zone_id,
            )

        ordered = sorted(congested_zones, key=priority)
        return ordered[:1]

    def _record(self, zone_id, action, selected_codebook, status, reason):
        decision = PolicyDecision(
            timestamp=time.time(),
            policy=self.name,
            seed=self.seed,
            zone_id=zone_id,
            action=action,
            selected_codebook=selected_codebook,
            status=status,
            reason=reason,
        )
        self.decision_history.append(decision)
        return decision

import csv
from types import SimpleNamespace

import pytest

from common.constants import ZONE_IDS
from laptop_b.ris_channel import PanelRegistry
from laptop_b.main import parse_args
from laptop_b.report_writer import ReportWriter
from laptop_b.ris_policies import RISPPolicyController, RIS_POLICY_NAMES
from laptop_b.controller import ControllerB
from laptop_b.zone_manager import ZoneManager
from common.validation import load_config


def _build_state():
    zones = ZoneManager(ZONE_IDS, stale_after_s=30.0)
    panels = PanelRegistry.build(
        ZONE_IDS, [7, 7, 6, 6, 6], initial_codebook_index=0
    )
    return zones, panels


def _set_congestion(zones, zone_id, state, queue_ratio):
    zone = zones.zones[zone_id]
    zone.congestion_state = state
    zone.queue_occupancy = int(queue_ratio * 1000)
    zone.queue_capacity = 1000


def test_policy_catalogue_has_seven_distinct_runtime_options():
    assert len(RIS_POLICY_NAMES) == 7
    assert len(set(RIS_POLICY_NAMES)) == 7
    for name in RIS_POLICY_NAMES:
        assert RISPPolicyController(name).name == name


def test_neutral_policy_keeps_codebook_off_and_records_decision():
    zones, panels = _build_state()
    _set_congestion(zones, "Z3", "SEVERE", 0.95)
    policy = RISPPolicyController("neutral", seed=17)

    assert policy.plan(zones, ["Z3"], panels) == []
    assert policy.decision_history[0].action == "OFF"
    assert policy.decision_history[0].status == "NO_CHANGE"
    assert all(panel.codebook_index == 0 for panel in panels.panels.values())


def test_static_focus_applies_zone_codebook_once_without_congestion():
    zones, panels = _build_state()
    policy = RISPPolicyController("static_focus")

    actions = policy.plan(zones, [], panels)
    assert {action.zone_id: action.codebook_index for action in actions} == {
        f"Z{zone}": zone for zone in range(1, 6)
    }
    for action in actions:
        policy.complete(action, "APPLIED", action.codebook_index)

    assert policy.plan(zones, [], panels) == []


def test_seeded_random_assignments_are_reproducible_and_non_neutral():
    zones_a, panels_a = _build_state()
    zones_b, panels_b = _build_state()
    policy_a = RISPPolicyController("seeded_random", seed=73)
    policy_b = RISPPolicyController("seeded_random", seed=73)

    choices_a = {
        action.zone_id: action.codebook_index
        for action in policy_a.plan(zones_a, [], panels_a)
    }
    choices_b = {
        action.zone_id: action.codebook_index
        for action in policy_b.plan(zones_b, [], panels_b)
    }

    assert choices_a == choices_b
    assert all(1 <= choice < 8 for choice in choices_a.values())


def test_cyclic_policy_advances_after_a_successful_application():
    zones, panels = _build_state()
    _set_congestion(zones, "Z3", "CONGESTED", 0.8)
    policy = RISPPolicyController("cyclic_codebook")

    first = policy.plan(zones, ["Z3"], panels)[0]
    assert first.codebook_index == 1
    policy.complete(first, "APPLIED", 1)

    second = policy.plan(zones, ["Z3"], panels)[0]
    assert second.codebook_index == 2


def test_congestion_priority_selects_only_most_severe_then_fullest_zone():
    zones, panels = _build_state()
    _set_congestion(zones, "Z1", "CONGESTED", 0.99)
    _set_congestion(zones, "Z2", "SEVERE", 0.91)
    _set_congestion(zones, "Z3", "SEVERE", 0.98)
    policy = RISPPolicyController("congestion_priority")

    actions = policy.plan(zones, ["Z1", "Z2", "Z3"], panels)

    assert [action.zone_id for action in actions] == ["Z3"]
    assert actions[0].mode == "OPTIMIZE"


@pytest.mark.parametrize("name", ["sinr_greedy", "congestion_priority"])
def test_greedy_policies_remove_threshold_and_cooldown(name):
    policy = RISPPolicyController(name)
    optimizer = SimpleNamespace(
        policy=SimpleNamespace(
            min_sinr_gain_db=0.01,
            per_penalty_weight=5.0,
            cooldown_s=5.0,
        )
    )

    policy.configure_optimizer(optimizer)

    assert optimizer.policy.min_sinr_gain_db == 0.0
    assert optimizer.policy.per_penalty_weight == 0.0
    assert optimizer.policy.cooldown_s == 0.0


def test_hysteretic_policy_preserves_configured_optimizer_thresholds():
    policy = RISPPolicyController("hysteretic_adaptive")
    optimizer = SimpleNamespace(
        policy=SimpleNamespace(min_sinr_gain_db=0.25, cooldown_s=7.0)
    )

    policy.configure_optimizer(optimizer)

    assert optimizer.policy.min_sinr_gain_db == 0.25
    assert optimizer.policy.cooldown_s == 7.0


def test_unknown_policy_is_rejected():
    with pytest.raises(ValueError, match="unknown RIS policy"):
        RISPPolicyController("adaptive_magic")


def test_cli_supports_runtime_policy_selection_and_loss_injection():
    args = parse_args([
        "--ris-policy", "seeded_random",
        "--oob-loss-probability", "0.25",
    ])

    assert args.ris_policy == "seeded_random"
    assert args.oob_loss_probability == 0.25


def test_policy_decisions_are_exported_as_a_command_audit_log(tmp_path):
    zones, panels = _build_state()
    policy = RISPPolicyController("neutral", seed=17)
    policy.plan(zones, [], panels)
    writer = ReportWriter(tmp_path, "policy-log-test")

    writer.write_ris_policy_decisions(policy)

    with (tmp_path / "ris_policy_decisions.csv").open(
        newline="", encoding="utf-8"
    ) as csv_file:
        rows = list(csv.DictReader(csv_file))
    assert rows[0]["policy"] == "neutral"
    assert rows[0]["status"] == "NO_CHANGE"


def test_controller_run_reports_include_selected_policy(tmp_path):
    config = load_config("config")
    config["ris"]["operating_policy"] = "static_focus"
    controller = ControllerB(config, "report-policy-test", mode="baseline")

    controller.write_reports(tmp_path)

    with (tmp_path / "run_summary.csv").open(
        newline="", encoding="utf-8"
    ) as csv_file:
        row = next(csv.DictReader(csv_file))
    assert row["ris_policy"] == "static_focus"
    assert (tmp_path / "ris_policy_decisions.csv").is_file()

"""Evaluate all seven RIS policies over a paired, multi-seed stress scenario."""

import argparse
import asyncio
import csv
import io
import math
import statistics
import sys
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common.constants import MSG_FEEDBACK_REPORT
from common import ids
from common.codebook import DEFAULT as CODEBOOK
from common.messages import make_message
from common.validation import load_config
from laptop_a.main import LaptopASystem
from laptop_b.controller import ControllerB
from laptop_b.ris_policies import RIS_POLICY_NAMES

STRESS_ZONE = "Z3"
FEEDBACK_STIMULUS = "synthetic_severe_Z3_feedback"
RESULT_FIELDS = [
    "policy",
    "seed",
    "stress_scenario",
    "feedback_stimulus",
    "oob_loss_probability",
    "requested_duration_s",
    "simulated_duration_s",
    "packet_budget_per_tick",
    "rate_multiplier",
    "generated",
    "delivered",
    "dropped",
    "pending",
    "final_outcomes",
    "pdr_final_outcomes",
    "loss_ratio_final_outcomes",
    "mean_latency_ms",
    "goodput_bps_simulated",
    "scheduling_updates_applied",
    "ris_updates_applied",
    "oob_commands_issued",
    "oob_commands_acked",
    "oob_commands_failed",
]
POLICY_DECISION_FIELDS = [
    "policy", "seed", "timestamp", "zone_id", "action", "selected_codebook",
    "status", "reason",
]
OOB_COMMAND_FIELDS = [
    "policy", "seed", "cmd_id", "panel_id", "zone_id", "codebook",
    "status", "retry_count", "reason", "last_error",
]


def _stress_feedback(run_id: str, sequence: int) -> dict:
    now = time.time()
    return make_message(
        MSG_FEEDBACK_REPORT,
        "A",
        "B",
        run_id,
        {
            "seq": sequence,
            "window_start": now - 1.0,
            "window_end": now,
            "queue_occupancy": 950,
            "queue_capacity": 1000,
            "generated": 100,
            "delivered": 50,
            "dropped": 50,
            "mean_sinr_db": 4.0,
            "per": 0.5,
            "traffic_rate_pps": 5000.0,
        },
        zone_id=STRESS_ZONE,
    )


async def _run_policy_async(
    policy: str,
    seed: int,
    duration_s: float,
    packet_budget: int,
    rate_multiplier: float,
    oob_loss_probability: float,
):
    run_id = f"ris-policy-{policy}-s{seed}"
    config = load_config(str(ROOT / "config"))
    config["network"]["run"]["seed"] = seed
    config["ris"]["operating_policy"] = policy

    with tempfile.TemporaryDirectory() as export_dir:
        with redirect_stdout(io.StringIO()):
            system_a = LaptopASystem(
                mode="standalone",
                total_devices=5000,
                num_zones=5,
                packet_budget_per_tick=packet_budget,
                rate_multiplier=rate_multiplier,
                export_dir=export_dir,
                telemetry_port=0,
                show_dashboard=False,
                run_id=run_id,
                random_seed=seed,
            )
        controller = ControllerB(config, run_id, mode="listen")
        controller.oob.params.delay_s = 0.001
        controller.oob.params.timeout_s = 0.1
        controller.oob.params.retry_limit = 2
        controller.oob.params.loss_probability = oob_loss_probability
        applied_updates = []

        async def apply_update(message):
            acknowledgement = system_a._apply_control_update(message)
            if acknowledgement.get("status") == "applied":
                applied_updates.append(message["message_type"])
                return True
            return False

        controller.closed_loop.control_update_sender = apply_update
        try:
            for sequence in (1, 2):
                status, reason = controller.zones.process_feedback(
                    _stress_feedback(run_id, sequence)
                )
                if status != "ACCEPTED":
                    raise RuntimeError(
                        f"stress feedback rejected for {policy}, seed {seed}: {reason}"
                    )

            await controller.closed_loop._iterate()
            deadline = asyncio.get_running_loop().time() + 10.0
            while controller.ris_policy.pending_count:
                if asyncio.get_running_loop().time() >= deadline:
                    raise TimeoutError(
                        f"{policy} policy actions did not finish for seed {seed}"
                    )
                await asyncio.sleep(0.005)

            ticks = max(1, round(duration_s * system_a.tick_rate_hz))
            simulated_duration_s = ticks * system_a.dt
            for _ in range(ticks):
                system_a.step()
            balanced, accounting = system_a.metrics.verify_accounting()
            if not balanced:
                raise RuntimeError(f"packet accounting failed: {accounting}")
            snapshot = system_a.metrics.snapshot()
        finally:
            with redirect_stdout(io.StringIO()):
                system_a.shutdown()

    global_metrics = snapshot["global"]
    row = {
        "policy": policy,
        "seed": seed,
        "stress_scenario": "single-zone-queue-and-loss-stress",
        "feedback_stimulus": FEEDBACK_STIMULUS,
        "oob_loss_probability": oob_loss_probability,
        "requested_duration_s": duration_s,
        "simulated_duration_s": simulated_duration_s,
        "packet_budget_per_tick": packet_budget,
        "rate_multiplier": rate_multiplier,
        "generated": global_metrics["pdu_generated"],
        "delivered": global_metrics["pdu_delivered"],
        "dropped": global_metrics["pdu_dropped"],
        "pending": global_metrics["pdu_pending"],
        "final_outcomes": global_metrics["pdu_final_outcomes"],
        "pdr_final_outcomes": global_metrics["pdr"],
        "loss_ratio_final_outcomes": global_metrics["loss_ratio"],
        "mean_latency_ms": global_metrics["latency"]["mean_ms"],
        "payload_bytes_delivered": global_metrics["payload_bytes_delivered"],
        "goodput_bps_simulated": round(
            global_metrics["payload_bytes_delivered"] * 8 / simulated_duration_s
        ),
        "scheduling_updates_applied": applied_updates.count("SCHEDULING_UPDATE"),
        "ris_updates_applied": applied_updates.count("RIS_STATE_UPDATE"),
        "oob_commands_issued": controller.oob.stats["commands_issued"],
        "oob_commands_acked": controller.oob.stats["commands_acked"],
        "oob_commands_failed": controller.oob.stats["commands_failed"],
        "policy_decisions": list(controller.ris_policy.decision_history),
        "oob_commands": controller.oob.all_commands(),
    }
    return row


def _paired_summary(rows):
    by_policy_seed = {
        (row["policy"], int(row["seed"])): row for row in rows
    }
    seeds = sorted({int(row["seed"]) for row in rows})
    neutral = {
        seed: by_policy_seed[("neutral", seed)]["pdr_final_outcomes"]
        for seed in seeds
    }
    summary = []
    for policy in RIS_POLICY_NAMES:
        policy_rows = [by_policy_seed[(policy, seed)] for seed in seeds]
        pdr_values = [row["pdr_final_outcomes"] for row in policy_rows]
        goodput_values = [row["goodput_bps_simulated"] for row in policy_rows]
        paired_deltas = [
            row["pdr_final_outcomes"] - neutral[int(row["seed"])]
            for row in policy_rows
        ]
        summary.append({
            "policy": policy,
            "seed_count": len(seeds),
            "mean_pdr": statistics.mean(pdr_values),
            "stdev_pdr": statistics.stdev(pdr_values) if len(seeds) > 1 else 0.0,
            "mean_goodput_bps_simulated": statistics.mean(goodput_values),
            "mean_pdr_delta_vs_neutral": statistics.mean(paired_deltas),
            "adaptive_beats_neutral_by_mean_pdr": (
                statistics.mean(paired_deltas) > 0.0
                if policy == "hysteretic_adaptive" else ""
            ),
        })
    return summary


def _write_rows(path: Path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(
            csv_file, fieldnames=fieldnames, lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def _export_logs(output_dir: Path, rows):
    policy_decisions = []
    commands = []
    for row in rows:
        for decision in row["policy_decisions"]:
            policy_decisions.append({
                "policy": decision.policy,
                "seed": decision.seed,
                "timestamp": f"{decision.timestamp:.6f}",
                "zone_id": decision.zone_id,
                "action": decision.action,
                "selected_codebook": (
                    CODEBOOK.index_to_label(decision.selected_codebook)
                    if decision.selected_codebook is not None else ""
                ),
                "status": decision.status,
                "reason": decision.reason,
            })
        for command in row["oob_commands"]:
            commands.append({
                "policy": row["policy"],
                "seed": row["seed"],
                "cmd_id": command.cmd_id,
                "panel_id": ids.panel_to_label(command.target_panel_id),
                "zone_id": command.zone_id,
                "codebook": CODEBOOK.index_to_label(command.codebook_index),
                "status": command.status.value,
                "retry_count": command.retry_count,
                "reason": command.reason,
                "last_error": command.last_error or "",
            })
    _write_rows(
        output_dir / "policy_decisions.csv",
        POLICY_DECISION_FIELDS,
        policy_decisions,
    )
    _write_rows(output_dir / "oob_commands.csv", OOB_COMMAND_FIELDS, commands)


def run_evaluation(
    seed_start: int,
    seed_count: int,
    duration_s: float,
    packet_budget: int,
    rate_multiplier: float,
    oob_loss_probability: float,
    output_dir: Path,
):
    if seed_count < 5:
        raise ValueError("multi-seed evaluation requires at least five seeds")
    if (
        seed_start < 0
        or seed_count < 1
        or not math.isfinite(duration_s)
        or duration_s <= 0
        or packet_budget <= 0
        or not math.isfinite(rate_multiplier)
        or rate_multiplier < 0
    ):
        raise ValueError(
            "seed count, duration and packet budget must be positive; "
            "rate multiplier must be non-negative"
        )
    if not 0.0 <= oob_loss_probability <= 1.0:
        raise ValueError("OOB loss probability must be within 0..1")

    rows = []
    for seed in range(seed_start, seed_start + seed_count):
        for policy in RIS_POLICY_NAMES:
            print(f"Running policy={policy}, seed={seed}")
            row = asyncio.run(
                _run_policy_async(
                    policy,
                    seed,
                    duration_s,
                    packet_budget,
                    rate_multiplier,
                    oob_loss_probability,
                )
            )
            rows.append(row)

    summary = _paired_summary(rows)
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_rows(
        output_dir / "policy_runs.csv",
        RESULT_FIELDS,
        [
            {key: value for key, value in row.items() if key in RESULT_FIELDS}
            for row in rows
        ],
    )
    _write_rows(output_dir / "policy_summary.csv", list(summary[0]), summary)
    _export_logs(output_dir, rows)

    adaptive = next(
        item for item in summary if item["policy"] == "hysteretic_adaptive"
    )
    print(
        "Adaptive mean PDR delta vs neutral: "
        f"{adaptive['mean_pdr_delta_vs_neutral']:.6f} "
        f"({'beats' if adaptive['adaptive_beats_neutral_by_mean_pdr'] else 'does not beat'} "
        "neutral in this sample)"
    )
    print(f"Wrote policy evaluation outputs to {output_dir}")
    return rows, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-start", type=int, default=1)
    parser.add_argument(
        "--seed-count",
        type=int,
        default=5,
        help="number of paired seeds (minimum 5)",
    )
    parser.add_argument("--duration", type=float, default=3.0)
    parser.add_argument("--packet-budget", type=int, default=300)
    parser.add_argument("--rate-multiplier", type=float, default=4.0)
    parser.add_argument("--oob-loss-probability", type=float, default=0.0)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "results" / "ris_policies",
    )
    args = parser.parse_args(argv)
    if args.seed_count < 5:
        parser.error("multi-seed evaluation requires at least five seeds")
    if (
        args.seed_start < 0
        or not math.isfinite(args.duration)
        or args.duration <= 0
        or args.packet_budget <= 0
        or not math.isfinite(args.rate_multiplier)
        or args.rate_multiplier < 0
    ):
        parser.error(
            "seed start must be non-negative; duration and packet budget positive; "
            "rate multiplier non-negative"
        )
    if not 0.0 <= args.oob_loss_probability <= 1.0:
        parser.error("OOB loss probability must be within 0..1")
    run_evaluation(
        args.seed_start,
        args.seed_count,
        args.duration,
        args.packet_budget,
        args.rate_multiplier,
        args.oob_loss_probability,
        args.output_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

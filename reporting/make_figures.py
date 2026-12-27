"""Generate policy-comparison figures from paired RIS policy-run CSV data."""

import argparse
import csv
import math
import statistics
from pathlib import Path
from typing import Dict, List

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

from laptop_b.ris_policies import RIS_POLICY_NAMES

REQUIRED_FIELDS = {
    "policy",
    "seed",
    "stress_scenario",
    "feedback_stimulus",
    "oob_loss_probability",
    "simulated_duration_s",
    "pdr_final_outcomes",
    "goodput_bps_simulated",
}


def load_policy_runs(path: Path) -> List[dict]:
    """Load and validate complete, paired policy results without imputing data."""
    if not path.is_file():
        raise FileNotFoundError(f"policy-run CSV does not exist: {path}")

    with path.open(newline="", encoding="utf-8-sig") as csv_file:
        reader = csv.DictReader(csv_file)
        fields = set(reader.fieldnames or ())
        missing_fields = REQUIRED_FIELDS - fields
        if missing_fields:
            raise ValueError(
                f"{path} is missing required fields: {', '.join(sorted(missing_fields))}"
            )
        rows = list(reader)

    if not rows:
        raise ValueError(f"policy-run CSV contains no rows: {path}")

    seen = set()
    seed_sets = {policy: set() for policy in RIS_POLICY_NAMES}
    for row_number, row in enumerate(rows, start=2):
        policy = row["policy"]
        if policy not in seed_sets:
            raise ValueError(f"unknown policy {policy!r} on CSV row {row_number}")
        try:
            seed = int(row["seed"])
            pdr = float(row["pdr_final_outcomes"])
            goodput = float(row["goodput_bps_simulated"])
            duration = float(row["simulated_duration_s"])
            oob_loss = float(row["oob_loss_probability"])
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"invalid numeric data on CSV row {row_number}: {exc}"
            ) from exc

        values = (seed, pdr, goodput, duration, oob_loss)
        if not all(math.isfinite(value) for value in values):
            raise ValueError(f"non-finite numeric data on CSV row {row_number}")
        if seed < 0 or not 0.0 <= pdr <= 1.0 or goodput < 0 or duration <= 0:
            raise ValueError(f"out-of-range result data on CSV row {row_number}")
        if not 0.0 <= oob_loss <= 1.0:
            raise ValueError(f"invalid OOB loss probability on CSV row {row_number}")

        key = (policy, seed)
        if key in seen:
            raise ValueError(f"duplicate policy/seed result on CSV row {row_number}")
        seen.add(key)
        seed_sets[policy].add(seed)
        row["seed"] = seed
        row["pdr_final_outcomes"] = pdr
        row["goodput_bps_simulated"] = goodput
        row["simulated_duration_s"] = duration
        row["oob_loss_probability"] = oob_loss

    expected_seeds = seed_sets[RIS_POLICY_NAMES[0]]
    if len(expected_seeds) < 5:
        raise ValueError(
            "reporting requires at least five paired seeds for every RIS policy"
        )
    for policy, seeds in seed_sets.items():
        if not seeds:
            raise ValueError(f"policy-run CSV has no rows for {policy!r}")
        if seeds != expected_seeds:
            raise ValueError(
                f"policy {policy!r} does not have the same seed set as neutral"
            )

    scenarios = {row["stress_scenario"].strip() for row in rows}
    stimuli = {row["feedback_stimulus"].strip() for row in rows}
    oob_loss_values = {row["oob_loss_probability"] for row in rows}
    if (
        len(scenarios) != 1
        or "" in scenarios
        or len(stimuli) != 1
        or "" in stimuli
        or len(oob_loss_values) != 1
    ):
        raise ValueError("policy runs must use one scenario, stimulus, and OOB loss")
    return rows


def summarize_policy_runs(rows: List[dict]) -> List[dict]:
    """Compute per-policy aggregates and paired PDR deltas against neutral."""
    by_policy = {
        policy: [row for row in rows if row["policy"] == policy]
        for policy in RIS_POLICY_NAMES
    }
    neutral_by_seed = {
        row["seed"]: row["pdr_final_outcomes"]
        for row in by_policy["neutral"]
    }
    summaries = []
    for policy in RIS_POLICY_NAMES:
        policy_rows = by_policy[policy]
        pdr_values = [row["pdr_final_outcomes"] for row in policy_rows]
        goodput_values = [row["goodput_bps_simulated"] for row in policy_rows]
        paired_deltas = [
            row["pdr_final_outcomes"] - neutral_by_seed[row["seed"]]
            for row in policy_rows
        ]
        summaries.append({
            "policy": policy,
            "seed_count": len(policy_rows),
            "mean_pdr": statistics.mean(pdr_values),
            "stdev_pdr": statistics.stdev(pdr_values),
            "mean_goodput_bps_simulated": statistics.mean(goodput_values),
            "mean_pdr_delta_vs_neutral": statistics.mean(paired_deltas),
            "stdev_pdr_delta_vs_neutral": statistics.stdev(paired_deltas),
        })
    return summaries


def make_policy_figures(input_csv: Path, output_dir: Path) -> Dict[str, Path]:
    """Create PDR, goodput, and paired-delta charts from validated run rows."""
    rows = load_policy_runs(input_csv)
    summary = summarize_policy_runs(rows)
    output_dir.mkdir(parents=True, exist_ok=True)
    labels = [item["policy"].replace("_", "\n") for item in summary]
    scenario = rows[0]["stress_scenario"].replace("-", " ")
    seed_count = summary[0]["seed_count"]
    output = {}

    figure, axis = plt.subplots(figsize=(11, 5.5), constrained_layout=True)
    axis.bar(
        labels,
        [item["mean_pdr"] for item in summary],
        yerr=[item["stdev_pdr"] for item in summary],
        capsize=4,
        color="#3478b8",
    )
    axis.set_ylim(0, 1)
    axis.set_ylabel("PDR (fraction of terminal outcomes)")
    axis.set_title(f"Mean PDR by RIS policy — {scenario} (n={seed_count} seeds)")
    axis.grid(axis="y", alpha=0.25)
    figure.text(
        0.5, 0.005, "Mean +/- sample SD; simulated outcomes, not RF measurements.",
        ha="center", fontsize=9,
    )
    output["pdr"] = output_dir / "policy_pdr.png"
    figure.savefig(output["pdr"], dpi=160)
    plt.close(figure)

    figure, axis = plt.subplots(figsize=(11, 5.5), constrained_layout=True)
    goodput_mbps = [
        item["mean_goodput_bps_simulated"] / 1_000_000 for item in summary
    ]
    axis.bar(labels, goodput_mbps, color="#3a9d72")
    axis.set_ylabel("Mean simulated goodput (Mbit/s)")
    axis.set_title(f"Mean simulated goodput by RIS policy (n={seed_count} seeds)")
    axis.grid(axis="y", alpha=0.25)
    figure.text(
        0.5, 0.005, "Mean across paired seeds; not measured link throughput.",
        ha="center", fontsize=9,
    )
    output["goodput"] = output_dir / "policy_goodput.png"
    figure.savefig(output["goodput"], dpi=160)
    plt.close(figure)

    figure, axis = plt.subplots(figsize=(11, 5.5), constrained_layout=True)
    deltas = [item["mean_pdr_delta_vs_neutral"] for item in summary]
    delta_errors = [item["stdev_pdr_delta_vs_neutral"] for item in summary]
    axis.bar(labels, deltas, yerr=delta_errors, capsize=4, color="#8056a8")
    axis.axhline(0, color="#444444", linewidth=1)
    axis.set_ylabel("Paired mean PDR difference vs neutral")
    axis.set_title(f"Per-seed PDR delta vs neutral (n={seed_count} seeds)")
    axis.grid(axis="y", alpha=0.25)
    figure.text(
        0.5, 0.005, "Mean paired delta +/- sample SD; positive values favor the policy.",
        ha="center", fontsize=9,
    )
    output["paired_delta"] = output_dir / "policy_pdr_delta.png"
    figure.savefig(output["paired_delta"], dpi=160)
    plt.close(figure)
    return output


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("results/ris_policies/policy_runs.csv"),
        help="paired policy-run CSV produced by evaluate_ris_policies.py",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("results/reporting"))
    args = parser.parse_args(argv)
    try:
        figures = make_policy_figures(args.input, args.output_dir)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    for name, path in figures.items():
        print(f"Wrote {name} figure: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import pytest

from laptop_b.ris_policies import RIS_POLICY_NAMES
from scripts.evaluate_ris_policies import _paired_summary, run_evaluation


def _paired_rows():
    rows = []
    for seed in range(1, 6):
        neutral_pdr = 0.90 + seed / 1000.0
        for policy in RIS_POLICY_NAMES:
            pdr = neutral_pdr + (0.02 if policy == "hysteretic_adaptive" else 0.0)
            rows.append({
                "policy": policy,
                "seed": seed,
                "pdr_final_outcomes": pdr,
                "goodput_bps_simulated": 1000 + seed,
            })
    return rows


def test_policy_summary_uses_paired_seed_deltas_against_neutral():
    summary = _paired_summary(_paired_rows())
    adaptive = next(
        row for row in summary if row["policy"] == "hysteretic_adaptive"
    )

    assert adaptive["seed_count"] == 5
    assert adaptive["mean_pdr_delta_vs_neutral"] == pytest.approx(0.02)
    assert adaptive["adaptive_beats_neutral_by_mean_pdr"] is True


def test_policy_evaluation_refuses_fewer_than_five_seeds(tmp_path):
    with pytest.raises(ValueError, match="at least five seeds"):
        run_evaluation(
            seed_start=1,
            seed_count=4,
            duration_s=1.0,
            packet_budget=100,
            rate_multiplier=1.0,
            oob_loss_probability=0.0,
            output_dir=tmp_path,
        )

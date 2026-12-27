import csv

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from laptop_b.ris_policies import RIS_POLICY_NAMES
from reporting.make_figures import load_policy_runs, make_policy_figures
from reporting.make_ppt import build_report


def _write_policy_csv(path, seeds=range(1, 6)):
    fields = (
        "policy",
        "seed",
        "stress_scenario",
        "feedback_stimulus",
        "oob_loss_probability",
        "simulated_duration_s",
        "pdr_final_outcomes",
        "goodput_bps_simulated",
    )
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields)
        writer.writeheader()
        for seed in seeds:
            for policy_index, policy in enumerate(RIS_POLICY_NAMES):
                writer.writerow({
                    "policy": policy,
                    "seed": seed,
                    "stress_scenario": "single-zone-queue-and-loss-stress",
                    "feedback_stimulus": "synthetic_severe_Z3_feedback",
                    "oob_loss_probability": 0.0,
                    "simulated_duration_s": 3.0,
                    "pdr_final_outcomes": 0.03 + seed / 1000 + policy_index / 1000,
                    "goodput_bps_simulated": 1_000_000 + seed * 1000,
                })


def test_reporting_rejects_incomplete_seed_or_policy_input(tmp_path):
    input_csv = tmp_path / "policy_runs.csv"
    _write_policy_csv(input_csv, seeds=range(1, 5))

    with pytest.raises(ValueError, match="at least five paired seeds"):
        load_policy_runs(input_csv)


def test_one_command_pipeline_outputs_figures_and_powerpoint(tmp_path):
    input_csv = tmp_path / "policy_runs.csv"
    output_dir = tmp_path / "report"
    _write_policy_csv(input_csv)

    figures = make_policy_figures(input_csv, output_dir)
    assert set(figures) == {"pdr", "goodput", "paired_delta"}
    assert all(path.is_file() and path.stat().st_size > 0 for path in figures.values())

    report_path = build_report(input_csv, output_dir)
    presentation = Presentation(report_path)
    assert report_path.is_file()
    assert len(presentation.slides) == 5
    assert "Highest mean PDR" in " ".join(
        shape.text
        for shape in presentation.slides[4].shapes
        if getattr(shape, "has_text_frame", False)
    )
    assert sum(
        shape.shape_type == MSO_SHAPE_TYPE.PICTURE
        for shape in presentation.slides[2].shapes
    ) == 1


def test_reporting_rejects_duplicate_policy_seed_rows(tmp_path):
    input_csv = tmp_path / "policy_runs.csv"
    _write_policy_csv(input_csv)
    with input_csv.open(newline="", encoding="utf-8") as csv_file:
        rows = list(csv.DictReader(csv_file))
    duplicate = rows[0]
    with input_csv.open("a", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=rows[0].keys())
        writer.writerow(duplicate)

    with pytest.raises(ValueError, match="duplicate policy/seed"):
        load_policy_runs(input_csv)

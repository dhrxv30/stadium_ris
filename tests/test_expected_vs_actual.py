import csv

from validation.expected_vs_actual import build_checks, write_outputs
from validation.paper_references import PAPER_REFERENCES, render_reference_markdown


def test_independent_analytical_checks_match_codebook_and_channel_models():
    checks = build_checks()

    assert len([check for check in checks if check.group == "codebook_formula"]) == 40
    assert all(
        check.status == "PASS"
        for check in checks
        if check.group != "paper_comparison"
    )
    paper_checks = [
        check for check in checks
        if check.group == "paper_comparison"
    ]
    assert len(paper_checks) == 5
    assert next(
        check for check in paper_checks
        if check.check_id == "paper_feedback_reduction_at_fdt0p3"
    ).status == "PASS"
    assert all(check.status == "PASS" for check in checks)


def test_validation_writes_csv_markdown_and_headless_png(tmp_path):
    outputs = write_outputs(build_checks(), tmp_path)

    assert outputs["status"] == "PASS"
    assert outputs["csv"].is_file()
    assert outputs["report"].is_file()
    assert outputs["figure"].is_file()
    assert outputs["figure"].stat().st_size > 0
    with outputs["csv"].open(encoding="utf-8", newline="") as csv_file:
        rows = list(csv.DictReader(csv_file))
    assert all(row["status"] == "PASS" for row in rows)
    report = outputs["report"].read_text(encoding="utf-8")
    assert "Supplied-paper comparison" in report
    assert "not required for project validation" in report
    assert "numerical gains are computed from its canonical codebook" in report
    assert "Reference mapping" in report
    assert "conceptual alignment" in report
    assert len(PAPER_REFERENCES) == 11
    assert outputs["references"].is_file()
    assert "arXiv:" in outputs["references"].read_text(encoding="utf-8")
    assert len([
        line for line in render_reference_markdown().splitlines()
        if line.startswith("| ")
        and not line.startswith("| ID ")
        and not line.startswith("|---")
    ]) == 11

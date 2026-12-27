from pathlib import Path
import unittest

from metrics.metric_definitions import METRIC_DEFINITIONS, METRICS_BY_ID, render_markdown


class TestMetricDefinitions(unittest.TestCase):
    def test_definitions_have_unique_ids_and_complete_metadata(self):
        ids = [definition.metric_id for definition in METRIC_DEFINITIONS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), set(METRICS_BY_ID))
        for definition in METRIC_DEFINITIONS:
            self.assertTrue(definition.fields)
            self.assertTrue(definition.formula)
            self.assertTrue(definition.unit)
            self.assertTrue(definition.scope)
            self.assertTrue(definition.source)

    def test_required_reported_metrics_are_catalogued(self):
        fields = {
            field
            for definition in METRIC_DEFINITIONS
            for field in definition.fields
        }
        self.assertTrue({
            "pdr", "pdr_pct", "loss_ratio", "plr_pct", "queue_occupancy_pct",
            "sinr_db", "estimated_per", "mean_latency_ms", "throughput_bps",
            "oob_ack_ratio_pct", "goodput_bps_simulated",
            "mean_pdr_delta_vs_neutral", "ul_pending", "dl_pending",
            "dropped_pdus", "queue_occupancy_pdus", "latency_ms_simulated",
            "mean_lat_ms", "p50_lat_ms", "p99_latency_ms", "last_per",
            "oob_commands_issued", "scheduling_updates_applied",
            "packet_budget_per_tick", "rate_multiplier", "seed_count",
            "metric", "value", "expected_value", "actual_value", "tolerance",
        }.issubset(fields))

    def test_checked_in_document_matches_registry(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(
            (root / "docs" / "metrics.md").read_text(encoding="utf-8"),
            render_markdown(),
        )


if __name__ == "__main__":
    unittest.main()

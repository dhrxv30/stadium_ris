import tempfile
import unittest
from pathlib import Path

from laptop_c.dashboard.render import render_dashboard_png
from laptop_c.supervisor import Supervisor


class TestHeadlessDashboardRender(unittest.TestCase):
    def test_renders_png_from_supervisor_view_without_tk(self):
        supervisor = Supervisor(run_id="headless-render", random_seed=11)
        supervisor.process_telemetry_a(
            {
                "traffic_summary": {
                    "uplink": {
                        "generated": 20, "delivered": 18, "dropped": 2,
                        "pending": 0, "timed_out": 0,
                    },
                    "downlink": {
                        "generated": 10, "delivered": 9, "dropped": 1,
                        "pending": 0, "timed_out": 0,
                    },
                },
                "zones": {
                    "Z1": {
                        "queue_occupancy": 5, "queue_capacity": 100,
                        "sinr_db": 12.5, "estimated_per": 0.1,
                    }
                },
                "metrics": {
                    "mean_latency_ms": 14.0, "throughput_bps": 8000,
                },
            },
            ts=1_729_700_000.0,
        )
        supervisor._last_tick_mono = 0.0
        supervisor.tick(min_interval_s=0.0)
        view = supervisor.get_view()

        with tempfile.TemporaryDirectory() as output_dir:
            output = render_dashboard_png(
                view, Path(output_dir) / "dashboard.png"
            )
            content = output.read_bytes()

        self.assertEqual(content[:8], b"\x89PNG\r\n\x1a\n")
        self.assertGreater(len(content), 10_000)
        self.assertEqual(len(view["snapshot"]["panels"]), 32)

    def test_rejects_non_supervisor_view(self):
        with tempfile.TemporaryDirectory() as output_dir:
            with self.assertRaises(ValueError):
                render_dashboard_png({}, Path(output_dir) / "invalid.png")


if __name__ == "__main__":
    unittest.main()

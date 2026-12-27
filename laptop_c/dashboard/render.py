"""Headless PNG rendering for a Laptop C supervisor view."""

import argparse
import json
import math
from pathlib import Path
from typing import Dict, Optional

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Ellipse


_ZONE_COLORS = {
    "Z1": "#1a73e8",
    "Z2": "#1e8e3e",
    "Z3": "#f9ab00",
    "Z4": "#129eaf",
    "Z5": "#9334e6",
}


def _plot_series(ax, series, label, color, scale=1.0):
    if series and any(value is not None for _timestamp, value in series):
        ax.plot(
            list(range(len(series))),
            [
                value * scale if value is not None else math.nan
                for _timestamp, value in series
            ],
            label=label,
            color=color,
            linewidth=1.8,
        )
        return True
    return False


def _setup_axis(ax, title: str, ylabel: str) -> None:
    ax.set_title(title, loc="left", fontsize=10, fontweight="bold")
    ax.set_ylabel(ylabel, fontsize=8)
    ax.grid(True, color="#e8eaed", linewidth=0.7)
    ax.tick_params(labelsize=8)


def render_dashboard_png(view: Dict, output_path) -> Path:
    """Render a dashboard snapshot to PNG without opening a GUI window."""
    if not isinstance(view, dict) or not isinstance(view.get("snapshot"), dict):
        raise ValueError("view must contain a snapshot mapping")
    snapshot = view["snapshot"]
    history = view.get("history", {})
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    fig = Figure(figsize=(14, 12), dpi=140, facecolor="#f8f9fa")
    FigureCanvasAgg(fig)
    axes = fig.subplots(4, 2)
    fig.subplots_adjust(
        left=0.06, right=0.97, top=0.91, bottom=0.07,
        hspace=0.48, wspace=0.22,
    )
    run_id = snapshot.get("run_id") or "N/A"
    fig.suptitle(
        f"Stadium RIS Supervisor — Run {run_id}",
        x=0.06, y=0.97, ha="left", fontsize=16, fontweight="bold",
    )
    fig.text(
        0.06, 0.935,
        f"Elapsed {_fmt(snapshot.get('elapsed_s'), '.1f', ' s')}  |  "
        f"Seed {snapshot.get('random_seed') if snapshot.get('random_seed') is not None else 'N/A'}  |  "
        f"{len(snapshot.get('panels', {}))} virtual panels",
        fontsize=9, color="#5f6368",
    )

    # Catwalk ring and live panel state colors.
    ring_ax = axes[0, 0]
    _setup_axis(ring_ax, "Virtual catwalk ring / 32-panel state", "")
    ring_ax.set_aspect("equal")
    ring_ax.axis("off")
    ring_ax.add_patch(
        Ellipse(
            (0, 0), 2.0, 1.2, fill=False, edgecolor="#9aa0a6",
            linewidth=1.5, linestyle="--",
        )
    )
    panels = snapshot.get("panels", {})
    for index in range(1, 33):
        panel_id = f"P{index}"
        panel = panels.get(panel_id, {})
        angle = -math.pi / 2 + 2.0 * math.pi * (index - 1) / 32
        x, y = math.cos(angle), 0.6 * math.sin(angle)
        status = str(panel.get("command_status", "IDLE")).upper()
        health = str(panel.get("health_state", "OK")).upper()
        if status == "FAILED" or health == "OFFLINE":
            color = "#d93025"
        elif status == "PENDING":
            color = "#f9ab00"
        elif health == "DEGRADED":
            color = "#e8710a"
        elif panel.get("current_config", "CB_0") != "CB_0" or status == "APPLIED":
            color = "#1e8e3e"
        else:
            color = "#9aa0a6"
        ring_ax.scatter([x], [y], s=28, color=color, edgecolors="white", linewidths=0.6)
        if index % 4 == 1 or panel.get("current_config", "CB_0") != "CB_0":
            ring_ax.text(x * 1.1, y * 1.1, panel_id, fontsize=6, ha="center")
    ring_ax.text(0, 0.05, "SIMULATED", fontsize=9, ha="center", color="#5f6368")
    ring_ax.set_xlim(-1.35, 1.35)
    ring_ax.set_ylim(-0.9, 0.9)

    # Zone state table.
    zone_ax = axes[0, 1]
    zone_ax.axis("off")
    zone_ax.set_title("Zone state", loc="left", fontsize=10, fontweight="bold")
    zone_rows = []
    zones = snapshot.get("zones", {})
    for zone_id in ("Z1", "Z2", "Z3", "Z4", "Z5"):
        zone = zones.get(zone_id, {})
        zone_rows.append([
            zone_id,
            _fmt(zone.get("pdr_pct"), ".1f", "%"),
            _fmt(zone.get("queue_occupancy")),
            _fmt(zone.get("queue_capacity")),
            _fmt(zone.get("sinr_db"), ".1f", " dB"),
            _fmt(zone.get("estimated_per"), ".3f"),
            str(zone.get("congestion_state", "N/A")),
        ])
    zone_table = zone_ax.table(
        cellText=zone_rows,
        colLabels=["Zone", "PDR", "Queue", "Capacity", "SINR", "PER", "State"],
        loc="center",
        cellLoc="center",
    )
    zone_table.auto_set_font_size(False)
    zone_table.set_fontsize(7)
    zone_table.scale(1.0, 1.6)

    # Global delivery and loss histories.
    ax = axes[1, 0]
    _setup_axis(ax, "Delivery and recent loss", "%")
    has_data = _plot_series(ax, history.get("pdr", []), "PDR", "#1e8e3e")
    has_data |= _plot_series(
        ax, history.get("rolling_plr", []), "Rolling PLR (10 s)", "#d93025"
    )
    ax.set_ylim(0, 100)
    if has_data:
        ax.legend(fontsize=7)
    else:
        ax.text(0.5, 0.5, "N/A", transform=ax.transAxes, ha="center", color="#80868b")

    # Queue occupancy by zone.
    ax = axes[1, 1]
    _setup_axis(ax, "Queue occupancy by zone", "%")
    has_data = False
    for zone_id, series in history.get("queue_pct", {}).items():
        has_data |= _plot_series(
            ax, series, zone_id, _ZONE_COLORS.get(zone_id, "#5f6368")
        )
    ax.set_ylim(0, 100)
    if has_data:
        ax.legend(fontsize=7, ncol=3)
    else:
        ax.text(0.5, 0.5, "N/A", transform=ax.transAxes, ha="center", color="#80868b")

    # SINR and model-estimated PER by zone.
    for ax, history_key, title, unit, scale in (
        (axes[2, 0], "sinr", "Modeled SINR by zone", "dB", 1.0),
        (axes[2, 1], "per", "Estimated PER by zone", "%", 100.0),
    ):
        _setup_axis(ax, title, unit)
        has_data = False
        for zone_id, series in history.get(history_key, {}).items():
            has_data |= _plot_series(
                ax, series, zone_id, _ZONE_COLORS.get(zone_id, "#5f6368"), scale
            )
        if has_data:
            ax.legend(fontsize=7, ncol=3)
        else:
            ax.text(0.5, 0.5, "N/A", transform=ax.transAxes, ha="center", color="#80868b")

    # Latency and payload goodput.
    ax = axes[3, 0]
    _setup_axis(ax, "Mean simulated delivery latency", "ms")
    if not _plot_series(
        ax, history.get("mean_latency_ms", []), "Mean latency", "#9334e6"
    ):
        ax.text(0.5, 0.5, "N/A", transform=ax.transAxes, ha="center", color="#80868b")
    ax = axes[3, 1]
    _setup_axis(ax, "Payload goodput and OOB ACK ratio", "Mbps")
    has_data = _plot_series(
        ax, history.get("throughput_bps", []), "Payload Mbps", "#129eaf", 1 / 1_000_000
    )
    ack_ax = ax.twinx()
    ack_has_data = _plot_series(
        ack_ax, history.get("oob_ack_ratio", []), "OOB ACK ratio (%)", "#1a73e8"
    )
    ack_ax.set_ylabel("ACK ratio (%)", fontsize=8)
    if has_data or ack_has_data:
        handles, labels = ax.get_legend_handles_labels()
        ack_handles, ack_labels = ack_ax.get_legend_handles_labels()
        ax.legend(handles + ack_handles, labels + ack_labels, fontsize=7)
    else:
        ax.text(0.5, 0.5, "N/A", transform=ax.transAxes, ha="center", color="#80868b")

    inspector = snapshot.get("packet_inspector") or {}
    frame_description = (
        f"Latest validated TCP application frame: "
        f"{inspector.get('source', 'N/A')} "
        f"{inspector.get('message_type') or 'N/A'}, "
        f"{inspector.get('frame_bytes', 'N/A')} bytes. "
        "Radio/RIS and packet outcomes are simulated."
    )
    fig.text(0.06, 0.035, frame_description, fontsize=8, color="#5f6368")
    fig.text(
        0.5, 0.012,
        "SIMULATION ONLY — no physical RIS, radio propagation, or RF measurements.",
        ha="center", fontsize=9, fontweight="bold", color="#8a3c00",
    )
    fig.savefig(output, format="png", facecolor=fig.get_facecolor())
    return output


def _fmt(value, fmt: str = "", unit: str = "") -> str:
    if value is None:
        return "N/A"
    return (f"{value:{fmt}}" if fmt else str(value)) + unit


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="JSON file containing a supervisor get_view() object")
    parser.add_argument("--output", type=Path, default=Path("results/dashboard.png"))
    args = parser.parse_args(argv)
    view = json.loads(args.input.read_text(encoding="utf-8"))
    path = render_dashboard_png(view, args.output)
    print(f"Wrote headless dashboard PNG to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

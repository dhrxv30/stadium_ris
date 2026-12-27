"""Authoritative metric catalogue for Laptop A/B/C and experiment reports."""

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple


@dataclass(frozen=True)
class MetricDefinition:
    metric_id: str
    fields: Tuple[str, ...]
    formula: str
    unit: str
    scope: str
    source: str


METRIC_DEFINITIONS = (
    MetricDefinition(
        "device_population",
        ("total_devices", "total_senders", "total_receivers", "senders", "receivers"),
        "Configured or reported device counts; sender and receiver totals are not inferred from traffic.",
        "devices",
        "Run or zone population; configuration/state values, not performance outcomes.",
        "common/schemas.py::make_default_device_population; laptop_c/supervisor.py::ZoneState",
    ),
    MetricDefinition(
        "pdu_generated",
        ("pdu_generated", "generated", "generated_ul", "generated_dl", "ul_generated", "dl_generated", "generated_pdus", "total_generated"),
        "Count of PDUs generated during the run, direction, or reported interval.",
        "PDUs",
        "Cumulative counters unless an explicitly windowed report says otherwise.",
        "laptop_a/main.py::LaptopASystem.step; laptop_a/metrics.py::MetricsRegistry.snapshot",
    ),
    MetricDefinition(
        "pdu_delivered",
        ("pdu_delivered", "delivered", "delivered_ul", "delivered_dl", "ul_delivered", "dl_delivered", "delivered_pdus", "total_delivered"),
        "Count of PDUs whose simulated delivery outcome succeeded.",
        "PDUs",
        "Terminal outcomes; a PDU is counted once when delivered.",
        "laptop_a/main.py::LaptopASystem.step; laptop_a/metrics.py::MetricsRegistry.snapshot",
    ),
    MetricDefinition(
        "pdu_terminal_dropped",
        ("pdu_dropped", "dropped", "dropped_ul", "dropped_dl", "ul_dropped", "dl_dropped", "dropped_pdus", "terminal_drops", "total_dropped"),
        "Count of PDUs assigned a terminal drop outcome; failed attempts and retries are not terminal drops.",
        "PDUs",
        "Terminal outcomes; do not include still-pending packets.",
        "laptop_a/metrics.py::MetricsRegistry.record_drop; laptop_a/main.py::LaptopASystem.step",
    ),
    MetricDefinition(
        "pdu_final_outcomes",
        ("pdu_final_outcomes", "final_outcomes", "total_final_outcomes"),
        "delivered + terminal_dropped.",
        "PDUs",
        "PDR and loss-ratio denominator.",
        "laptop_a/metrics.py::MetricsRegistry.snapshot; scripts/evaluate_ris_policies.py::_run_policy_async",
    ),
    MetricDefinition(
        "pdu_pending",
        ("pdu_pending", "pending", "pending_ul", "pending_dl", "ul_pending", "dl_pending", "total_pending"),
        "Current queued/in-flight count or reported pending count; not a terminal outcome.",
        "PDUs",
        "Instantaneous/cumulative snapshot depending on source; excluded from PDR and loss denominators.",
        "laptop_a/metrics.py::MetricsRegistry.snapshot; laptop_c/supervisor.py::Supervisor.get_pdu_summary",
    ),
    MetricDefinition(
        "pdu_timed_out",
        ("timed_out", "timed_out_ul", "timed_out_dl", "total_timed_out", "ul_timed_out", "dl_timed_out"),
        "Count reported as timed out by the transport or simulator.",
        "PDUs",
        "Separate reported counter; not automatically added to terminal drops.",
        "laptop_c/supervisor.py::Supervisor.get_pdu_summary; laptop_c/csv_exporter.py",
    ),
    MetricDefinition(
        "pdu_attempt_and_ack_counters",
        ("pdu_acked", "pdu_nacked", "pdu_attempt_failed", "pdu_retransmitted", "ack_count", "nack_count", "retry_count", "acked", "nacked", "failed_attempts", "retransmitted", "retransmitted_pdus"),
        "Event/counter totals for ACKs, NACKs, failed attempts, and retry scheduling; these are not necessarily unique PDUs.",
        "events or attempts",
        "May exceed the number of unique PDUs when retransmission or repeated attempts occur.",
        "laptop_a/main.py::LaptopASystem.step; laptop_a/metrics.py::MetricsRegistry.snapshot",
    ),
    MetricDefinition(
        "pdr_fraction",
        ("pdr", "pdr_final_outcomes"),
        "delivered / (delivered + terminal_dropped).",
        "ratio [0, 1]",
        "Simulation outcome ratio; pending PDUs are excluded. Laptop A emits 0.0 for an empty denominator; Laptop B's latest-window PDR and its cumulative accessor return None when empty.",
        "laptop_a/metrics.py::MetricsRegistry.snapshot; laptop_b/zone_manager.py::ZoneState.cumulative_pdr",
    ),
    MetricDefinition(
        "pdr_percent",
        ("pdr_pct", "final_pdr_pct"),
        "100 × delivered / (delivered + terminal_dropped); undefined when there are no final outcomes.",
        "%",
        "Laptop C presentation/export form of PDR; pending PDUs are excluded.",
        "laptop_c/supervisor.py::ZoneState.pdr; laptop_c/supervisor.py::Supervisor.pdr",
    ),
    MetricDefinition(
        "loss_ratio_fraction",
        ("loss_ratio", "loss_ratio_final_outcomes"),
        "terminal_dropped / (delivered + terminal_dropped).",
        "ratio [0, 1]",
        "Simulation terminal-outcome loss ratio; retransmission attempts and pending PDUs are excluded. Laptop A emits 0.0 for an empty denominator.",
        "laptop_a/metrics.py::MetricsRegistry.snapshot; scripts/run_experiments.py::_run_scenario",
    ),
    MetricDefinition(
        "plr_percent",
        ("plr_pct", "final_plr_pct"),
        "100 × terminal_dropped / (delivered + terminal_dropped); undefined when there are no final outcomes.",
        "%",
        "Laptop C presentation/export form of loss ratio; pending PDUs are excluded.",
        "laptop_c/supervisor.py::ZoneState.plr; laptop_c/supervisor.py::Supervisor.plr",
    ),
    MetricDefinition(
        "rolling_plr_percent",
        ("rolling_plr_pct",),
        "100 × dropped-counter delta / (delivered-counter delta + dropped-counter delta) over the retained 10-second telemetry window.",
        "%",
        "Recent counter-delta metric; cleared when counters decrease/reset; undefined with no outcomes.",
        "laptop_c/supervisor.py::Supervisor._record_loss_sample; laptop_c/supervisor.py::Supervisor._refresh_rolling_plr",
    ),
    MetricDefinition(
        "queue_occupancy",
        ("queue_occupancy", "queue_occupancy_pdus", "queue_ul", "queue_dl", "queue_ul_pdus", "queue_dl_pdus"),
        "Current number of queued PDUs, reported for one or both directions.",
        "PDUs",
        "Instantaneous state; UL and DL counts are distinct where supplied.",
        "laptop_a/pdu_gateway.py::PDUGateway; laptop_c/supervisor.py::ZoneState",
    ),
    MetricDefinition(
        "queue_capacity",
        ("queue_capacity", "queue_capacity_pdus"),
        "Configured or reported maximum queue size.",
        "PDUs",
        "Capacity is supplied by the queue/report; it is not inferred when absent.",
        "laptop_a/pdu_gateway.py::PDUGateway; laptop_b/zone_manager.py::ZoneState",
    ),
    MetricDefinition(
        "queue_ratio",
        ("queue_ratio",),
        "queue_occupancy / queue_capacity when capacity is positive.",
        "ratio [0, 1] nominally",
        "Can exceed 1 if an upstream source reports occupancy above capacity.",
        "laptop_b/zone_manager.py::ZoneState.queue_ratio",
    ),
    MetricDefinition(
        "queue_occupancy_percent",
        ("queue_occupancy_pct",),
        "100 × queue_occupancy / queue_capacity when capacity is positive.",
        "%",
        "Undefined if occupancy/capacity is missing or capacity is non-positive.",
        "laptop_c/supervisor.py::ZoneState.queue_occupancy_pct",
    ),
    MetricDefinition(
        "latency_mean",
        ("mean_ms", "mean_latency_ms", "mean_lat_ms"),
        "Arithmetic mean of recorded successful-delivery latencies. Laptop A's run histogram mean is cumulative; receiver feedback mean is per-window.",
        "ms",
        "Propagation + processing + queueing estimate, plus modeled NLoS delay; simulated only.",
        "laptop_a/receiver_model.py::ReceiverModel.evaluate_delivery; laptop_a/metrics.py::LatencyHistogram",
    ),
    MetricDefinition(
        "pdu_latency",
        ("latency_ms_simulated",),
        "Modeled latency recorded for one simulated PDU delivery event.",
        "ms/PDU",
        "Simulator output for an individual event; not a measured network delay.",
        "laptop_a/receiver_model.py::ReceiverModel.evaluate_delivery; laptop_a/main.py::LaptopASystem.step",
    ),
    MetricDefinition(
        "latency_percentiles_and_extrema",
        ("min_ms", "max_ms", "p50_ms", "p95_ms", "p99_ms", "p50_lat_ms", "p95_lat_ms", "p99_lat_ms", "p50_latency_ms", "p95_latency_ms", "p99_latency_ms", "latency_min_ms", "latency_max_ms"),
        "Min/max or empirical percentile of recorded successful-delivery latency; Laptop A percentile values use its latest 10,000 samples and index floor(n × p / 100).",
        "ms",
        "The percentile window is bounded and differs from the cumulative mean.",
        "laptop_a/metrics.py::LatencyHistogram.record; laptop_a/metrics.py::LatencyHistogram.percentile",
    ),
    MetricDefinition(
        "latency_sample_count",
        ("latency.count",),
        "Number of successful-delivery latency samples recorded in the associated histogram.",
        "samples",
        "A zero count means latency statistics are not yet based on any successful delivery.",
        "laptop_a/metrics.py::LatencyHistogram.snapshot",
    ),
    MetricDefinition(
        "latency_jitter",
        ("jitter_ms",),
        "sqrt(max(0, E[L²] - E[L]²)) for successful-delivery latency samples in the feedback window.",
        "ms",
        "Population standard deviation in this implementation; not an RFC packet-delay-variation estimator.",
        "laptop_a/receiver_feedback.py::ZoneAccumulator.snapshot",
    ),
    MetricDefinition(
        "payload_bytes_delivered",
        ("payload_bytes_delivered", "throughput_bytes", "payload_bytes"),
        "Sum of payload_size for successfully delivered PDUs.",
        "bytes",
        "Excludes transport and framing overhead; cumulative unless the field name explicitly denotes a window.",
        "laptop_a/metrics.py::MetricsRegistry.record_throughput; laptop_a/receiver_feedback.py::ZoneAccumulator",
    ),
    MetricDefinition(
        "pdu_payload_size",
        ("payload_size", "payload_size_bytes"),
        "Declared application payload size for an individual PDU.",
        "bytes/PDU",
        "Logical payload only; it excludes TCP, JSON, and framing overhead.",
        "laptop_a/traffic_generator.py::TrafficGenerator._generate_zone_pdus; laptop_a/metrics.py::MetricsRegistry.record_pdu_event",
    ),
    MetricDefinition(
        "throughput_bps",
        ("throughput_bps",),
        "8 × sum of successfully delivered payload bytes recorded in the preceding one-second wall-clock window.",
        "bit/s",
        "Laptop A uses a fixed one-second window; it is a simulator payload-rate estimate, not link-layer throughput.",
        "laptop_a/metrics.py::MetricsRegistry._throughput_bps_unlocked",
    ),
    MetricDefinition(
        "simulated_goodput_bps",
        ("goodput_bps_simulated",),
        "8 × cumulative delivered payload bytes / simulated_duration_s.",
        "bit/s",
        "Policy/experiment result over simulated time; distinct from A's rolling wall-clock throughput.",
        "scripts/evaluate_ris_policies.py::_run_policy_async; scripts/run_experiments.py::_run_scenario",
    ),
    MetricDefinition(
        "sinr_db",
        ("sinr_db", "mean_sinr_db", "mean_sinr_db_simulated", "sinr_db_simulated", "last_sinr_db", "min_sinr_db", "max_sinr_db"),
        "Received signal power minus modeled noise and interference, including path loss, blockage, fading, RIS gain, and configured scheduling offset; aggregate fields average samples for their source window/population.",
        "dB",
        "Simulated channel output. Zone aggregates may be per-feedback-window packet samples or stored device-state summaries; check the named source.",
        "laptop_a/receiver_model.py::ReceiverModel.compute_sinr; laptop_a/receiver_feedback.py::ZoneAccumulator.snapshot",
    ),
    MetricDefinition(
        "packet_error_rate",
        ("per", "estimated_per", "per_simulated", "last_per"),
        "Modeled packet error probability: 1 / (1 + exp(slope × (SINR_dB - threshold_dB))); feedback `per` is the mean of per-PDU model probabilities.",
        "ratio [0, 1]",
        "Predicted simulator probability, not the empirical terminal loss ratio or a measured RF value.",
        "laptop_a/receiver_model.py::ReceiverModel.sinr_to_per; laptop_a/receiver_feedback.py::ZoneAccumulator.snapshot",
    ),
    MetricDefinition(
        "ris_gain_db",
        ("ris_gain_db", "mean_ris_gain_db", "gain_db"),
        "Codebook-derived modeled gain applied by the simulator's channel model.",
        "dB",
        "Simulation parameter/output; not measured RIS hardware gain.",
        "common/codebook.py::Codebook.gain_db; laptop_a/receiver_model.py::ReceiverModel.get_ris_gain_for_zone",
    ),
    MetricDefinition(
        "traffic_rate",
        ("traffic_rate_pps",),
        "Reported/generated packet arrival rate for the stated interval.",
        "packets/s",
        "Offered traffic rate, not successfully delivered throughput.",
        "laptop_a/traffic_generator.py::TrafficGenerator; laptop_a/receiver_feedback.py",
    ),
    MetricDefinition(
        "receiver_feedback_statistics",
        ("sinr_std_db", "nlos_fraction", "nlos_prob"),
        "SINR standard deviation and observed NLoS fraction are window aggregates; nlos_prob is the configured channel-model probability.",
        "dB for sinr_std_db; ratio [0, 1] for fractions/probability",
        "All values are simulated; probability is a model input while fraction is sampled outcomes.",
        "laptop_a/receiver_feedback.py::ZoneAccumulator.snapshot; laptop_a/receiver_model.py::ChannelConfig",
    ),
    MetricDefinition(
        "oob_command_counts",
        ("tx_attempts", "unique_commands", "acknowledged", "negative_acknowledged", "retries", "timeouts", "oob_tx_attempts", "oob_unique_commands", "oob_acknowledged", "oob_acked", "oob_failed", "oob_retries", "oob_timeouts", "commands_issued", "commands_acked", "commands_failed", "oob_commands_issued", "oob_commands_acked", "oob_commands_failed"),
        "Counts of simulated OOB transmission attempts, unique commands, acknowledgements, negative acknowledgements, retries, or timeouts as named.",
        "commands or attempts",
        "Software-simulated control channel; attempts/retries are not unique commands.",
        "laptop_c/supervisor.py::OOBState; laptop_b/oob_controller.py::OOBController",
    ),
    MetricDefinition(
        "oob_ack_ratio_percent",
        ("ack_ratio_pct", "oob_ack_ratio_pct", "final_oob_ack_ratio_pct"),
        "100 × acknowledged / unique_commands when unique_commands > 0.",
        "%",
        "ACK success among unique commands; retransmission attempts do not enlarge the denominator.",
        "laptop_c/supervisor.py::OOBState.ack_ratio",
    ),
    MetricDefinition(
        "controller_feedback_counts",
        ("feedback_received", "feedback_accepted", "rejected_duplicate", "rejected_stale", "malformed", "feedback_reports_sent", "feedback_windows_completed", "feedback_zone_messages_sent", "feedback_reports_expired", "feedback_csv_rows_truncated", "pdu_events_truncated"),
        "Event/counter totals for feedback ingestion, acceptance/rejection, expiry, and bounded-log truncation.",
        "messages or rows",
        "Operational counters; a rejected or truncated record is not a packet-delivery outcome.",
        "laptop_b/controller.py::ControllerB; laptop_b/zone_manager.py::ZoneManager; laptop_a/metrics.py::MetricsRegistry.snapshot",
    ),
    MetricDefinition(
        "control_update_counts",
        ("ris_updates_received", "ris_updates_applied", "scheduling_updates_received", "scheduling_updates_applied", "control_updates_applied", "control_updates_rejected", "supervisory_overrides", "opt_apply", "opt_no_change"),
        "Counts of received/applied/rejected control updates, overrides, and optimizer decisions.",
        "updates or decisions",
        "Control-plane activity; not a direct measure of packet delivery or physical panel response.",
        "laptop_a/main.py::LaptopASystem._apply_control_update; laptop_a/metrics.py::MetricsRegistry.snapshot; laptop_b/report_writer.py",
    ),
    MetricDefinition(
        "network_counters",
        ("bytes_sent", "bytes_received", "messages_sent", "messages_received", "connection_errors", "net_bytes_sent", "net_msg_sent", "net_msg_received", "net_conn_errors"),
        "Application counters maintained by the sending/receiving process.",
        "bytes, messages, or errors",
        "Byte-counter inclusion differs by call site (some count serialized message bodies and C receive counts include the four-byte frame prefix); do not compare across peers as wire totals.",
        "laptop_a/main.py::LaptopASystem.step; laptop_c/telemetry_collector.py::PeerState",
    ),
    MetricDefinition(
        "congestion_state",
        ("congestion_state",),
        "State from queue-ratio and PDR thresholds, with configured consecutive-sample hysteresis.",
        "category",
        "Default queue thresholds: 0.40, 0.70, and 0.90; PDR floors: 0.995, 0.98, and 0.95. Configurable policy may override them.",
        "laptop_b/zone_manager.py::ZoneState._classify; laptop_b/zone_manager.py::ZoneState.apply_congestion_policy",
    ),
    MetricDefinition(
        "scheduler_decision_weight",
        ("token_weight", "service_multiplier"),
        "Configured relative service/allocation weight selected by the scheduler; baseline weight is 1.0.",
        "dimensionless relative weight",
        "Control parameter, not achieved throughput or a percentage allocation.",
        "laptop_b/scheduler.py::CongestionScheduler.decide; laptop_c/supervisor.py::ZoneState",
    ),
    MetricDefinition(
        "policy_evaluation_statistics",
        ("seed_count", "mean_pdr", "stdev_pdr", "mean_goodput_bps_simulated", "mean_pdr_delta_vs_neutral", "adaptive_beats_neutral_by_mean_pdr"),
        "Across paired seeds: arithmetic mean; sample standard deviation; mean paired PDR difference from neutral; boolean is true only when the adaptive paired mean difference is positive.",
        "Seed count; PDR values/delta: ratio; goodput: bit/s; comparison: boolean",
        "Evaluated under the named synthetic scenario and seed set; outcomes are not guaranteed and must not be tuned to force a win.",
        "scripts/evaluate_ris_policies.py::_paired_summary",
    ),
    MetricDefinition(
        "run_duration",
        ("elapsed_sec", "elapsed_s", "total_duration_s", "requested_duration_s", "simulated_duration_s"),
        "Elapsed wall-clock or simulated time as labeled; requested duration is the configured target, not a measured result.",
        "seconds",
        "Wall time and simulator time are different bases and must not be interchanged.",
        "laptop_a/metrics.py::MetricsRegistry.snapshot; scripts/evaluate_ris_policies.py::_run_policy_async",
    ),
    MetricDefinition(
        "simulated_event_time",
        ("sim_time_sec",),
        "Simulator-clock timestamp associated with an individual event.",
        "seconds on the simulator clock",
        "Event timestamp, not wall-clock elapsed duration.",
        "laptop_a/main.py::LaptopASystem.step",
    ),
    MetricDefinition(
        "panel_state_version",
        ("config_version", "total_panels", "total_zones"),
        "Configuration revision or configured catalog count.",
        "revision or entities",
        "Operational state/catalogue fields, not performance measurements.",
        "laptop_c/supervisor.py::PanelState; laptop_b/report_writer.py::ReportWriter.write_run_summary",
    ),
    MetricDefinition(
        "panel_codebook_state",
        ("codebook_index", "current_config"),
        "Selected entry in the shared codebook for a simulated RIS panel.",
        "codebook index or label",
        "Reported control state; it does not prove a physical panel was programmed.",
        "common/codebook.py::Codebook; laptop_b/ris_panels.py; laptop_c/supervisor.py::PanelState",
    ),
    MetricDefinition(
        "evaluation_parameters",
        ("packet_budget_per_tick", "rate_multiplier", "scheduler_type"),
        "Configured per-tick service budget, offered-load multiplier, or scheduler selection.",
        "PDUs/tick, multiplier, or category",
        "Experiment configuration, not an observed network-performance outcome.",
        "scripts/evaluate_ris_policies.py; scripts/run_experiments.py; laptop_b/scheduler.py",
    ),
    MetricDefinition(
        "validation_check_results",
        ("check_id", "group", "expected_value", "actual_value", "tolerance", "units", "status", "details"),
        "Independent expected value, observed implementation value, and allowed tolerance for one named analytical check.",
        "As declared by `units`; tolerance uses the same unit or comparison rule.",
        "Validation evidence rather than a packet or channel-performance metric; identity checks may use strings and no numeric tolerance.",
        "validation/expected_vs_actual.py",
    ),
    MetricDefinition(
        "key_value_summary_export",
        ("metric", "value"),
        "A metric name paired with its exported value; interpret each row using the definition for the name in `metric`.",
        "Varies by metric",
        "The value's unit and scope are determined by the corresponding metric definition, not this generic CSV column.",
        "laptop_a/metrics.py; laptop_c/csv_exporter.py",
    ),
    MetricDefinition(
        "operational_state_labels",
        ("peer_a_status", "peer_b_status", "peer_c_status", "peer_health", "command_status", "health", "health_state", "last_command_status", "last_decision", "last_ris_update"),
        "Categorical state reported by the connection, panel, or controller state machine.",
        "category",
        "Status labels describe current/recent state; they are not rates or numerical performance measures.",
        "laptop_c/telemetry_collector.py::PeerState.status; laptop_c/supervisor.py::PanelState; laptop_b/ris_panels.py",
    ),
)

INTERPRETATION_RULES = (
    "RIS propagation, SINR, PER, latency, throughput, packet delivery, and OOB behavior are simulator outputs, not field or RF measurements.",
    "PDR and loss ratios use only terminal outcomes: delivered plus terminally dropped PDUs. Pending PDUs and failed attempts are excluded.",
    "Ratios named `pdr`/`loss_ratio` are fractions in Laptop A, Laptop B, and policy evaluation. Laptop C `*_pct` fields are percentages. Laptop A uses 0.0 for an empty final-outcome denominator; Laptop C uses `None` and leaves CSV fields blank.",
    "Missing or undefined values are blank in CSV exports and `None` in the supervisor snapshot; do not interpret them as zero.",
    "Run IDs, timestamps, sequence/event/command IDs, device and zone/panel IDs, codebook labels, statuses, and free-text reasons are metadata rather than metrics.",
)

REFERENCE_POLICY = (
    "Implementation references above identify the code that computes or exports "
    "each metric. No external paper is cited as the source of a formula unless "
    "its exact source and mapping have been verified. The research-paper "
    "comparison remains blocked until that source is supplied."
)

METRICS_BY_ID = {definition.metric_id: definition for definition in METRIC_DEFINITIONS}


def render_markdown() -> str:
    """Render the checked-in documentation from the authoritative definitions."""
    lines = [
        "# Metric Catalogue",
        "",
        "This catalogue is generated from `metrics/metric_definitions.py`; that "
        "registry is the authoritative source for field names, formulas, units, "
        "scope, and implementation references.",
        "",
        "## Interpretation rules",
        "",
    ]
    lines.extend(f"- {rule}" for rule in INTERPRETATION_RULES)
    lines.extend([
        "",
        "## Definitions",
        "",
        "| Metric ID | Reported fields | Formula / definition | Unit | Scope and caveats | Implementation reference |",
        "|---|---|---|---|---|---|",
    ])
    for metric in METRIC_DEFINITIONS:
        cells = (
            metric.metric_id,
            ", ".join(f"`{field}`" for field in metric.fields),
            metric.formula,
            metric.unit,
            metric.scope,
            metric.source,
        )
        lines.append("| " + " | ".join(cell.replace("|", r"\|") for cell in cells) + " |")
    lines.extend([
        "",
        "## Reference policy",
        "",
        REFERENCE_POLICY,
        "",
    ])
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        type=Path,
        help="write the generated catalogue to this Markdown path",
    )
    args = parser.parse_args(argv)
    rendered = render_markdown()
    if args.write:
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

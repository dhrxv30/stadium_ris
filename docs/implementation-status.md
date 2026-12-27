# Implementation Status

## Implemented and locally verified

- Laptop A's logical endpoint population, traffic generation, bounded queues,
  delivery/channel simulation, feedback aggregation, metrics, and CSV export.
- Laptop B's feedback ingestion, congestion scheduler, finite RIS codebook
  search, simulated OOB retry/ACK lifecycle, and controller CSV reports.
- A↔B TCP feedback and acknowledged control updates for scheduling and grouped
  RIS state; A applies updates to subsequent simulated queue/channel behavior.
- Laptop C's telemetry ingestion, supervisor state, dashboard modes, and CSV
  exports.
- Reproducible local comparison command for baseline, scheduling-only, and
  adaptive RIS scenarios (see README).
- Unit and local TCP integration tests for A/B control updates and optimizer
  decisions.
- Independent expected-versus-actual arithmetic checks for the shared
  codebook and A/B channel models, with CSV, Markdown, and headless PNG outputs.
- Seven runtime-selectable RIS policies, seeded random and cyclic baselines,
  OOB-loss fault injection, and policy/OOB command audit CSVs.
- Actual length-prefixed TCP telemetry-frame inspection in Laptop C, a bounded
  Packet Inspector dashboard panel, a capture-inspection CLI, and a tested
  illustrative binary PDU codec. The binary PDU is not the current A/B data
  plane format.
- Authoritative metric registry and generated catalogue documenting reported
  formulas, units, scope/caveats, and the code paths that compute them.
- Live dashboard enhancements include a selectable 32-panel catwalk ring,
  panel diagnostics, PER/latency/goodput/OOB charts, metric references, a
  persistent simulation disclaimer, and a verified headless PNG path.
- Reproducible policy-report generation creates PDR, goodput, and paired-delta
  figures plus a PowerPoint from validated multi-seed policy-run CSV results.
- A synchronized loopback A/B/C run was executed with one explicit run ID.
  C recorded both peer connections, B accepted 15 zone feedback reports,
  and Laptop A passed generated/delivered/dropped/pending accounting.

## Partial or simulation-only

- RIS propagation, steering, SINR/PER, packet delivery, and OOB radio
  acknowledgements are modeled in software. The beam response and the
  codebook-derived A-side SINR adjustment are simplified, not calibrated to
  measured stadium RF data.
- The experiment runner injects a clearly labeled synthetic congested-Z3
  feedback fixture to exercise the control paths; packet metrics in the output
  are produced by Laptop A's simulator.
- C telemetry and CSV have been validated locally through a synchronized
  loopback run. A concurrent three-laptop physical-network test and a graphical
  dashboard acceptance run have not been performed in this environment.
- The Packet Inspector observes application frames received by Laptop C; it
  does not capture Ethernet/IP traffic or passively sniff the separate A/B
  data-plane connection.

## Not claimed / future work

- Physical RIS programming, Sub-GHz radio transport, real RF calibration, and
  field validation.
- A statistically powered study across multiple seeds, parameter sweeps, and
  hardware profiles. The comparison command is a reproducible smoke-level
  experiment, not a publication-grade performance evaluation.
- Five-seed policy smoke evaluation under one synthetic severe-Z3 stress
  scenario: hysteretic adaptive mean final-outcome PDR was 0.04428 versus
  neutral 0.03654 (paired mean difference +0.00774). Static focus measured
  0.05006, so adaptive did not outperform every policy in this sample. These
  are simulated results, not measured network/RF outcomes.
- Independent validation of the canonical codebook and Laptop A/B channel
  calculations, with the supplied CAAF paper's reported values retained as
  context rather than project targets. Reproducing that paper's separate
  Monte Carlo study is outside this project's validation scope.
- Large-scale performance certification on the full 50,000-endpoint workload
  across separate physical laptops.

## Metric definitions

PDR is `delivered / (delivered + terminal_dropped)` and loss ratio is
`terminal_dropped / (delivered + terminal_dropped)`. Packets still queued at
the end of a run are reported as pending and excluded from both rates.
Retransmission attempts are not terminal packet outcomes.

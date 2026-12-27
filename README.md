# Stadium RIS â€” Laptop A, B and C

Software simulation of stadium traffic, RIS/OOB control, and a supervisor
dashboard. Channel, RIS, and OOB radio behavior are simulated; laptop messages
travel over TCP on a trusted LAN.

## Setup

Clone the repository on each machine (or use one clone when running
everything on a single laptop). For the three-laptop setup, check out the
deployment branch:

```powershell
git clone --branch feature/ris-control-updates https://github.com/dhrxv30/stadium_ris.git
Set-Location stadium_ris
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Use the same `config\network.yaml`, `config\stadium.yaml`, and `config\ris.yaml`
on all three laptops. In `config\network.yaml`, set `laptop_a.host`,
`laptop_b.host`, and `laptop_c.host` to the LAN IPv4 address of the matching
laptop. Reserve those addresses in the router or otherwise keep them stable.
Keep the ports and other settings identical in all three clones. The checked-in
`bind_host: "0.0.0.0"` values on B and C let their listeners accept LAN
connections; do not use `0.0.0.0` as a destination `host` address.

## Run on three laptops

Connect all three laptops to the same trusted private Wi-Fi or Ethernet
network; guest Wi-Fi or client isolation must be disabled. On each laptop run
`ipconfig` and note the IPv4 address for the connected adapter. Replace the
sample addresses below with those actual addresses, then make the same edits to
`config\network.yaml` in each clone:

```yaml
laptop_a:
  host: "192.168.1.38" # Laptop A IPv4
  port: 9001
  bind_host: "0.0.0.0"
laptop_b:
  host: "192.168.1.39" # Laptop B IPv4
  port: 9002
  bind_host: "0.0.0.0"
laptop_c:
  host: "192.168.1.40" # Laptop C IPv4
  port: 9003
  bind_host: "0.0.0.0"
  telemetry_port_a: 9003
  telemetry_port_b: 9003
```

Allow inbound TCP port **9002 on Laptop B** and **9003 on Laptop C** in
Windows Defender Firewall, restricted to the **Private** profile. For example,
run the corresponding command in an elevated PowerShell on each target laptop:

```powershell
# Laptop B
New-NetFirewallRule -DisplayName "Stadium RIS Laptop B" -Direction Inbound -Protocol TCP -LocalPort 9002 -Action Allow -Profile Private

# Laptop C (run on C, not B)
New-NetFirewallRule -DisplayName "Stadium RIS Laptop C" -Direction Inbound -Protocol TCP -LocalPort 9003 -Action Allow -Profile Private
```

Open a separate PowerShell window on each laptop, activate its `.venv`, and run
the commands below. Start C first, then B, then A. Laptop A generates a unique
run ID automatically; B adopts it from A's first feedback report, and C adopts
it from the first valid peer telemetry message. You do not need to pass
`--run-id`.

**Laptop C** (the supervisor; `--dashboard` opens the optional Tkinter GUI):

```powershell
python -m laptop_c.main --config config\network.yaml --dashboard --duration 0
```

**Laptop B** (listens for A's feedback and control connection):

```powershell
python laptop_b\main.py --mode listen --duration 0 --config-dir config
```

**Laptop A** (sends feedback to B and telemetry to C using the shared IP
settings):

```powershell
python laptop_a\main.py --mode networked --duration 0
```

In networked mode, A sends per-zone feedback to B. B sends scheduling updates
and, when its optimizer selects a change, RIS updates back to A; A validates,
applies, and acknowledges them. These are software-simulated channel/control
effects carried over TCP; no physical radio or RIS hardware is involved.

If a peer does not connect, first confirm the three IPv4 addresses and shared
configuration, then from A test `Test-NetConnection <Laptop-B-IP> -Port 9002`
and `Test-NetConnection <Laptop-C-IP> -Port 9003`; run the C-port test from B
as well. Check the target laptop's Private firewall rule and ensure the
listener process is already running.

Press **Ctrl+C** in each window to stop. Laptop A and B read their default run
duration from `config\network.yaml`; the default `duration_s: 0` keeps them
running until interrupted. Pass `--duration N` when you want a bounded run.
Laptop C's graphical dashboard shows run-wide packet loss and a 10-second
rolling loss rate; the rolling rate is N/A until there are outcomes in its
window and can rise or fall as new outcomes arrive.

## Run on one laptop

Choose one of these modes, depending on what you want to test.

### Laptop A standalone traffic/channel simulation

This runs A's simulated workload and channel model locally. It does not start
Laptop B's adaptive controller or Laptop C's supervisor dashboard.

```powershell
python laptop_a\main.py --mode standalone --duration 10
```

Use `--duration 0` to keep it running until Ctrl+C, or omit `--duration` to use
the duration in `config\network.yaml`. The default packet budget is 3,000
packets per tick in each direction (about 30,000 packets/second at the default
10 Hz tick rate). Adjust it with `--packet-budget`; higher settings require
more CPU. Laptop A exports run-specific metrics under `results`. Its default
simulated channel includes loaded-stadium interference, so retransmissions and
occasional terminal packet drops may occur. These are simulation outcomes, not
RF measurements.

### Dashboard with synthetic mock telemetry

This starts Laptop C plus in-process synthetic A and B telemetry. It exercises
the dashboard, including mock RIS panel and recent-command display, but does
not run the real A-to-B control loop.

```powershell
python -m laptop_c.main --mock --dashboard --duration 30
```

Omit `--duration 30` or pass `--duration 0` to leave it running until Ctrl+C.
Add `--visualize` if you also want Laptop C to save a 3D stadium snapshot on
exit.

### Full A/B/C software stack on one laptop

To exercise the actual TCP feedback/control and telemetry path locally, set
the hosts in `config\network.yaml` to loopback on this laptop:

```yaml
laptop_a:
  host: "127.0.0.1"
  port: 9001
  bind_host: "0.0.0.0"
laptop_b:
  host: "127.0.0.1"
  port: 9002
  bind_host: "127.0.0.1"
laptop_c:
  host: "127.0.0.1"
  port: 9003
  bind_host: "127.0.0.1"
  telemetry_port_a: 9003
  telemetry_port_b: 9003
```

Keep the remaining settings in the file. Start each command in its own
PowerShell window, in this order:

```powershell
# Window 1 â€” Laptop C
python -m laptop_c.main --config config\network.yaml --dashboard
```

```powershell
# Window 2 â€” Laptop B
python laptop_b\main.py --mode listen --duration 0 --config-dir config
```

```powershell
# Window 3 â€” Laptop A
python laptop_a\main.py --mode networked --lap-b-ip 127.0.0.1 --lap-c-ip 127.0.0.1 --duration 0
```

Stop each process with Ctrl+C. This runs the three software components on one
computer; the RIS, channel, and OOB link remain simulations.

## Reproducible simulator comparison

Run the same seeded Laptop A workload as a static baseline, scheduling-only
control, and adaptive RIS control:

```powershell
python scripts\run_experiments.py --seed 42 --duration 3 --packet-budget 300 --rate-multiplier 4 --output results\experiments\comparison.csv
```

The runner uses Laptop A's simulated packet/channel results. It injects a
deterministic synthetic congested-Z3 feedback fixture to exercise the B
scheduler and RIS optimizer; this is control-path validation, not observed
network congestion. The CSV records generated, delivered, terminal drops,
pending packets, final-outcome PDR/loss, latency, throughput, and applied
control-update counts, including per-zone results. Defaults intentionally
overload A's service budget to make queue loss and scheduling trade-offs
visible. Pending packets are excluded from PDR/loss denominators. Increase
`--duration` for a longer run; comparisons are still software simulation and
are not hardware or RF measurements.
The experiment's `goodput_bps_simulated` is delivered payload bytes divided by
simulated duration; Laptop A's live dashboard `throughput_bps` remains a
wall-clock rolling measurement.

The optimizer evaluates repeatable receiver samples over the same synthetic
zone geometry used by Laptop A. Zone updates are applied to every panel in the
zone only after all simulated panel acknowledgements and A's application ACK.

### Seven RIS policy comparison

Laptop B supports runtime selection with `--ris-policy` or
`config\ris.yaml`'s `operating_policy`. The policies are `neutral`,
`static_focus`, `seeded_random`, `cyclic_codebook`, `sinr_greedy`,
`congestion_priority`, and `hysteretic_adaptive`.

- `neutral` leaves every panel at `CB_0`.
- `static_focus` sets each zone to its matching focus entry once.
- `seeded_random` assigns a reproducible, non-neutral entry per zone once.
- `cyclic_codebook` rotates through active entries for congested zones.
- `sinr_greedy` selects the best modeled SINR candidate without a gain threshold
  or cooldown.
- `congestion_priority` optimizes only the most severe, fullest zone each cycle.
- `hysteretic_adaptive` uses the configured SINR/PER objective, minimum gain,
  and cooldown.

Run the paired five-seed-or-more policy suite with:

```powershell
python scripts\evaluate_ris_policies.py --seed-count 5 --output-dir results\ris_policies
```

It exports per-run and summary CSVs plus policy-decision and OOB-command logs.
The evaluation uses synthetic severe-Z3 feedback and actual Laptop A simulator
packet outcomes; it is not observed congestion or RF data. Inject simulated
OOB loss with `--oob-loss-probability` (0 through 1) to exercise failures.
Adaptive-versus-neutral results are reported as measured, not guaranteed.

For the control-cycle diagram and an honest implemented/partial/unimplemented
feature list, see [docs/architecture.md](docs/architecture.md) and
[docs/implementation-status.md](docs/implementation-status.md).
For the detailed project walkthrough, protocol specification, wire framing,
message flows, simulator boundaries, and technical Q&A, see
[docs/project-protocol-report.md](docs/project-protocol-report.md).

## Validation

```powershell
python -m pytest -q
```

Run independent analytical checks of the RIS codebook and both channel paths:

```powershell
python -m validation.expected_vs_actual
```

This writes a CSV, Markdown report, and headless PNG under
`validation\results`. The supplied CAAF camera-ready DOCX is identified and its equations, quantizer
ranges, and reported values are mapped explicitly. Validation targets this
project's canonical codebook and channel calculations; published results from
different models are cited as context, not treated as expected simulator
outputs.
The supporting RIS literature supplied for context is catalogued in
`validation\results\references.md` after running this command.
The checked-in literature overview is [docs/paper-references.md](docs/paper-references.md).

Inspect captured length-prefixed TCP frames with:

```powershell
python -m tools.frame_inspector --input capture.bin
```

Laptop C's optional dashboard includes a Packet Inspector panel for the latest
validated peer frame. The transport distinction and illustrative binary PDU
layout are documented in [docs/packet-inspector.md](docs/packet-inspector.md).

The authoritative metric formulas, units, reporting field aliases, and
implementation references are catalogued in
[docs/metrics.md](docs/metrics.md). Regenerate it after definition changes with:

```powershell
python -m metrics.metric_definitions --write docs\metrics.md
```

Laptop C's native dashboard also provides a live 32-panel catwalk ring,
selectable panel details, extra PER/latency/goodput/OOB trend charts, and a
metric-reference tab. For a PNG without opening a GUI:

```powershell
python -m laptop_c.main --mock --duration 6 --headless-dashboard results\dashboard.png
```

Mock mode is synthetic test data and is labeled as such in the dashboard.
Omit `--mock` to render the final view from connected peers.

## Verified loopback evidence

A synchronized one-laptop A/B/C run can export a common run ID and receive
actual A and B telemetry on Laptop C:

```powershell
python -m laptop_c.main --config config\network.yaml --run-id RUN_LOOPBACK_20261214_S42 --duration 20
python laptop_b\main.py --mode listen --duration 15 --config-dir config --lap-c-ip 127.0.0.1 --run-id RUN_LOOPBACK_20261214_S42
python laptop_a\main.py --mode networked --lap-b-ip 127.0.0.1 --lap-c-ip 127.0.0.1 --run-id RUN_LOOPBACK_20261214_S42 --duration 12 --packet-budget 3000 --no-dashboard
```

The successful loopback acceptance run used run ID
`RUN_LOOPBACK_20261214_S42`. Laptop C exported run health and telemetry under
`results\RUN_LOOPBACK_20261214_S42`, while Laptop A exported its 50,000-device
packet accounting under `results\RUN_LOOPBACK_20261214_S42_summary.csv`.
This verifies the local TCP loopback; it is not a separate-laptop LAN or RF
hardware acceptance test.

## Reproducible report figures and PowerPoint

After generating the paired policy CSVs with `scripts\evaluate_ris_policies.py`,
create three figures and a five-slide report from those actual run rows:

```powershell
python -m reporting.make_ppt --input results\ris_policies\policy_runs.csv --output-dir results\reporting
```

The command fails on missing, incomplete, unpaired, or invalid results; it does
not synthesize report data. It writes the PowerPoint and its PDR, goodput, and
paired-delta PNG figures. All charts and slides identify the simulation scope;
these results are not measured RF performance. To generate only the figures,
run `python -m reporting.make_figures` with the same `--input` and
`--output-dir` options.

Use `--help` on each entry point for additional options. Laptop C writes CSV
reports under `results` as well.

## Important disclaimer

No physical RIS hardware, Sub-GHz radio link, or RF measurement is used. The
OOB control link is entirely simulated in software.

# Stadium RIS — Laptop A, B and C

Software simulation of stadium traffic, RIS/OOB control, and a supervisor
dashboard. Channel, RIS, and OOB radio behavior are simulated; laptop messages
travel over TCP on a trusted LAN.

## Setup

Clone the repository on each machine (or use one clone when running
everything on a single laptop). From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

The same `config\network.yaml` is used by all three programs. For a LAN
deployment, update its `laptop_a.host`, `laptop_b.host`, and `laptop_c.host`
values to the corresponding machines' LAN IPv4 addresses. Keep the configured
ports consistent on every machine. Laptop B listens on TCP 9002 for feedback
and control traffic from A. Laptop C receives both A and B telemetry on TCP
9003 by default. Allow those inbound ports through the relevant host firewalls.

## Run on three laptops

Run the following in separate PowerShell windows, on the indicated laptop.
Start C first, then B, then A. Use the same updated `config\network.yaml` on
each machine. Laptop C adopts the run ID from the first valid peer message; if
you supply `--run-id`, use the same value for all three programs.

**Laptop C** (the supervisor; `--dashboard` opens the optional Tkinter GUI):

```powershell
python -m laptop_c.main --config config\network.yaml --dashboard
```

**Laptop B** (listens for A's feedback and control connection):

```powershell
python laptop_b\main.py --mode listen --duration 0 --config-dir config
```

**Laptop A** (sends feedback to B and telemetry to C; replace the sample IP
with Laptop B's LAN address):

```powershell
python laptop_a\main.py --mode networked --lap-b-ip 192.168.1.39 --duration 0
```

In networked mode, A sends per-zone feedback to B. B sends scheduling updates
and, when its optimizer selects a change, RIS updates back to A; A validates,
applies, and acknowledges them. These are software-simulated channel/control
effects carried over TCP; no physical radio or RIS hardware is involved.

Press **Ctrl+C** in each window to stop. Laptop A and B also read run settings
from the shared config, so `--duration 0` keeps them running until interrupted.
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

Omit `--duration 30` to leave it running until Ctrl+C. Add `--visualize` if you
also want Laptop C to save a 3D stadium snapshot on exit.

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
# Window 1 — Laptop C
python -m laptop_c.main --config config\network.yaml --dashboard
```

```powershell
# Window 2 — Laptop B
python laptop_b\main.py --mode listen --duration 0 --config-dir config
```

```powershell
# Window 3 — Laptop A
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

For the control-cycle diagram and an honest implemented/partial/unimplemented
feature list, see [docs/architecture.md](docs/architecture.md) and
[docs/implementation-status.md](docs/implementation-status.md).

## Validation

```powershell
python -m pytest -q
```

Use `--help` on each entry point for additional options. Laptop C writes CSV
reports under `results` as well.

## Important disclaimer

No physical RIS hardware, Sub-GHz radio link, or RF measurement is used. The
OOB control link is entirely simulated in software.

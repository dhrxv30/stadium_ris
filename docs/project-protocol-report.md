# Stadium RIS Project and Protocol Report

## 1. Purpose and scope

This report describes the repository as implemented: its three logical
components, their process and message flows, TCP application framing, message
schemas, queue/channel/control behavior, outputs, validation tools, limits, and
questions that matter when operating or extending it.

The project is a **software simulation and telemetry/control prototype**. TCP
messages between laptops are real network traffic. Stadium users, packet
delivery, wireless channel quality, RIS panels, and the OOB radio acknowledgments
are modeled in software. It does not configure physical RIS hardware, transmit
on a Sub-GHz radio, or produce measured RF results.

The report focuses on the current runtime path, not only the declarative
protocol-v1 schema. This distinction matters: the repository has a canonical
message schema, a normalized telemetry envelope, and several compatibility/
control message shapes that are all JSON over the same length-prefixed TCP
framing.

## 2. System at a glance

| Component | Responsibility | Main input | Main output |
|---|---|---|---|
| **Laptop A** | Generates logical stadium traffic, maintains bounded UL/DL queues, simulates delivery and feedback, applies B's acknowledged control updates. | YAML configuration; scheduling/RIS updates from B; optional supervisory commands. | Per-zone feedback to B; telemetry to C; run metrics and CSVs. |
| **Laptop B** | Tracks zone feedback, classifies congestion, chooses service weights and RIS policy actions, runs RIS candidate evaluation, simulates OOB command/ACK, and asks A to apply control changes. | A's feedback and A's application ACKs. | Scheduling/RIS application updates to A; controller telemetry to C; B CSV reports. |
| **Laptop C** | Receives and validates A/B telemetry, reconciles run/peer state, samples history, displays status/dashboard, and exports monitoring CSVs. | Telemetry from A and B. | Local dashboard/terminal display and CSV exports. |

```mermaid
flowchart LR
    A["A: traffic, queues, simulated channel"] -->|"FEEDBACK_REPORT over TCP"| B["B: scheduler, policies, optimizer"]
    B -->|"SCHEDULING_UPDATE / RIS_STATE_UPDATE over same TCP connection"| A
    A -->|"application ACK for control update"| B
    B -.->|"simulated OOB command and simulated ACK"| R["B's virtual panel model"]
    A -->|"TELEMETRY_A over TCP"| C["C: supervisor and dashboard"]
    B -->|"TELEMETRY_B over TCP"| C
```

The logical population defaults to 50,000 endpoints over five zones:
5,000 sources and 5,000 receivers per zone. The endpoints are NumPy-backed
simulation state, not 50,000 operating-system processes, sockets, or
independently networked devices.

The 32 virtual panels are assigned to zones as `[7, 7, 6, 6, 6]`. The shared
codebook has eight entries (`CB_0` through `CB_7`), with `CB_0` neutral. Zone
labels are `Z1`–`Z5`; panel labels are `P1`–`P32`.

## 3. Runtime topology and connections

### 3.1 Current connections

| Direction | TCP endpoint | Purpose | Application-level response |
|---|---|---|---|
| A → B | A connects to B's configured listener, default port `9002`. | A sends per-zone `FEEDBACK_REPORT` messages. | No feedback-acceptance ACK is sent for each report. |
| B → A | Reuses the established A-to-B TCP connection. | B sends `SCHEDULING_UPDATE` and `RIS_STATE_UPDATE`. | A returns `ACK_SCHEDULING` or `ACK_RIS_UPDATE`. |
| A → C | A connects to C, default port `9003`. | Periodic `TELEMETRY_A`. | No application ACK. |
| B → C | B connects to C, default port `9003`. | Periodic `TELEMETRY_B`. | No application ACK. |
| C listener | C binds to the configured host and port(s). | Receives A and B telemetry. If both telemetry ports are the same, one listener identifies the peer from the message source. | C validates and records; it does not reply with a telemetry ACK. |

The A-to-B socket is held in A under the name `oob_sock`, but the socket itself
is an ordinary TCP connection over the LAN. The **OOB radio behavior is not
carried on that socket**: B simulates command delivery, delay, loss, retries,
and panel acknowledgments internally.

Laptop A also opens a server socket on its configured `laptop_a.port` (default
`9001`) for an initialization/supervisory-command interface. It sends an
initialization object when a client connects and can accept commands such as
pause/resume and traffic-profile changes. The current C live entry point shown
in this project primarily runs telemetry listeners for A/B on C's port `9003`;
the `9001` interface is distinct from that A/B-to-C telemetry path.

### 3.2 Connection behavior

- B accepts A connections with an asyncio TCP server. It reads arbitrary TCP
  chunks, decodes complete frames, and closes idle connections after the
  configured timeout (default 30 seconds).
- A attempts to connect to B and C and retries failed connections during its
  simulation loop (about every 3 seconds).
- B starts its telemetry-to-C loop once it has adopted an expected run ID from
  an A feedback message; it retries C connections using the configured
  reconnect interval (default 2 seconds).
- C is a receiver, not a TCP client for the primary A/B telemetry channels.
- The default C listeners share port `9003` for both peers. C infers whether a
  connection is A or B from the normalized message source.

The LAN deployment example and Windows firewall guidance are in the
[README three-laptop setup](../README.md#run-on-three-laptops). Keep destination
`host` values and port numbers consistent on all clones; server `bind_host`
values must allow the intended interfaces.

## 4. End-to-end process

### 4.1 Startup

1. Each process loads its relevant YAML configuration. A and B load
   `network.yaml`, `stadium.yaml`, and `ris.yaml`; C loads `network.yaml`.
2. A constructs the logical population, traffic generator, queues, receiver
   model, feedback accumulator, and metrics registry. It binds its
   supervisory/initialization server and, in networked mode, attempts B and C
   connections.
3. B builds zone state, its scheduler, its panel registry and geometry, its
   channel evaluator/optimizer, its software OOB controller, and the periodic
   closed-loop task. It listens for A.
4. C binds its telemetry listener(s), initializes supervisor state and exports,
   and starts its terminal view. Its Tkinter dashboard is optional and local to
   C.
5. A, B, and C should use the same explicit `run_id` for a coordinated run.
   B's first valid A message establishes its expected telemetry run ID. C can
   adopt the run ID from the first valid peer message if one was not specified.

### 4.2 A generates and processes traffic

At the default 10 Hz tick, A:

1. Optionally advances endpoint mobility.
2. Generates UL PDU dictionaries using the selected traffic profile.
3. Enqueues them in per-zone bounded UL queues. The normal preset targets
   5,000 packets/s in each of five zones (25,000 offered packets/s total).
4. Dequeues up to the configured per-tick processing budget. The default
   `packet_budget_per_tick` is 3,000 per tick in each direction, or nominally
   30,000 per second at 10 Hz; it is a simulation service budget, not LAN
   throughput.
5. Evaluates DL packets against its simulated per-receiver channel model.
   Successful packets are delivered; failures may be re-enqueued for up to
   three retransmissions, after which an unsuccessful packet becomes a
   terminal drop.
6. Updates metrics and, when a feedback window closes (default 1 second),
   aggregates the measurements.
7. Sends telemetry to C at a maximum of about 2 Hz and maintains/retries
   network connections.

Each zone has a 25,000-PDU UL queue and a 25,000-PDU DL queue by default.
Queue overflow uses the configured drop policy; the A runtime defaults to
tail drop. Scheduling across zones defaults to round-robin until B changes it.

**Important current data-plane boundary:** B does not expose a user-data
listener. A's optional `--lap-b-data-port` defaults to `0` (disabled). In the
usual networked setup, A therefore simulates the packet path locally rather
than sending actual per-PDU batches to B. The active A↔B LAN protocol is
feedback and control, not a functioning remote UL/DL forwarding service.

### 4.3 A reports feedback to B

For each feedback window, A creates one `FEEDBACK_REPORT` per zone, each with
its own monotonically increasing zone sequence number. The report carries
window wall-clock timestamps, queue occupancy and capacity, generated/
delivered/dropped deltas, and optional SINR/PER/traffic-rate estimates.

A queues outgoing feedback in memory, bounded at 1,000 messages. Messages older
than 5 seconds are expired instead of sent. TCP connection success is not an
application-level confirmation that B accepted the report.

### 4.4 B admits feedback and classifies zones

B decodes and validates the framed JSON message, checks that it is addressed to
B, adopts or checks the `run_id`, and passes accepted reports to its
`ZoneManager`. For a given zone, B rejects duplicate message IDs, repeated or
decreasing sequence numbers, unknown zones, and reports older than the
configured feedback age (default 5 seconds).

PDR in the feedback window is:

```text
delivered / (delivered + terminally_dropped)
```

When there are no final outcomes, PDR is undefined (`None`), not zero. Queue
ratio is `queue_occupancy / queue_capacity` when capacity is available.

The default congestion classifier uses both queue and PDR thresholds:

| State | Queue/PDR trigger (any applicable condition) |
|---|---|
| NORMAL | Queue ratio below 0.40 and PDR is at least 0.995 or unavailable. |
| MODERATE | Queue ratio at least 0.40, or PDR below 0.995. |
| CONGESTED | Queue ratio at least 0.70, or PDR below 0.98. |
| SEVERE | Queue ratio at least 0.90, or PDR below 0.95. |
| UNKNOWN | Queue ratio unavailable and no PDR trigger applies. |

These are default thresholds. The state machine requires two consecutive
samples to worsen state and three to improve it, avoiding rapid state
oscillation. The scheduler records a decision for each zone each control
iteration. RIS policy actions normally consider congested/severe zones, with
one-time policies having their own initialization behavior.

### 4.5 B schedules and selects a RIS action

The default congestion-aware scheduler uses relative weights of `1.0`,
`1.25`, `1.60`, and `2.0` for NORMAL, MODERATE, CONGESTED, and SEVERE states.
It can reduce a weight by a factor of `0.90` for a zone whose SINR is at least
20 dB. It has a 3-second per-zone decision cooldown. These values are
controller parameters, not guaranteed-optimal allocation rules.

Every loop interval (default 5 seconds), B sends a scheduling update to A. A
validates one weight per zone, nonnegative finite weights with a positive
total, a recognized schedule policy, and service multipliers in the range
1.0–2.0. A updates its local queue scheduler and replies with an application
ACK.

The default `hysteretic_adaptive` RIS policy uses B's simulated channel
optimizer for zones eligible for action. The optimizer evaluates the shared
finite codebook over repeatable samples, then uses a SINR/PER objective and a
minimum-gain threshold/cooldown. Other selectable policies are:

- `neutral`: keep panels at `CB_0`.
- `static_focus`: assign a fixed focus entry per zone once.
- `seeded_random`: select reproducible non-neutral entries once per zone.
- `cyclic_codebook`: cycle entries for eligible congested zones.
- `sinr_greedy`: choose the best modeled SINR candidate without minimum gain
  threshold or cooldown.
- `congestion_priority`: focus on the most severe/full eligible zone.
- `hysteretic_adaptive`: default objective/threshold/cooldown behavior.

Candidate evaluation is a model calculation, not an observation of a real
radio link. B's channel evaluator and A's per-PDU receiver model are separate
simulators; a modeled improvement predicted by B does not guarantee improved
delivery outcomes in A.

### 4.6 OOB simulation, zone transaction, and A's application

For a selected zone codebook, B:

1. Reserves one software OOB command per panel in that zone. A panel cannot
   have more than one active command by default.
2. Simulates each command's delay and random loss. The default one-way delay
   is 50 ms, loss probability 0.05, retry limit 3 (up to 4 attempts total),
   attempt timeout 2 seconds, and command validity window 10 seconds.
3. Waits for every panel's simulated ACK. If any panel command fails, B does
   not send the complete zone update to A.
4. If all panel commands ACK, sends one `RIS_STATE_UPDATE` containing the
   entire zone's panel set, the shared codebook version, target zone, and
   next per-panel configuration versions.
5. Waits up to 5 seconds for A's application ACK. A validates the entire
   update (including all panel IDs, target-zone membership, codebook version,
   unique panel entries, active flags, and each version being exactly the
   current version plus one) before mutating panel state.
6. Only after A's ACK does B update its local panel registry and evaluate the
   simulated post-update candidate result.

The transaction invariant is: B only considers the zone update applied after
the simulated per-panel acknowledgments and A's complete application ACK.
A's duplicate-update cache is bounded at 10,000 IDs. Repeating the same ID and
type is acknowledged as already applied; reusing an ID for a different type
is rejected.

This is not a distributed database transaction. A connection loss or ACK
timeout can leave the sender uncertain about whether a remote side applied an
update. The current code does not provide durable transaction logs or a
cross-process recovery protocol.

### 4.7 C observes, reconciles, and exports

A and B each send periodic telemetry to C. C:

- Parses complete frames and JSON objects.
- Normalizes supported envelope aliases.
- Checks version, message type, source/destination, ID, timestamp/skew, run ID,
  sequence number, zone and panel labels.
- Tracks accepted IDs, per-peer sequence gaps, stale/duplicate/invalid counts,
  connection state, last receive time, and frame bytes.
- Rejects a peer message if its run ID differs from C's expected run.
- Updates the supervisor model, terminal dashboard, optional graphical
  dashboard, and periodic CSV exports.

The default peer health becomes stale after 5 seconds without a valid message.
C's history samples are bounded (up to 300 samples, approximately five
minutes at 1 Hz); its event and recent-decision buffers are also bounded.

## 5. TCP frame format and byte accounting

### 5.1 Actual application framing

Every current TCP application frame is:

```text
+----------------------+------------------------------------------+
| 4-byte length prefix | exactly N bytes of UTF-8 JSON             |
+----------------------+------------------------------------------+
```

- The prefix is an unsigned 32-bit integer in **big-endian/network byte
  order** (`struct` format `>I`).
- `N` is the byte length of the JSON body after UTF-8 encoding, not a Unicode
  character count.
- The prefix does not include its own 4 bytes.
- The configured body maximum is **1,048,576 bytes (1 MiB)**. The maximum
  complete application frame is therefore **1,048,580 bytes** (1 MiB + 4).
- TCP/IP/Ethernet headers, retransmissions, TLS overhead, and radio framing
  are not included in that application-frame size. The protocol does not add
  TLS.
- JSON size varies with field values, optional fields, payload content, and
  whitespace. There is no single fixed size for a `FEEDBACK_REPORT` or
  telemetry message.
- For example, the JSON body `{}` is 2 bytes (`7B 7D`); its complete frame is
  6 bytes: `00 00 00 02 7B 7D`.

The 1 MiB maximum is configured in the common framing default and
`config/network.yaml`; A's low-level socket helper also enforces a 1 MiB
maximum. Keep these limits aligned across the nodes.

### 5.2 Stream behavior

TCP is a byte stream, not a message transport. A receiver must handle:

- A prefix split across multiple `recv`/read calls.
- A JSON body split across many reads.
- Multiple complete frames arriving in one read.
- A complete frame followed by a partial next frame.

B's `FrameDecoder` incrementally buffers bytes and can return multiple frames.
C reads exactly four prefix bytes, validates the declared length, then reads
exactly that many body bytes. A's socket helper keeps a byte buffer and extracts
all complete frames available. Declared lengths above the configured cap are
framing errors; truncated streams are connection errors.

### 5.3 JSON serialization notes

The message body is a UTF-8 JSON object. Several writers use compact separators
(`,` and `:` without extra spaces); A's helper for some feedback/control frames
uses the standard `json.dumps` spacing. This changes body byte count but not
the frame structure. Writers that use `allow_nan=False` reject NaN/Infinity;
all protocol values should be finite JSON numbers.

### 5.4 Illustrative binary PDU is not the active wire format

`common.pdu_codec` defines an **illustrative** binary PDU header for codec
round-trip tests and inspection. It is not the A↔B user-data wire protocol.
The current A/B PDU-batch representation, where used, is JSON inside the same
four-byte-length-prefixed TCP framing.

The illustrative header is 42 bytes, big-endian:

| Offset | Bytes | Field | Meaning |
|---:|---:|---|---|
| 0 | 4 | Magic | ASCII `SRP1` |
| 4 | 1 | Version | `1` |
| 5 | 1 | Direction | `1` UL, `2` DL |
| 6 | 2 | Flags | Reserved; must be zero |
| 8 | 8 | PDU ID | Unsigned integer |
| 16 | 4 | Sequence | Unsigned integer |
| 20 | 4 | Source device | Unsigned integer |
| 24 | 4 | Destination device | Unsigned integer |
| 28 | 1 | Source zone | Zero-based `0`–`4` |
| 29 | 1 | Destination zone | Zero-based `0`–`4` |
| 30 | 1 | Priority | Unsigned integer |
| 31 | 1 | Service class | `0` realtime, `1` streaming, `2` interactive, `3` background |
| 32 | 2 | Payload size | Unsigned byte count |
| 34 | 8 | Generation time | IEEE-754 binary64 seconds |
| 42 | variable | Payload | Exactly the declared payload size |

That codec supports up to 65,535 payload bytes due to its 16-bit payload-size
field. It does not wrap itself in the TCP frame automatically.
See [Packet Inspector](packet-inspector.md) for the corresponding example hex.

## 6. Message formats and validation

### 6.1 Canonical A↔B protocol-v1 envelope

`common/messages.py` and `common/schemas.py` define the canonical envelope:

| Field | Required? | Type/meaning |
|---|---|---|
| `version` | Yes | Integer protocol version; current value is `1`. |
| `type` | Yes | Message type, e.g. `FEEDBACK_REPORT` or `HEARTBEAT`. |
| `msg_id` | Yes | Unique message identifier used for deduplication. |
| `src` | Yes | Node label `A`, `B`, or `C`. |
| `dst` | Yes | Node label `A`, `B`, or `C`. |
| `ts` | Yes | Sender wall-clock Unix epoch timestamp in seconds. |
| `run_id` | Yes | Identifies the experiment/run across nodes. |
| `payload` | Yes | JSON object whose schema depends on `type`. |
| `zone_id` | Optional | `Z1`–`Z5`; required for per-zone feedback. |
| `panel_id` | Optional | `P1`–`P32`. |
| `correlation_id` | Optional | Correlates related messages when used. |

Types are validated, NaN/Infinity are not accepted by the strict encoders, and
semantic checks include zone/panel labels, timestamp ordering, numeric ranges,
codebook labels/version, and queue constraints. The main live A→B feedback
message follows this envelope.

#### `FEEDBACK_REPORT` payload

Required: `seq`, `window_start`, `window_end`, `queue_occupancy`,
`queue_capacity`, `generated`, `delivered`, `dropped`.

Optional: `mean_sinr_db`, `per`, and `traffic_rate_pps`.

`seq` is per-zone and increasing. `window_start` and `window_end` are epoch
seconds. Queue values and counts are nonnegative integers. `queue_capacity`
must be positive and occupancy cannot exceed it. PER, when present, is in
`[0, 1]`.

Other declarative payload schemas include `HEARTBEAT`, `RIS_COMMAND`,
`RIS_ACK`, `TELEMETRY_EVENT`, and `CONTROLLER_STATE`. Their existence in
`common/schemas.py` does not mean each is used as a live network exchange in
the A/B/C control cycle: notably, the panel OOB command/ACK is currently
simulated in-process in B.

### 6.2 C telemetry envelope

The telemetry helper in `common/telemetry_messages.py` emits an envelope with
these names:

```text
protocol_version, msg_type, message_id, source, destination, timestamp,
run_id, seq, zone_id, panel_id, correlation_id, payload
```

The sequence and zone/panel/correlation fields may be `null`. The timestamp is
wall-clock epoch seconds. A and B send `TELEMETRY_A` and `TELEMETRY_B`
respectively, with the nested payload containing their latest state/metrics.

C's `normalize_message()` accepts this shape and also translates aliases such
as `version` → `protocol_version`, `type` → `msg_type`, `src` → `source`,
`dst` → `destination`, `ts` → `timestamp`, and `msg_id` → `message_id`.
It also recognizes selected older `message_type` messages. This is a
compatibility layer; callers should not infer that every accepted legacy
shape has the same strict payload validation as canonical A↔B feedback. For
some incomplete legacy messages the normalizer fills missing timestamp, ID,
or run ID values (`RUN_001`) locally. New senders should always send their own
stable message ID, wall-clock timestamp, and actual run ID rather than relying
on these compatibility defaults.

### 6.3 Current custom control-message shape

The live B→A scheduling and RIS-application updates use custom objects rather
than the canonical `version/type/src/dst/payload` envelope. They still use the
same four-byte length-prefixed TCP framing and are sent back over A's existing
connection.

Schematic scheduling update:

```json
{
  "message_type": "SCHEDULING_UPDATE",
  "update_id": "schedule-...",
  "zone_weights": {"Z1": 1.0, "Z2": 1.25, "Z3": 2.0, "Z4": 1.0, "Z5": 1.0},
  "schedule_policy": "weighted",
  "zone_service_multipliers": {"Z1": 1.0, "Z2": 1.0, "Z3": 2.0, "Z4": 1.0, "Z5": 1.0}
}
```

Schematic RIS zone update:

```json
{
  "message_type": "RIS_STATE_UPDATE",
  "update_id": "ris-...",
  "cmd_id": "...",
  "config_version": 1,
  "zone_id": "Z3",
  "codebook": "CB_3",
  "codebook_version": "cb1-...",
  "panels": [
    {
      "panel_id": "P15",
      "config_version": 1,
      "target_zones": ["Z3"],
      "active": true
    }
  ]
}
```

The actual panel list includes every panel assigned to the zone, not only the
single schematic example above. A replies with `message_type` set to
`ACK_SCHEDULING` or `ACK_RIS_UPDATE`, echoes `update_id`, and includes a
`status` such as `applied` or `rejected`; RIS ACKs also carry the codebook
version. B checks the expected ACK type, update ID, status, and RIS codebook
version.

### 6.4 Validation and sequencing at each receiver

**B receiving A feedback**

- Checks protocol version, required envelope/payload types and semantics.
- Requires destination `B`.
- Adopts the first run ID, then rejects reports from a different run.
- Checks per-zone sequence and message-ID duplication.
- Rejects a `window_end` older than the configured stale threshold.
- Updates cumulative zone counters and congestion state only on acceptance.

**C receiving A/B telemetry**

- Normalizes the envelope, then validates version, type, source/destination,
  nonempty run/message IDs, timestamp and maximum future clock skew, optional
  sequence, zone, and panel fields.
- Enforces the source expected for the listener or inferred connection.
- Adopts or enforces the run ID.
- Rejects repeated message IDs and non-increasing sequence values, while
  counting sequence gaps.
- Marks a peer stale after no valid messages arrive for the stale interval.

**A receiving B control updates**

- Validates the whole update before changing state.
- Validates all zone labels and exact zone-map cardinality for schedule
  updates, finite and nonnegative weights, and service multipliers in `[1, 2]`.
- For RIS updates, validates codebook identity, zone membership, unique panel
  IDs, active state type, and the next expected version per panel.
- Caches recently applied update IDs for duplicate handling.

## 7. PDU, channel, and scheduling model

### 7.1 Logical PDU fields

The traffic generator creates JSON-serializable dictionaries with fields such
as `pdu_id`, `seq_num`, `src_device`, `dst_device`, `src_zone`, `dst_zone`,
`direction`, `priority`, `service_class`, `payload_size`, `gen_time`, and
`status`. IDs, zones, and service classes are logical simulation attributes.
`payload_size` is a modeled application payload length; the standard path does
not send that many opaque user payload bytes as an independent binary blob.

Traffic profile kinds are constant bit/packet rate (CBR), Poisson, burst, and
congestion. Presets include light, normal, heavy, burst-Z2, congestion-Z4, and
uneven. Zone rates in the profile represent the total zone rate, not a rate
per individual source.

### 7.2 Queue accounting and delivery outcomes

A maintains separate bounded UL and DL queues per zone, with configurable
tail-drop, head-drop, or priority-drop overflow behavior. Queue scheduling can
be round-robin, weighted, or priority-first. B's scheduling update adjusts
weights and service multipliers used by A's local dequeue behavior.

Metrics distinguish:

- **Generated**: logical packets created.
- **Delivered**: packet with a successful simulated final outcome.
- **Terminally dropped**: packet whose retry opportunity is exhausted or
  which is discarded by a terminal queue/drop event.
- **Pending**: queued or in-flight packet not yet assigned a final outcome.
- **Failed attempt/retry**: attempt-level events, not additional unique
  terminal packet outcomes.

The intended accounting invariant is:

```text
generated = delivered + terminally_dropped + pending
```

PDR is `delivered / (delivered + terminally_dropped)`. Pending packets and
failed attempts are excluded. A's final empty-denominator display uses 0.0;
C represents undefined rates as `None`/blank.

### 7.3 A's per-packet channel

A's `ReceiverModel` computes a per-device simulated SINR using configured
path loss, receiver position, zone attenuation, stochastic NLoS loss,
Gaussian fading, interference, and the shared codebook-derived RIS zone gain.
The model maps SINR to a PER using a sigmoid and samples a delivery outcome.
There is a hard low-SINR cutoff. Latency combines modeled propagation,
processing, time-in-queue, and optional NLoS delay.

The model's result is an output from configured assumptions and seeded
randomness. Its PER estimate is not the same quantity as final empirical
terminal loss in a run.

### 7.4 B's channel and optimizer

B uses a separate `ChannelEvaluator` for candidate evaluation. Its documented
assumptions include path loss, direct and RIS-assisted modeled paths, panel
geometry, shadowing, NLoS extra loss, thermal noise, an array/codebook gain,
and a sigmoid PER approximation. B samples receiver positions within a zone
for repeatable comparisons.

The optimizer evaluates the current codebook and the finite candidate set.
Its default objective is:

```text
objective = modeled_SINR_dB - per_penalty_weight * modeled_PER
```

It applies the candidate with the best objective only if the selected
improvement meets the configured minimum and cooldown rules (policy-specific
settings can override these). This is finite candidate search, not proof of
global optimality.

### 7.5 Shared RIS codebook

`common/codebook.py` is the runtime source of truth; `codebook.json` and
`codebook.csv` are inspectable/catalog outputs. Codebook labels at message
boundaries use `CB_<n>`, without leading zeroes. A version string and full
SHA-256 fingerprint allow peers and reports to detect configuration mismatch.

`CB_0` is neutral and yields exactly 0 dB. Active entries use phase quantization,
array-factor/zone-sector assumptions, configured element counts and a gain cap.
Panel-to-zone mapping is fixed and validated against the configured
`[7, 7, 6, 6, 6]` layout. Zone gain across serving panels is modeled as a
power-average; it does not claim coherent inter-panel addition.

## 8. Telemetry, dashboard, and artifacts

### Laptop A

A's telemetry includes population totals, per-zone device counts, UL/DL
traffic summaries, per-zone queue/channel estimates, latency summaries, and
rolling throughput. Its CSV output includes run summary and zone-level data;
optional sampled PDU lifecycle/feedback rows are bounded and controlled by
runtime options.

### Laptop B

B's telemetry includes zone congestion state, queue/PDR/SINR/PER state,
scheduler and RIS policy decisions, panel configurations and versions, OOB
simulator counters, and codebook version/fingerprint. B writes controller,
zone, panel, scheduler, optimizer, policy, and OOB reports under its run
directory.

### Laptop C

C merges the latest A/B values into a supervisor view. Its CSV exporter
creates six files per run:

1. `system_metrics.csv`
2. `zone_metrics.csv`
3. `pdu_events.csv`
4. `oob_events.csv`
5. `ris_panel_states.csv`
6. `run_summary.csv`

C's optional dashboard provides live metrics, zone and panel details, history
plots, events, and a Packet Inspector preview. Packet inspection is at the
application layer: it shows the received length-prefixed JSON frame, not
Ethernet/IP packets or a radio capture.

### Supporting tools

- `scripts/run_experiments.py`: paired simulated baseline/scheduling/adaptive
  comparisons.
- `scripts/evaluate_ris_policies.py`: multi-seed policy evaluation with
  synthetic feedback and policy/OOB logs.
- `validation/expected_vs_actual.py`: independent analytical codebook/channel
  checks and report generation.
- `metrics/metric_definitions.py`: authoritative metric definition registry
  and catalogue generator.
- `tools/frame_inspector.py`: reads length-prefixed application-frame
  captures/hex and the illustrative binary PDU.
- `reporting/make_figures.py` and `reporting/make_ppt.py`: figure and
  PowerPoint generation from validated policy-run CSVs.

Interpret reported numbers using [Metric Catalogue](metrics.md). PDR/loss
fractions, percentage aliases, per-window values, cumulative counters,
pending packets, simulated goodput, and live rolling throughput have different
scopes and should not be compared as if interchangeable.

## 9. Configuration and operation

Important shared settings are in:

- `config/network.yaml`: bind/destination addresses, ports, message limits,
  connect/read/idle timeouts, retry interval, stale interval, dedupe window,
  clock-skew allowance, seed, duration, output path, and log level.
- `config/stadium.yaml`: five zone IDs and source/receiver counts.
- `config/ris.yaml`: panel distribution, codebook size, initial codebook,
  scheduler/policy, model parameters, optimizer interval/cooldown/minimum
  gain, and software OOB delay/loss/retry settings.

For three laptops, use the same run ID, protocol/codebook versions, zone/panel
configuration, and port assignments. Use stable LAN addresses and permit
inbound TCP 9002 on B and 9003 on C on the trusted Private network profile.
The default repository hosts are loopback examples; replace the destination
hosts with the actual LAN addresses on every clone.

An orderly launch is C, then B, then A. Start C first so its telemetry listener
is ready; start B so its feedback listener is ready; then start A. Confirm
that B accepts A feedback and that C reports both peers connected. Press
Ctrl+C on each process for orderly shutdown and report/export handling.

The A/B/C code has had loopback TCP integration coverage. A concurrent
three-physical-laptop LAN acceptance run and performance certification across
physical machines are not claimed in the current implementation-status
document.

## 10. Security, reliability, and design boundaries

- The transport is TCP but **not TLS-encrypted** and does not authenticate
  peers cryptographically. Message `source`, `destination`, `run_id`, and
  version fields are validation metadata, not credentials.
- This is intended for a trusted private LAN. Do not expose its listeners to
  the public Internet or an untrusted shared network.
- TCP preserves byte order within a connection but does not guarantee that an
  application accepted a message. Feedback and telemetry lack per-message
  application ACKs. Scheduling/RIS control has an application ACK.
- Runtime pending queues, recent IDs, event histories, and counters are in
  memory. They are bounded, but not durable across process restarts.
- A message can be lost when a connection fails after local send completion;
  the current design is not a persistent message broker.
- The B software OOB simulator is deterministic for configured seeds but
  uses a seeded pseudo-random loss draw. It is not a physical radio link and
  its ACK is not evidence that hardware changed state.
- A's packet-channel simulator and B's candidate-evaluation simulator are
  distinct models. Their output is not physically calibrated or guaranteed
  to agree.
- The user-data plane from A to B is incomplete/disabled by default. The
  working control-feedback loop should not be described as real remote PDU
  forwarding.

## 11. In-depth questions and answers

### Protocol and bytes

**Q1. Does one TCP read equal one protocol message?**  
No. TCP may return half a header, half a body, several frames, or any other
chunking. The four-byte length prefix and buffered decoder reconstruct message
boundaries.

**Q2. Does the 1 MiB cap include the prefix?**  
No. It caps the JSON body. A maximum-sized complete application frame is
1,048,576 + 4 = 1,048,580 bytes.

**Q3. Is a feedback frame a fixed number of bytes?**  
No. JSON fields and numeric-string lengths vary. The `N` prefix is computed
from the final UTF-8 body bytes.

**Q4. Is the 42-byte binary header what A and B actually exchange?**  
No. It is an illustrative codec. The live network messages are JSON frames.

**Q5. Are all messages governed by one envelope schema?**  
Not yet. A→B feedback uses the canonical `version/type/msg_id/src/dst/ts`
envelope; A/B→C telemetry uses the `protocol_version/msg_type/message_id/
source/destination/timestamp` envelope; B→A application-control updates use a
custom `message_type` shape. C normalizes aliases for compatibility.

**Q6. Is every declared protocol message type active?**  
No. The common schema declares more message types than the main live path
uses. For example, the OOB `RIS_COMMAND`/`RIS_ACK` concepts are simulated
internally by B; the zone application update to A is `RIS_STATE_UPDATE`.

### Control and reliability

**Q7. What does an ACK prove?**  
An A application ACK proves A accepted/applied the corresponding scheduling
or RIS update under its validation rules. It does not prove physical hardware
was programmed. A simulated OOB ACK only proves the internal software model
generated an ACK.

**Q8. Why wait for both panel and A ACKs?**  
B waits for all simulated panel-command outcomes before presenting a complete
zone configuration to A, then waits for A to validate/apply the whole set.
This keeps B's panel registry from advancing before the simulated panel group
and A's channel state agree.

**Q9. Is the zone update atomic across laptops under every failure?**  
Validation/application on A is performed as a complete update, and B updates
its registry after A's ACK. But there is no durable distributed transaction
log. A lost ACK can leave B uncertain whether A applied the update.

**Q10. Does A receive an ACK for every feedback report?**  
No. The TCP write is not a B acceptance ACK. B tracks rejection/acceptance
locally; A expires old unsent feedback and bounds its in-memory pending list.

**Q11. How are duplicate feedback and controls handled?**  
B checks feedback `msg_id` and per-zone `seq`; C tracks telemetry message IDs
and peer sequence numbers; A caches control `update_id` values and handles a
repeat of an already-applied same-type control as a duplicate.

**Q12. What happens when A and C have different run IDs?**  
C rejects the mismatched telemetry after its expected run is established.
B adopts A's run ID for feedback processing and B→C telemetry. For clarity,
launch all three with one explicit unique run ID.

### Simulation semantics and metrics

**Q13. Are the 50,000 endpoints real network clients?**  
No. They are logical endpoints in one simulator process using vectorized
arrays. Only the three application processes communicate over TCP.

**Q14. Does Laptop A send every simulated packet to B?**  
Not in the default deployment. B has no user-data listener, and A's optional
data port is disabled by default. The running network path exchanges
aggregated feedback and control, while packet behavior remains simulated by A.

**Q15. Why can PDR differ from `delivered / generated`?**  
PDR uses final outcomes only: delivered divided by delivered plus terminal
drops. Still-pending packets and repeated failed attempts are excluded.

**Q16. Is `PER` the same as the observed loss ratio?**  
No. PER is a modeled probability derived from simulated channel conditions.
Loss ratio is a run/window outcome fraction based on terminally dropped and
delivered packets.

**Q17. Can B predict an improvement that A does not observe?**  
Yes. The two components use different simplified channel models, sampling
schemes, and uncertainty. B's candidate score is not a guarantee of A's
subsequent packet results.

**Q18. Is the default five-seed policy result a proof of policy superiority?**  
No. It is a small, synthetic stress scenario. Results are reported as
measured simulator outcomes and are not guaranteed to favor adaptive control
or represent real network/RF performance.

### Operations and evolution

**Q19. Why does C use one port for A and B?**  
With equal configured telemetry ports, C starts one listener and classifies
each message by its validated source. Separate ports are supported when
configured, but all nodes must agree on the destinations.

**Q20. What clocks need to agree?**  
Feedback age and timestamp-skew checks use wall-clock epoch timestamps.
Keep laptop clocks synchronized. C rejects timestamps too far in the future
(default maximum skew 300 seconds); B rejects feedback older than its stale
window (default 5 seconds). Monotonic time is used for local elapsed/health
timing, not cross-machine message timestamps.

**Q21. Is it safe to bind to `0.0.0.0`?**  
That listens on all local interfaces; it is necessary for LAN reachability
when the service must accept remote peers. Pair it with a Private-profile
firewall rule limited to the required TCP ports and trusted LAN.

**Q22. What is required to add a new wire message?**  
Define its name, envelope, payload types/ranges, direction, run-ID and
sequence semantics, size expectations, receiver behavior, duplicate/stale
policy, and ACK/failure behavior. Then update the canonical schema and
validators, any telemetry normalizer/supervisor routing, writer/reader code,
tests, metrics/reporting, and protocol documentation. Prefer one envelope
convention for new messages rather than extending compatibility aliases.

**Q23. What should be done before calling the system production-ready?**  
Unify and version the envelope/control schemas; add authenticated encrypted
transport; define durable/replay-safe delivery and reconnect semantics;
implement and test a real data-plane service if remote PDU forwarding is
required; run physical multi-laptop acceptance tests; measure resource limits;
and validate simulator models against appropriate measured/reference data
before making claims about real RF or stadium performance.

## 12. Source map

| Area | Main implementation |
|---|---|
| Framing and byte limits | [`common/framing.py`](../common/framing.py), [`common/constants.py`](../common/constants.py), [`config/network.yaml`](../config/network.yaml) |
| JSON envelope helpers and schemas | [`common/messages.py`](../common/messages.py), [`common/telemetry_messages.py`](../common/telemetry_messages.py), [`common/schemas.py`](../common/schemas.py), [`common/validation.py`](../common/validation.py) |
| Illustrative binary PDU | [`common/pdu_codec.py`](../common/pdu_codec.py), [`tools/frame_inspector.py`](../tools/frame_inspector.py) |
| Logical population and traffic | [`laptop_a/device_population.py`](../laptop_a/device_population.py), [`laptop_a/traffic_generator.py`](../laptop_a/traffic_generator.py) |
| Queues, channel and feedback | [`laptop_a/pdu_gateway.py`](../laptop_a/pdu_gateway.py), [`laptop_a/receiver_model.py`](../laptop_a/receiver_model.py), [`laptop_a/receiver_feedback.py`](../laptop_a/receiver_feedback.py) |
| A transport/control/runtime | [`laptop_a/main.py`](../laptop_a/main.py), [`laptop_a/metrics.py`](../laptop_a/metrics.py) |
| B validation, state, scheduler | [`laptop_b/controller.py`](../laptop_b/controller.py), [`laptop_b/zone_manager.py`](../laptop_b/zone_manager.py), [`laptop_b/scheduler.py`](../laptop_b/scheduler.py) |
| B RIS policy/model/OOB loop | [`laptop_b/ris_policies.py`](../laptop_b/ris_policies.py), [`laptop_b/ris_channel.py`](../laptop_b/ris_channel.py), [`laptop_b/ris_optimizer.py`](../laptop_b/ris_optimizer.py), [`laptop_b/oob_controller.py`](../laptop_b/oob_controller.py), [`laptop_b/closed_loop.py`](../laptop_b/closed_loop.py) |
| C receiver/supervisor/exports | [`laptop_c/telemetry_collector.py`](../laptop_c/telemetry_collector.py), [`laptop_c/supervisor.py`](../laptop_c/supervisor.py), [`laptop_c/csv_exporter.py`](../laptop_c/csv_exporter.py), [`laptop_c/main.py`](../laptop_c/main.py) |
| Codebook identity and model | [`common/codebook.py`](../common/codebook.py), [`codebook.json`](../codebook.json), [`codebook.csv`](../codebook.csv) |
| Metrics and project status | [`docs/metrics.md`](metrics.md), [`docs/implementation-status.md`](implementation-status.md), [`docs/architecture.md`](architecture.md) |
| Tests and reproducible analysis | [`tests/`](../tests), [`scripts/`](../scripts), [`validation/`](../validation), [`reporting/`](../reporting) |

To run validation and tests from the repository root:

```powershell
python -m pytest -q
python -m validation.expected_vs_actual
```


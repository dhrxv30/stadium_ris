# SHADOW RIS - Shared RIS Codebook (U1)

> **Simulation disclaimer:** All radio channels, RIS behaviour, virtual panel states and OOB communication in this project are simulated. No physical RIS hardware, RF measurements or real Sub-GHz communication are involved. Every gain in this package is the output of a simplified model, never a measurement.

This package is the single source of truth for the RIS codebook used by Laptop A (channel and gateway), Laptop B (controller) and Laptop C (supervisor). It also provides the one place where zone and panel IDs are translated between ints and labels.

## Files

| Path | Purpose |
|---|---|
| `common/codebook.py` | Codebook, gain model, panel layout, validation, export, CLI |
| `common/ids.py` | `Z1`/`P1` labels to and from ints. Keep your own if you already have one. |
| `tests/test_codebook.py` | 74 test cases for the codebook |
| `tests/test_ids.py` | 26 test cases for ID translation |
| `codebook_config.yaml` | Optional parameter file, loadable with `load_codebook()` |
| `codebook.csv`, `codebook.json`, `codebook_table.md`, `panel_zone_map.csv` | Generated exports (regenerate, do not hand-edit) |

Dependencies: Python 3.9 or later and the standard library only. PyYAML is needed only to load `.yaml` files, and your project already uses YAML. `pytest` is needed to run the tests.

## ID convention

| Item | Inside the code | At message boundaries |
|---|---|---|
| Codebook entry | int `0..N` | `"CB_0"`..`"CB_N"`, no leading zeros |
| Zone | int `1..5` | `"Z1"`..`"Z5"` |
| Panel | int `1..32` | `"P1"`..`"P32"` |

`CB_0` is the neutral (OFF) entry and always gives exactly 0 dB. JSON-schema patterns are exported as `codebook.LABEL_PATTERN`, `ids.ZONE_LABEL_PATTERN` and `ids.PANEL_LABEL_PATTERN`.

## Default codebook

Values are for 2-bit phase, 4 x 4 elements per panel and a 15 dB cap. They are model outputs, not measurements.

| Entry | Meaning | Gain in target zone(s) | Other zones |
|---|---|---|---|
| CB_0 | Neutral / OFF | 0 dB | 0 dB |
| CB_1 to CB_5 | Full-aperture beam on Z1 to Z5 | 6.82 dB | 0 dB |
| CB_6 to CB_7 | Half-aperture beam over Z1+Z5 and Z5+Z4 | 4.51 dB each | 0 dB |

The runtime uses eight entries total (CB_0..CB_7), matching `config/ris.yaml`.
Additional wide-beam entries remain available through `default_specs()` for explicit custom codebooks.

## Gain model

For an entry with `b` phase bits, `n` active azimuth elements and `n_el` elements per column:

```
G_peak = 10 log10(n * n_el)                                   (1) coherent array gain
eta(b) = [sin(pi/2^b) / (pi/2^b)]^2                           (2) phase-quantisation efficiency
AF(d)  = [sin(n psi) / (n sin psi)]^2, psi = pi*(dl)*sin(d)   (3) uniform linear array pattern
         (0 beyond 90 degrees from the steering direction)
AFbar  = mean of AF over the angular sector of the zone       (4)
G_unc  = G_peak + 10 log10(eta) + 10 log10(AFbar)             (5)
G      = 0 for CB_0;  min(Gmax, max(0, G_unc)) otherwise      (6)
G_zone = min(Gmax, 10 log10( mean over serving panels of 10^(G_p/10) ))   (7)
```

Report cross-references: `N_q = 2^b` is Eq. (11), `delta_phi = 360/2^b` is Eq. (12) and `eta(b)` is Eq. (13). Quantisation loss is 3.92, 0.91 and 0.22 dB for 1, 2 and 3 bits.

## Assumptions

- **Parameters:** element counts, phase bits, the 15 dB cap and the beam definitions are placeholders. Set them to your design.
- **Zone geometry:** zone centres and panel positions are read from Fig 1.1. Panels are spaced evenly from the top, with P1 at 0 degrees.
- **Combining:** the power-average in (7) is an assumption. Panels do not add coherently.
- **Gain floor:** the floor at 0 dB is a modelling convention. A mis-steered entry never reduces a link below the no-RIS case.
- **Zone treatment:** a zone is a 72-degree sector. Elevation is a label only.
- **Citations:** Eq. (2) is the large-array result in report reference [7]. Eqs. (1) and (3) are standard array theory. **VERIFY BEFORE CITING** with a textbook edition and page.

## Integration

```python
from common.codebook import DEFAULT as CB, CodebookError
from common import ids

# Sending side: ints inside, labels on the wire
msg["codebook"] = CB.index_to_label(index)          # "CB_3"
msg["zone"] = ids.zone_to_label(zone)               # "Z2"
msg["codebook_version"] = CB.version                # e.g. "cb1-5ccd2c97"

# Receiving side: validate everything at the edge
CB.check_version(msg["codebook_version"])           # raises CodebookMismatch
index = CB.coerce_index(msg["codebook"])            # int or "CB_n", anything else raises CodebookError
zone = ids.coerce_zone(msg["zone"])

# Laptop A channel model
gain_db = CB.zone_gain_db(panel_config, zone)       # panel_config = {panel_int: codebook_int}

# Laptop B controller
ranked = CB.rank_for_zone(zone)                     # [(index, gain_db), ...] best first
changes = CB.count_changes(old_config, new_config)  # "codebook changes" metric
```

Steps:

1. Copy `common/` and `tests/` into your project. Merge `ids.py` with yours if one exists.
2. Replace every int `phase` and `"CB_x"` string at A, B and C with the calls above. Search for `phase` and `CB_` to find them.
3. Give your real panel-to-zone table to `PanelLayout.from_mapping({1: 3, 2: 3, ...})` and your real parameters to `CodebookParams`, or put them in a YAML file and call `load_codebook("codebook_config.yaml")`.
4. Use the same config file on all three laptops. `check_version()` stops a run if they differ.
5. Add `CB.version` and `CB.fingerprint` to the run summary.
6. Run the tests, then regenerate the exports.

## Commands (PowerShell)

```powershell
pip install pytest pyyaml
python -m pytest -v tests
python -m common.codebook                       # print the table, version and fingerprint
python -m common.codebook --export results\codebook
python -m common.codebook --config codebook_config.yaml --export results\codebook
```

## Customising

```python
from common.codebook import Codebook, CodebookParams, EntrySpec, PanelLayout

params = CodebookParams(bits=3, n_az=8, n_el=8, g_max_db=12.0)
specs = [EntrySpec("focus Z1", (1,)),
         EntrySpec("wide Z1+Z5", (1, 5), aperture=0.5),
         EntrySpec("1-bit low power Z2", (2,), bits=1)]
cb = Codebook(params, specs, PanelLayout.from_mapping(my_panel_to_zone))
```

Whenever parameters, entries or the panel map change, `version` and `fingerprint` change too.

## Errors

All invalid input raises `CodebookError` (or `IdError` in `ids.py`). A codebook mismatch between laptops raises `CodebookMismatch`. Rejected inputs include out-of-range or non-int indices, booleans, labels such as `CB_01` or `cb_1`, bad zone or panel numbers, bad bit counts, panel maps that leave a zone unserved, and unknown config keys.

## Tests

| Area | Checks |
|---|---|
| IDs | Index to label and label to index round trips; out-of-range, wrong-type and malformed values rejected |
| Neutral | CB_0 gives 0 dB for every zone, even for very large arrays |
| Cap and floor | No gain above the cap, the cap actually binds when it should, no negative gains |
| Alignment | Each focus entry is best for its own zone; wide entries cover two zones with lower peak |
| Quantisation | Loss falls as bits rise, known values match, gain does not fall with more bits |
| Panels | Layout covers all 32 panels and 5 zones; custom maps accepted or rejected; zone gain grows with focused panels |
| Identity | Version and fingerprint are stable and change when anything changes; config round trip; mismatch detected |
| Export | CSV, JSON, markdown, panel map and command line |

## Before you freeze

- Record `CB.version` and `CB.fingerprint` in every run summary.
- Do not report any gain as measured or as an RF result.
- Mark Eqs. (1) and (3) as **VERIFY BEFORE CITING** until you have the textbook page.
- Keep the 100-test pass log in your evidence folder for Table 4.2.

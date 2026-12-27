"""Shared RIS codebook - single source of truth for Laptops A, B and C.

ALL SIMULATED.  No RIS hardware, RF measurement or Sub-GHz radio is involved.  Every gain
here is an output of a simplified model, never a measurement.  Do not describe it otherwise.

ID convention
-------------
* Codebook index: int internally, "CB_<n>" (no leading zeros) at message boundaries.
  CB_0 is the neutral / OFF entry and always gives exactly 0 dB.
* Zones 1..5 and panels 1..32 are ints internally ("Z1", "P1" at the edge, see common/ids.py).

Model (every number is a configurable ASSUMPTION - see CodebookParams / EntrySpec)
-----------------------------------------------------------------------------------
For entry c with b phase bits, n active azimuth elements and n_el elements per column:

    G_peak  = 10 log10(n * n_el)                        coherent array gain          (1)
    eta(b)  = [sin(pi/2^b) / (pi/2^b)]^2                b-bit phase loss, report [7] (2)
    AF(d)   = [sin(n psi) / (n sin psi)]^2,  psi = pi (dl) sin(d),  0 if |d| > 90    (3)
              d = azimuth offset to the steering direction, dl = spacing / wavelength
    AFbar_z = mean of AF over the angular sector of zone z                           (4)
    Gunc    = G_peak + 10 log10(eta) + 10 log10(AFbar_z)                             (5)
    G(c,z)  = 0                          for c = 0 (enforced, never computed)
              min(Gmax, max(0, Gunc))    otherwise                                   (6)

Zone-level gain with several panels (zone_gain_db): the panels that serve zone z share it,
so   G_z = min(Gmax, 10 log10( mean_p 10^(G(c_p, z)/10) )).                           (7)
This is an assumption (power sharing, no coherent addition between panels).

(2) is the large-surface result for discrete phase shifts (Wu & Zhang, IEEE Trans. Commun.,
2020 = report ref. [7]).  (1) and (3) are standard uniform-linear-array results (e.g. in an
antenna-theory textbook) - VERIFY BEFORE CITING, with edition and page.  The max(0, .) in (6)
is a modelling convention: a mis-steered entry never lowers a link below the no-RIS case.

Integration summary
-------------------
    from common.codebook import DEFAULT as CB, CodebookError
    label = CB.index_to_label(3)                 # at the sending edge   -> "CB_3"
    idx   = CB.coerce_index(msg["codebook"])     # at the receiving edge -> 3 (rejects junk)
    g     = CB.zone_gain_db(panel_config, zone)  # in A's channel model
    msg["codebook_version"] = CB.version         # peers compare with CB.check_version(...)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

NUM_ZONES = 5
NUM_PANELS = 32
SCHEMA_VERSION = 1
LABEL_PATTERN = r"^CB_(0|[1-9][0-9]*)$"          # for JSON schemas
_LABEL_RE = re.compile(r"CB_(0|[1-9][0-9]*)")

# Zone centre azimuths (deg, clockwise from the top of Fig 1.1) - read from the figure, an assumption.
DEFAULT_ZONE_CENTRES = {1: 0.0, 5: 72.0, 4: 144.0, 3: 216.0, 2: 288.0}


class CodebookError(ValueError):
    """Any invalid index, label, zone, panel, parameter or configuration."""


class CodebookMismatch(CodebookError):
    """Two nodes are running different codebooks."""


# ----------------------------------------------------------------- small helpers
def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _check_zone(z) -> int:
    if not _is_int(z) or not 1 <= z <= NUM_ZONES:
        raise CodebookError(f"zone must be an int in 1..{NUM_ZONES}, got {z!r}")
    return z


def _check_panel(p) -> int:
    if not _is_int(p) or not 1 <= p <= NUM_PANELS:
        raise CodebookError(f"panel must be an int in 1..{NUM_PANELS}, got {p!r}")
    return p


def _check_bits(b) -> int:
    if not _is_int(b) or not 1 <= b <= 6:
        raise CodebookError(f"phase bits must be an int in 1..6, got {b!r}")
    return b


def _num(v, what, lo=None, hi=None) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise CodebookError(f"{what} must be a finite number, got {v!r}")
    if lo is not None and v < lo or hi is not None and v > hi:
        raise CodebookError(f"{what} {v} out of range [{lo}, {hi}]")
    return float(v)


def _wrap(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def _circular_mean(angles: Sequence[float]) -> float:
    x = sum(math.cos(math.radians(a)) for a in angles)
    y = sum(math.sin(math.radians(a)) for a in angles)
    if math.hypot(x, y) < 1e-9:
        raise CodebookError("cannot steer at opposite zones: targets cancel out")
    return math.degrees(math.atan2(y, x)) % 360.0


# ----------------------------------------------------------------- phase quantisation
def phase_states(bits: int) -> int:
    """N_q = 2^b (report Eq. 11)."""
    return 2 ** _check_bits(bits)


def phase_step_deg(bits: int) -> float:
    """delta_phi = 360 / 2^b (report Eq. 12)."""
    return 360.0 / phase_states(bits)


def quantisation_efficiency(bits: int) -> float:
    """eta(b) = [sin(pi/2^b)/(pi/2^b)]^2 (report Eq. 13, ref [7])."""
    x = math.pi / phase_states(bits)
    return (math.sin(x) / x) ** 2


def quantisation_loss_db(bits: int) -> float:
    return -10.0 * math.log10(quantisation_efficiency(bits))


def array_factor_power(n_active: int, offset_deg: float, d_over_lambda: float = 0.5) -> float:
    """Normalised ULA power pattern: 1.0 on the steering direction, 0 beyond 90 degrees."""
    if abs(offset_deg) > 90.0:
        return 0.0
    psi = math.pi * d_over_lambda * math.sin(math.radians(offset_deg))
    s = math.sin(psi)
    if abs(s) < 1e-12:
        return 1.0
    return (math.sin(n_active * psi) / (n_active * s)) ** 2


# ----------------------------------------------------------------- configuration objects
@dataclass(frozen=True)
class CodebookParams:
    bits: int = 2                      # default phase resolution (1..6)
    n_az: int = 4                      # elements across azimuth per panel
    n_el: int = 4                      # elements across elevation per panel
    g_max_db: float = 15.0             # ris_max_gain_db: cap on any applied gain
    d_over_lambda: float = 0.5         # element spacing / wavelength, (0, 0.5]
    zone_half_width_deg: float = 36.0  # half of a zone's angular extent (72 deg zones)
    sector_samples: int = 73           # points used to average the pattern over a zone
    steer_el_deg: float = -10.0        # elevation label only; not used in the gain model
    zone_centres: Tuple[Tuple[int, float], ...] = tuple(sorted(DEFAULT_ZONE_CENTRES.items()))

    def __post_init__(self):
        _check_bits(self.bits)
        for n, v in (("n_az", self.n_az), ("n_el", self.n_el)):
            if not _is_int(v) or v < 1:
                raise CodebookError(f"{n} must be a positive int, got {v!r}")
        _num(self.g_max_db, "g_max_db", 0.0, 60.0)
        _num(self.d_over_lambda, "d_over_lambda", 1e-3, 0.5)
        _num(self.zone_half_width_deg, "zone_half_width_deg", 1.0, 90.0)
        _num(self.steer_el_deg, "steer_el_deg", -90.0, 90.0)
        if not _is_int(self.sector_samples) or self.sector_samples < 3 or self.sector_samples % 2 == 0:
            raise CodebookError("sector_samples must be an odd int >= 3")
        zc = dict(self.zone_centres)
        if sorted(zc) != list(range(1, NUM_ZONES + 1)):
            raise CodebookError(f"zone_centres must define zones 1..{NUM_ZONES}")
        for z, a in zc.items():
            _num(a, f"zone {z} centre azimuth", 0.0, 360.0)

    @property
    def centres(self) -> Dict[int, float]:
        return dict(self.zone_centres)


@dataclass(frozen=True)
class EntrySpec:
    """Request for one active codebook entry (index is its position + 1)."""
    name: str
    targets: Tuple[int, ...]            # zone(s) the beam is aimed at
    aperture: float = 1.0               # fraction of azimuth elements used (<1 = wider, weaker beam)
    bits: Optional[int] = None          # per-entry phase bits; None = params.bits
    steer_az_deg: Optional[float] = None  # None = circular mean of the target zone centres

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise CodebookError("entry name must be a non-empty string")
        if not self.targets:
            raise CodebookError(f"entry {self.name!r} needs at least one target zone")
        for z in self.targets:
            _check_zone(z)
        _num(self.aperture, "aperture", 0.05, 1.0)
        if self.bits is not None:
            _check_bits(self.bits)
        if self.steer_az_deg is not None:
            _num(self.steer_az_deg, "steer_az_deg", 0.0, 360.0)


def default_specs(wide: bool = True) -> Tuple[EntrySpec, ...]:
    """Return all focus entries and, optionally, all adjacent-zone wide entries."""
    specs = [EntrySpec(f"focus Z{z}", (z,)) for z in range(1, NUM_ZONES + 1)]
    if wide:
        ring = [1, 5, 4, 3, 2]                       # zone order around the ring in Fig 1.1
        for a, b in zip(ring, ring[1:] + ring[:1]):
            specs.append(EntrySpec(f"wide Z{a}+Z{b}", (a, b), aperture=0.5))
    return tuple(specs)


@dataclass(frozen=True)
class PanelLayout:
    """Azimuth and serving zone of each panel (index 0 = P1)."""
    azimuths_deg: Tuple[float, ...]
    zones: Tuple[int, ...]

    def __post_init__(self):
        if len(self.azimuths_deg) != NUM_PANELS or len(self.zones) != NUM_PANELS:
            raise CodebookError(f"layout needs exactly {NUM_PANELS} panels")
        for z in self.zones:
            _check_zone(z)
        missing = set(range(1, NUM_ZONES + 1)) - set(self.zones)
        if missing:
            raise CodebookError(f"no panel serves zone(s) {sorted(missing)}")

    @classmethod
    def geometric(cls, zone_centres: Mapping[int, float] = DEFAULT_ZONE_CENTRES) -> "PanelLayout":
        """Panels evenly spaced from the top (P1 at 0 deg); each serves the nearest zone centre
        (ties go to the lower zone number)."""
        az = tuple(i * 360.0 / NUM_PANELS for i in range(NUM_PANELS))
        zs = tuple(min(sorted(zone_centres), key=lambda z: (abs(_wrap(a - zone_centres[z])), z)) for a in az)
        return cls(az, zs)

    @classmethod
    def from_mapping(cls, panel_to_zone: Mapping[int, int],
                     azimuths_deg: Optional[Mapping[int, float]] = None) -> "PanelLayout":
        """Use YOUR project's real panel-to-zone table.  Keys 1..32, values 1..5."""
        if sorted(panel_to_zone) != list(range(1, NUM_PANELS + 1)):
            raise CodebookError(f"mapping must cover panels 1..{NUM_PANELS} exactly")
        az = azimuths_deg or {p: (p - 1) * 360.0 / NUM_PANELS for p in range(1, NUM_PANELS + 1)}
        return cls(tuple(float(az[p]) for p in range(1, NUM_PANELS + 1)),
                   tuple(panel_to_zone[p] for p in range(1, NUM_PANELS + 1)))

    def zone_of(self, panel: int) -> int:
        return self.zones[_check_panel(panel) - 1]

    def azimuth_of(self, panel: int) -> float:
        return self.azimuths_deg[_check_panel(panel) - 1]

    def panels_of(self, zone: int) -> List[int]:
        _check_zone(zone)
        return [p for p in range(1, NUM_PANELS + 1) if self.zones[p - 1] == zone]


def _default_panel_layout() -> PanelLayout:
    zone_panel_counts = (7, 7, 6, 6, 6)
    panel_zones = {}
    panel = 1
    for zone, count in enumerate(zone_panel_counts, start=1):
        for _ in range(count):
            panel_zones[panel] = zone
            panel += 1
    return PanelLayout.from_mapping(panel_zones)


# ----------------------------------------------------------------- entries
@dataclass(frozen=True)
class CodebookEntry:
    index: int
    label: str
    name: str
    kind: str                        # "neutral" | "focus" | "wide"
    bits: int
    n_az_active: int
    n_el: int
    targets: Tuple[int, ...]
    steer_az_deg: Optional[float]
    steer_el_deg: Optional[float]
    peak_gain_db: float              # on-axis, after quantisation loss, before cap
    quant_loss_db: float
    gains_db: Tuple[float, ...]      # applied gain per zone 1..5 (floored at 0, capped)
    gains_uncapped_db: Tuple[float, ...]   # Eq. (5); -inf where the pattern is zero

    @property
    def elements(self) -> int:
        return self.n_az_active * self.n_el

    @property
    def target_label(self) -> str:
        return "+".join(f"Z{z}" for z in self.targets)


def _build_entries(p: CodebookParams, specs: Sequence[EntrySpec]) -> Tuple[CodebookEntry, ...]:
    centres = p.centres
    out = [CodebookEntry(0, "CB_0", "neutral (OFF)", "neutral", p.bits, 0, p.n_el, (), None, None,
                         0.0, 0.0, (0.0,) * NUM_ZONES, (0.0,) * NUM_ZONES)]
    half, S = p.zone_half_width_deg, p.sector_samples
    for i, s in enumerate(specs, start=1):
        bits = p.bits if s.bits is None else s.bits
        n_act = max(1, round(p.n_az * s.aperture))
        steer = s.steer_az_deg if s.steer_az_deg is not None else _circular_mean([centres[z] for z in s.targets])
        peak_lin = n_act * p.n_el
        loss = quantisation_loss_db(bits)
        base = 10 * math.log10(peak_lin) - loss
        unc, app = [], []
        for z in range(1, NUM_ZONES + 1):
            offs = [_wrap(centres[z] + (-half + 2 * half * k / (S - 1)) - steer) for k in range(S)]
            afbar = sum(array_factor_power(n_act, o, p.d_over_lambda) for o in offs) / S
            g = base + 10 * math.log10(afbar) if afbar > 0 else float("-inf")
            unc.append(g)
            app.append(min(p.g_max_db, max(0.0, g)))
        out.append(CodebookEntry(i, f"CB_{i}", s.name, "focus" if len(s.targets) == 1 else "wide", bits,
                                 n_act, p.n_el, tuple(s.targets), round(steer, 6), p.steer_el_deg,
                                 base, loss, tuple(app), tuple(unc)))
    return tuple(out)


# ----------------------------------------------------------------- the codebook
class Codebook:
    def __init__(self, params: Optional[CodebookParams] = None, specs: Optional[Iterable[EntrySpec]] = None,
                 layout: Optional[PanelLayout] = None):
        self.params = params or CodebookParams()
        self.specs = tuple(specs) if specs is not None else default_specs()[:7]
        self.layout = layout or _default_panel_layout()
        if len({s.name for s in self.specs}) != len(self.specs):
            raise CodebookError("entry names must be unique")
        self._entries = _build_entries(self.params, self.specs)
        self.version = f"cb{SCHEMA_VERSION}-{self._digest()[:8]}"

    # ---- validation and lookups
    def __len__(self) -> int:
        return len(self._entries)

    @property
    def entries(self) -> Tuple[CodebookEntry, ...]:
        return self._entries

    @property
    def labels(self) -> List[str]:
        return [e.label for e in self._entries]

    def validate_index(self, index) -> int:
        if not _is_int(index):
            raise CodebookError(f"codebook index must be an int, got {index!r}")
        if not 0 <= index < len(self._entries):
            raise CodebookError(f"codebook index {index} out of range 0..{len(self._entries) - 1}")
        return index

    def entry(self, index: int) -> CodebookEntry:
        return self._entries[self.validate_index(index)]

    def index_to_label(self, index: int) -> str:
        return self.entry(index).label

    def label_to_index(self, label: str) -> int:
        m = _LABEL_RE.fullmatch(label) if isinstance(label, str) else None
        if not m:
            raise CodebookError(f"codebook label must look like CB_<n> (no leading zeros), got {label!r}")
        idx = int(m.group(1))
        if idx >= len(self._entries):
            raise CodebookError(f"codebook label {label} out of range CB_0..CB_{len(self._entries) - 1}")
        return idx

    def coerce_index(self, value) -> int:
        """Boundary helper: accept an int or a 'CB_<n>' label, reject everything else."""
        return self.label_to_index(value) if isinstance(value, str) else self.validate_index(value)

    def check_version(self, peer_version: str) -> None:
        if peer_version != self.version:
            raise CodebookMismatch(f"codebook version mismatch: local {self.version}, peer {peer_version!r}")

    # ---- gains
    def gain_db(self, index: int, zone: int) -> float:
        return self.entry(index).gains_db[_check_zone(zone) - 1]

    def gains_for_zone(self, zone: int) -> List[float]:
        _check_zone(zone)
        return [e.gains_db[zone - 1] for e in self._entries]

    def best_for_zone(self, zone: int) -> CodebookEntry:
        """Entry with the highest applied gain for the zone (lowest index on ties)."""
        g = self.gains_for_zone(zone)
        return self._entries[max(range(len(g)), key=lambda i: (g[i], -i))]

    def rank_for_zone(self, zone: int) -> List[Tuple[int, float]]:
        """[(index, gain_db)] best first - for the controller's 'rank candidates by gain' step."""
        g = self.gains_for_zone(zone)
        return sorted(enumerate(g), key=lambda t: (-t[1], t[0]))

    def _panel_config(self, config: Optional[Mapping[int, int]]) -> Dict[int, int]:
        cfg = {p: 0 for p in range(1, NUM_PANELS + 1)}
        for p, i in (config or {}).items():
            cfg[_check_panel(p)] = self.validate_index(i)
        return cfg

    def zone_gain_db(self, config: Optional[Mapping[int, int]], zone: int) -> float:
        """Eq. (7): power-average of the per-panel gains of the panels serving the zone."""
        cfg = self._panel_config(config)
        panels = self.layout.panels_of(_check_zone(zone))
        mean = sum(10 ** (self.gain_db(cfg[p], zone) / 10) for p in panels) / len(panels)
        return min(self.params.g_max_db, 10 * math.log10(mean))

    def zone_gains_db(self, config: Optional[Mapping[int, int]]) -> List[float]:
        return [self.zone_gain_db(config, z) for z in range(1, NUM_ZONES + 1)]

    def count_changes(self, old: Optional[Mapping[int, int]], new: Optional[Mapping[int, int]]) -> int:
        """Number of panels whose entry differs (the 'codebook changes' metric)."""
        a, b = self._panel_config(old), self._panel_config(new)
        return sum(1 for p in a if a[p] != b[p])

    # ---- identity, config, export
    def to_config(self) -> dict:
        d = asdict(self.params)
        d["zone_centres"] = {str(z): a for z, a in self.params.zone_centres}
        return {"schema_version": SCHEMA_VERSION, "params": d,
                "entries": [{"name": s.name, "targets": list(s.targets), "aperture": s.aperture,
                             "bits": s.bits, "steer_az_deg": s.steer_az_deg} for s in self.specs],
                "panel_zones": {str(p): self.layout.zones[p - 1] for p in range(1, NUM_PANELS + 1)},
                "panel_azimuths_deg": {str(p): self.layout.azimuths_deg[p - 1] for p in range(1, NUM_PANELS + 1)}}

    @classmethod
    def from_config(cls, cfg: Mapping) -> "Codebook":
        if not isinstance(cfg, Mapping):
            raise CodebookError("codebook config must be a mapping")
        if cfg.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
            raise CodebookError(f"unsupported codebook schema_version {cfg.get('schema_version')!r}")
        raw = dict(cfg.get("params", {}))
        allowed = set(CodebookParams.__dataclass_fields__)
        unknown = set(raw) - allowed
        if unknown:
            raise CodebookError(f"unknown codebook parameter(s): {sorted(unknown)}")
        if "zone_centres" in raw:
            raw["zone_centres"] = tuple(sorted((int(z), float(a)) for z, a in dict(raw["zone_centres"]).items()))
        params = CodebookParams(**raw)
        specs = None
        if "entries" in cfg:
            specs = [EntrySpec(e["name"], tuple(e["targets"]), e.get("aperture", 1.0), e.get("bits"), e.get("steer_az_deg"))
                     for e in cfg["entries"]]
        layout = None
        if "panel_zones" in cfg:
            pz = {int(k): int(v) for k, v in cfg["panel_zones"].items()}
            pa = {int(k): float(v) for k, v in cfg.get("panel_azimuths_deg", {}).items()} or None
            layout = PanelLayout.from_mapping(pz, pa)
        return cls(params, specs, layout)

    def _canonical(self) -> str:
        cfg = self.to_config()
        cfg["gains"] = [[round(g, 6) for g in e.gains_db] for e in self._entries]
        return json.dumps(cfg, sort_keys=True, separators=(",", ":"))

    def _digest(self) -> str:
        return hashlib.sha256(self._canonical().encode("utf-8")).hexdigest()

    @property
    def fingerprint(self) -> str:
        """Full SHA-256 of parameters, entries, panel map and gain table; store it in the run summary."""
        return self._digest()

    HEADER = ["index", "label", "name", "kind", "bits", "phase_states", "active_elements", "target_zones",
              "steer_az_deg", "steer_el_deg", "peak_gain_db", "quant_loss_db"] + \
             [f"gain_Z{z}_db" for z in range(1, NUM_ZONES + 1)] + ["gain_cap_db"]

    def rows(self) -> List[list]:
        out = []
        for e in self._entries:
            neutral = e.kind == "neutral"
            out.append([e.index, e.label, e.name, e.kind, e.bits, phase_states(e.bits), e.elements, e.target_label,
                        "" if neutral else f"{e.steer_az_deg:.1f}", "" if neutral else f"{e.steer_el_deg:.1f}",
                        "0.00" if neutral else f"{e.peak_gain_db:.2f}", "0.00" if neutral else f"{e.quant_loss_db:.2f}"]
                       + [f"{g:.2f}" for g in e.gains_db] + [f"{self.params.g_max_db:.2f}"])
        return out

    def export_csv(self, path) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n"); w.writerow(self.HEADER); w.writerows(self.rows())

    def export_panel_map_csv(self, path) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n"); w.writerow(["panel_id", "panel_label", "azimuth_deg", "zone", "zone_label"])
            for p in range(1, NUM_PANELS + 1):
                z = self.layout.zone_of(p)
                w.writerow([p, f"P{p}", f"{self.layout.azimuth_of(p):.2f}", z, f"Z{z}"])

    def export_json(self, path) -> None:
        doc = self.to_config()
        doc["version"], doc["fingerprint"] = self.version, self.fingerprint
        doc["table"] = [dict(zip(self.HEADER, r)) for r in self.rows()]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)

    def format_markdown(self) -> str:
        head = ["index", "label", "name", "bits", "elems", "target", "Z1", "Z2", "Z3", "Z4", "Z5"]
        lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
        for r in self.rows():
            lines.append("| " + " | ".join(str(x) for x in (r[:3] + [r[4], r[6], r[7]] + r[12:17])) + " |")
        return "\n".join(lines)

    def export_all(self, directory) -> List[Path]:
        d = Path(directory); d.mkdir(parents=True, exist_ok=True)
        files = [d / "codebook.csv", d / "panel_zone_map.csv", d / "codebook.json", d / "codebook_table.md"]
        self.export_csv(files[0]); self.export_panel_map_csv(files[1]); self.export_json(files[2])
        files[3].write_text(self.format_markdown() + f"\n\nVersion: {self.version}\n\n"
                            "All values are simulated model outputs. No physical RIS hardware or RF measurement is involved.\n",
                            encoding="utf-8")
        return files


def load_codebook(path=None) -> Codebook:
    """Load from a .json or .yaml/.yml file produced by to_config(); None gives the defaults."""
    if path is None:
        return Codebook()
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() in (".yaml", ".yml"):
        import yaml  # already a project dependency (YAML configuration)
        cfg = yaml.safe_load(text)
    else:
        cfg = json.loads(text)
    return Codebook.from_config(cfg.get("codebook", cfg) if isinstance(cfg, Mapping) else cfg)


# Module-level default instance and shortcuts shared by laptops A, B and C
DEFAULT = Codebook()
index_to_label, label_to_index, coerce_index = DEFAULT.index_to_label, DEFAULT.label_to_index, DEFAULT.coerce_index
gain_db, zone_gain_db, validate_index = DEFAULT.gain_db, DEFAULT.zone_gain_db, DEFAULT.validate_index


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Print or export the simulated RIS codebook")
    ap.add_argument("--config", help="optional .json/.yaml codebook configuration")
    ap.add_argument("--export", metavar="DIR", help="write codebook.csv, panel_zone_map.csv, codebook.json, codebook_table.md")
    a = ap.parse_args(argv)
    cb = load_codebook(a.config)
    print(cb.format_markdown()); print(f"\nversion {cb.version}\nfingerprint {cb.fingerprint}")
    if a.export:
        for f in cb.export_all(a.export): print("wrote", f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

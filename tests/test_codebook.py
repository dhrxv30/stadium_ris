import copy
import csv
import json
import math

import pytest

from common import codebook as cbm
from common.codebook import (Codebook, CodebookError, CodebookMismatch, CodebookParams, EntrySpec, PanelLayout)

CB = cbm.DEFAULT
BIG = dict(n_az=16, n_el=16, g_max_db=60.0)          # large array, cap out of the way


def make(**kw):
    return Codebook(CodebookParams(**kw))


# ------------------------------------------------------------- index / label
def test_index_label_round_trip():
    for i in range(len(CB)):
        assert CB.label_to_index(CB.index_to_label(i)) == i


def test_label_index_round_trip():
    for lab in CB.labels:
        assert CB.index_to_label(CB.label_to_index(lab)) == lab


def test_labels_are_cb0_to_cbN_in_order():
    assert CB.labels == [f"CB_{i}" for i in range(len(CB))]
    assert len(CB) == 8
    assert CB.entry(0).kind == "neutral"


@pytest.mark.parametrize("bad", [-1, 11, 99, "1", 1.0, None, True, False, [1]])
def test_out_of_range_or_wrong_type_index_rejected(bad):
    with pytest.raises(CodebookError):
        CB.index_to_label(bad)
    with pytest.raises(CodebookError):
        CB.validate_index(bad)


@pytest.mark.parametrize("bad", ["CB_11", "cb_1", "CB_", "CB_-1", "CB_01", "CB_1 ", " CB_1", "1", "", None, 3, "CB_1.0"])
def test_bad_label_rejected(bad):
    with pytest.raises(CodebookError):
        CB.label_to_index(bad)


def test_coerce_index_accepts_int_and_label_only():
    assert CB.coerce_index(4) == 4 and CB.coerce_index("CB_4") == 4
    for bad in (None, 4.0, "4", True, "CB_99", -3):
        with pytest.raises(CodebookError):
            CB.coerce_index(bad)


def test_label_regex_constant_matches_implementation():
    import re
    for good in CB.labels:
        assert re.fullmatch(cbm.LABEL_PATTERN[1:-1], good)
    assert not re.fullmatch(cbm.LABEL_PATTERN[1:-1], "CB_01")


# ------------------------------------------------------------- neutral
def test_neutral_zero_gain_everywhere_even_for_huge_arrays():
    for cb in (CB, make(bits=3, **BIG)):
        assert cb.entry(0).gains_db == (0.0,) * 5
        assert all(cb.gain_db(0, z) == 0.0 for z in range(1, 6))
        assert cb.zone_gain_db({p: 0 for p in range(1, 33)}, 1) == 0.0
        assert cb.zone_gain_db(None, 3) == 0.0


# ------------------------------------------------------------- cap and floor
def test_cap_never_exceeded_and_binds_when_needed():
    cb = make(bits=3, n_az=16, n_el=16, g_max_db=5.0)
    for e in cb.entries:
        assert max(e.gains_db) <= 5.0 + 1e-12
    assert cb.gain_db(1, 1) == pytest.approx(5.0)
    assert cb.entry(1).gains_uncapped_db[0] > 5.0
    cfg = {p: 1 for p in cb.layout.panels_of(1)}
    assert cb.zone_gain_db(cfg, 1) <= 5.0 + 1e-12


def test_applied_gains_never_negative_and_finite():
    for e in CB.entries:
        assert all(g >= 0.0 and math.isfinite(g) for g in e.gains_db)


# ------------------------------------------------------------- alignment
def test_focus_entry_is_best_for_its_own_target_zone():
    for z in range(1, 6):
        e = CB.entry(z)
        assert e.kind == "focus" and e.targets == (z,)
        assert e.gains_db[z - 1] == max(e.gains_db)
        assert CB.best_for_zone(z).index == z
        assert CB.rank_for_zone(z)[0] == (z, e.gains_db[z - 1])


def test_wide_entries_cover_two_zones_with_lower_peak():
    for e in CB.entries:
        if e.kind != "wide":
            continue
        a, b = e.targets
        assert e.gains_db[a - 1] > 0 and e.gains_db[b - 1] > 0
        assert e.gains_db[a - 1] == pytest.approx(e.gains_db[b - 1])
        assert e.peak_gain_db < CB.entry(a).peak_gain_db
        assert sum(g > 0 for g in e.gains_db) == 2


def test_zone_symmetry_of_focus_gains():
    g = [CB.entry(z).gains_db[z - 1] for z in range(1, 6)]
    assert max(g) - min(g) < 1e-6


def test_better_aligned_never_loses_to_misaligned():
    for z in range(1, 6):
        for other in CB.entries:
            assert CB.entry(z).gains_db[z - 1] >= other.gains_db[z - 1] - 1e-12


def test_array_factor_properties():
    assert cbm.array_factor_power(4, 0.0) == 1.0
    assert cbm.array_factor_power(4, 91.0) == 0.0
    assert cbm.array_factor_power(1, 45.0) == pytest.approx(1.0)
    assert cbm.array_factor_power(4, 10.0) == pytest.approx(cbm.array_factor_power(4, -10.0))
    assert cbm.array_factor_power(8, 20.0) < cbm.array_factor_power(2, 20.0)   # more elements, narrower


# ------------------------------------------------------------- quantisation
def test_quantisation_formulas_and_known_values():
    assert [cbm.phase_states(b) for b in range(1, 7)] == [2, 4, 8, 16, 32, 64]
    assert cbm.phase_step_deg(2) == pytest.approx(90.0)
    assert cbm.quantisation_efficiency(1) == pytest.approx(0.4053, abs=1e-4)
    assert cbm.quantisation_efficiency(2) == pytest.approx(0.8106, abs=1e-4)
    assert cbm.quantisation_efficiency(3) == pytest.approx(0.9496, abs=1e-4)
    assert [round(cbm.quantisation_loss_db(b), 2) for b in (1, 2, 3)] == [3.92, 0.91, 0.22]


def test_quantisation_loss_monotonic_decreasing_in_bits():
    loss = [cbm.quantisation_loss_db(b) for b in range(1, 7)]
    assert all(a > b for a, b in zip(loss, loss[1:]))
    assert all(0 < cbm.quantisation_efficiency(b) < 1 for b in range(1, 7))


def test_entry_gain_non_decreasing_with_bits():
    for z in (1, 2):
        prev = -1.0
        for b in range(1, 7):
            g = make(bits=b, **BIG).gain_db(z, z)
            assert g >= prev
            prev = g
    assert make(bits=1, **BIG).gain_db(1, 1) < make(bits=3, **BIG).gain_db(1, 1)


@pytest.mark.parametrize("bad", [0, 7, -1, 2.5, None, True, "2"])
def test_bad_bits_rejected(bad):
    with pytest.raises(CodebookError):
        make(bits=bad)


# ------------------------------------------------------------- parameter validation
@pytest.mark.parametrize("kw", [dict(n_az=0), dict(n_el=-1), dict(g_max_db=-1), dict(g_max_db=float("nan")),
                                dict(d_over_lambda=0.9), dict(sector_samples=4), dict(zone_half_width_deg=0),
                                dict(zone_centres=((1, 0.0),))])
def test_bad_parameters_rejected(kw):
    with pytest.raises(CodebookError):
        CodebookParams(**kw)


def test_bad_specs_rejected():
    with pytest.raises(CodebookError):
        EntrySpec("x", ())
    with pytest.raises(CodebookError):
        EntrySpec("x", (6,))
    with pytest.raises(CodebookError):
        EntrySpec("x", (1,), aperture=0.0)
    with pytest.raises(CodebookError):
        Codebook(specs=[EntrySpec("a", (1,)), EntrySpec("a", (2,))])
    with pytest.raises(CodebookError):
        EntrySpec("o", (1,), steer_az_deg=400)


def test_custom_specs_and_per_entry_bits():
    cb = Codebook(specs=[EntrySpec("a", (1,), bits=1), EntrySpec("b", (1,), bits=3)])
    assert len(cb) == 3
    assert cb.entry(1).bits == 1 and cb.entry(2).bits == 3
    assert cb.gain_db(2, 1) > cb.gain_db(1, 1)


def test_nine_entry_variant_matches_old_cb0_to_cb8():
    cb = Codebook(specs=cbm.default_specs()[:8])
    assert cb.labels[-1] == "CB_8" and len(cb) == 9


# ------------------------------------------------------------- panels and zone gain
def test_default_layout_covers_all_panels_and_zones():
    lay = CB.layout
    assert len(lay.zones) == 32
    assert sum(len(lay.panels_of(z)) for z in range(1, 6)) == 32
    assert all(len(lay.panels_of(z)) >= 6 for z in range(1, 6))


@pytest.mark.parametrize("bad", [0, 33, True, "P1", None, 1.5])
def test_bad_panel_rejected(bad):
    with pytest.raises(CodebookError):
        CB.layout.zone_of(bad)
    with pytest.raises(CodebookError):
        CB.zone_gain_db({bad: 1}, 1)


def test_bad_zone_rejected():
    for bad in (0, 6, True, "Z1", None):
        with pytest.raises(CodebookError):
            CB.zone_gain_db({}, bad)
        with pytest.raises(CodebookError):
            CB.gain_db(1, bad)


def test_zone_gain_grows_with_number_of_focused_panels_and_is_bounded():
    panels = CB.layout.panels_of(2)
    prev = 0.0
    for k in range(1, len(panels) + 1):
        g = CB.zone_gain_db({p: 2 for p in panels[:k]}, 2)
        assert g >= prev - 1e-12
        prev = g
    assert prev == pytest.approx(CB.gain_db(2, 2))           # all panels focused = per-panel gain
    assert prev <= CB.params.g_max_db


def test_zone_gain_ignores_panels_of_other_zones_and_rejects_bad_index():
    other = {p: 1 for p in CB.layout.panels_of(3)}
    assert CB.zone_gain_db(other, 1) == 0.0
    with pytest.raises(CodebookError):
        CB.zone_gain_db({1: 99}, 1)


def test_count_changes():
    a, b = {1: 1, 2: 2}, {1: 1, 2: 3, 3: 4}
    assert CB.count_changes(a, b) == 2 and CB.count_changes(a, a) == 0 and CB.count_changes(None, None) == 0


def test_custom_layout_from_mapping():
    mapping = {p: (p - 1) % 5 + 1 for p in range(1, 33)}
    cb = Codebook(layout=PanelLayout.from_mapping(mapping))
    assert cb.layout.zone_of(6) == 1 and cb.layout.zone_of(5) == 5
    with pytest.raises(CodebookError):
        PanelLayout.from_mapping({p: 1 for p in range(1, 33)})        # zones 2..5 unserved
    with pytest.raises(CodebookError):
        PanelLayout.from_mapping({p: 1 for p in range(1, 32)})        # 31 panels


# ------------------------------------------------------------- identity / config / export
def test_deterministic_and_fingerprint_sensitive_to_changes():
    assert Codebook().fingerprint == Codebook().fingerprint
    assert Codebook().version == CB.version and CB.version.startswith("cb1-")
    assert make(bits=3).fingerprint != CB.fingerprint
    assert make(g_max_db=10.0).fingerprint != CB.fingerprint
    assert Codebook(layout=PanelLayout.from_mapping({p: (p - 1) % 5 + 1 for p in range(1, 33)})).fingerprint != CB.fingerprint


def test_check_version():
    CB.check_version(CB.version)
    with pytest.raises(CodebookMismatch):
        CB.check_version("cb1-deadbeef")


def test_config_round_trip_preserves_everything():
    for cb in (CB, make(bits=3, n_az=8, g_max_db=12.0), Codebook(specs=cbm.default_specs()[:8])):
        again = Codebook.from_config(json.loads(json.dumps(cb.to_config())))
        assert again.fingerprint == cb.fingerprint and again.labels == cb.labels


def test_from_config_rejects_unknown_or_bad_input():
    cfg = copy.deepcopy(CB.to_config())
    cfg["params"]["bogus"] = 1
    with pytest.raises(CodebookError):
        Codebook.from_config(cfg)
    cfg2 = copy.deepcopy(CB.to_config()); cfg2["schema_version"] = 99
    with pytest.raises(CodebookError):
        Codebook.from_config(cfg2)
    with pytest.raises(CodebookError):
        Codebook.from_config([1, 2])


def test_load_codebook_json_and_yaml(tmp_path):
    p = tmp_path / "cb.json"
    p.write_text(json.dumps({"codebook": make(bits=3).to_config()}), encoding="utf-8")
    assert cbm.load_codebook(p).fingerprint == make(bits=3).fingerprint
    yaml = pytest.importorskip("yaml")
    q = tmp_path / "cb.yaml"
    q.write_text(yaml.safe_dump(make(bits=1).to_config()), encoding="utf-8")
    assert cbm.load_codebook(q).fingerprint == make(bits=1).fingerprint
    assert cbm.load_codebook(None).fingerprint == CB.fingerprint


def test_exports(tmp_path):
    files = CB.export_all(tmp_path)
    assert [f.name for f in files] == ["codebook.csv", "panel_zone_map.csv", "codebook.json", "codebook_table.md"]
    rows = list(csv.DictReader(open(tmp_path / "codebook.csv", encoding="utf-8")))
    assert len(rows) == len(CB) and set(rows[0]) == set(Codebook.HEADER)
    assert rows[0]["label"] == "CB_0" and all(float(rows[0][f"gain_Z{z}_db"]) == 0 for z in range(1, 6))
    assert len(list(csv.DictReader(open(tmp_path / "panel_zone_map.csv", encoding="utf-8")))) == 32
    doc = json.load(open(tmp_path / "codebook.json", encoding="utf-8"))
    assert doc["fingerprint"] == CB.fingerprint and len(doc["table"]) == len(CB)
    assert "simulated" in (tmp_path / "codebook_table.md").read_text(encoding="utf-8")


def test_cli_runs_and_exports(tmp_path, capsys):
    assert cbm.main(["--export", str(tmp_path)]) == 0
    assert "CB_7" in capsys.readouterr().out and (tmp_path / "codebook.csv").exists()

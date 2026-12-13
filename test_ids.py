import pytest
from common import ids


def test_zone_and_panel_round_trips():
    for z in ids.all_zones():
        assert ids.label_to_zone(ids.zone_to_label(z)) == z
    for p in ids.all_panels():
        assert ids.label_to_panel(ids.panel_to_label(p)) == p


@pytest.mark.parametrize("bad", [0, 6, -1, True, 1.0, None, "Z1"])
def test_bad_zone_ints(bad):
    with pytest.raises(ids.IdError):
        ids.zone_to_label(bad)


@pytest.mark.parametrize("bad", ["Z0", "Z6", "z1", "Z01", "Z", "P1", "", None, 3])
def test_bad_zone_labels(bad):
    with pytest.raises(ids.IdError):
        ids.label_to_zone(bad)


@pytest.mark.parametrize("bad", ["P0", "P33", "p1", "P01", "Z1", "", None, 3])
def test_bad_panel_labels(bad):
    with pytest.raises(ids.IdError):
        ids.label_to_panel(bad)


def test_coerce_accepts_int_or_label():
    assert ids.coerce_zone("Z3") == 3 and ids.coerce_zone(3) == 3
    assert ids.coerce_panel("P32") == 32 and ids.coerce_panel(32) == 32

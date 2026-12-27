import pytest

from laptop_c.main import parse_args


def test_zero_duration_runs_until_interrupted():
    assert parse_args(["--duration", "0"]).duration is None


def test_negative_duration_is_rejected():
    with pytest.raises(SystemExit):
        parse_args(["--duration", "-1"])

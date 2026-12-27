"""Independent formulas used to check the shared RIS codebook outputs."""

import math
from typing import Mapping

from common.codebook import Codebook


def _wrap_degrees(angle: float) -> float:
    return (angle + 180.0) % 360.0 - 180.0


def _steering_angle(codebook: Codebook, targets) -> float:
    centres = codebook.params.centres
    x = sum(math.cos(math.radians(centres[zone])) for zone in targets)
    y = sum(math.sin(math.radians(centres[zone])) for zone in targets)
    return math.degrees(math.atan2(y, x)) % 360.0


def expected_quantisation_loss_db(bits: int) -> float:
    states = 2 ** bits
    phase_error = math.pi / states
    efficiency = (math.sin(phase_error) / phase_error) ** 2
    return -10.0 * math.log10(efficiency)


def expected_entry_gain_db(codebook: Codebook, index: int, zone: int) -> float:
    """Recompute one entry/zone gain without using the codebook gain helpers."""
    codebook.validate_index(index)
    codebook.layout.panels_of(zone)
    if index == 0:
        return 0.0

    spec = codebook.specs[index - 1]
    params = codebook.params
    bits = params.bits if spec.bits is None else spec.bits
    active_azimuth_elements = max(1, round(params.n_az * spec.aperture))
    steering = (
        _steering_angle(codebook, spec.targets)
        if spec.steer_az_deg is None
        else spec.steer_az_deg
    )
    peak_db = (
        10.0 * math.log10(active_azimuth_elements * params.n_el)
        - expected_quantisation_loss_db(bits)
    )

    centre = params.centres[zone]
    offsets = []
    for sample in range(params.sector_samples):
        sector_offset = (
            -params.zone_half_width_deg
            + 2.0 * params.zone_half_width_deg * sample
            / (params.sector_samples - 1)
        )
        offsets.append(_wrap_degrees(centre + sector_offset - steering))

    array_powers = []
    for offset in offsets:
        if abs(offset) > 90.0:
            array_powers.append(0.0)
            continue
        psi = math.pi * params.d_over_lambda * math.sin(math.radians(offset))
        denominator = active_azimuth_elements * math.sin(psi)
        if abs(denominator) < 1e-12:
            array_powers.append(1.0)
        else:
            amplitude = math.sin(active_azimuth_elements * psi) / denominator
            array_powers.append(amplitude * amplitude)

    average_power = sum(array_powers) / len(array_powers)
    if average_power <= 0.0:
        return 0.0
    uncapped_db = peak_db + 10.0 * math.log10(average_power)
    return min(params.g_max_db, max(0.0, uncapped_db))


def expected_zone_gain_db(
    codebook: Codebook,
    panel_config: Mapping[int, int],
    zone: int,
) -> float:
    """Independently compute the zone's mean panel power in linear units."""
    serving_panels = codebook.layout.panels_of(zone)
    total_linear_power = 0.0
    for panel_id in serving_panels:
        index = panel_config.get(panel_id, 0)
        gain_db = expected_entry_gain_db(codebook, index, zone)
        total_linear_power += 10.0 ** (gain_db / 10.0)
    mean_linear_power = total_linear_power / len(serving_panels)
    return min(
        codebook.params.g_max_db,
        10.0 * math.log10(mean_linear_power),
    )

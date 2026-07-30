"""Roughness surrogate models and calibration-state propagation."""

from __future__ import annotations

import math

from abaqus_mcp_server.polishing_quality.schema import (
    RoughnessModelConfig,
    StationConfig,
)

UNVERIFIED_DEFAULT_C = 1.0e-4


def evolve_roughness(
    *,
    initial_Ra_um: float,
    polishing_dose: float,
    pressure_nonuniformity: float,
    model: RoughnessModelConfig,
    station: StationConfig,
) -> tuple[float, str]:
    calibrated = bool(model.calibration_file or model.C or station.roughness_C)
    coefficient = station.roughness_C or model.C or UNVERIFIED_DEFAULT_C
    threshold = model.over_polishing_threshold
    over_polishing = (
        max(0.0, polishing_dose - threshold) if threshold is not None else 0.0
    )
    value = (
        station.Ra_floor_um
        + (initial_Ra_um - station.Ra_floor_um)
        * math.exp(-coefficient * polishing_dose)
        + model.nonuniformity_penalty * max(0.0, pressure_nonuniformity)
        + model.over_polishing_penalty * over_polishing
    )
    return max(station.Ra_floor_um, value), (
        "CALIBRATED" if calibrated else "UNVERIFIED"
    )

"""Preston-power material-removal model with explicit calibration status."""

from __future__ import annotations

import math
from dataclasses import dataclass

from abaqus_mcp_server.polishing_quality.schema import (
    RemovalModelConfig,
    StationConfig,
)

UNVERIFIED_DEFAULT_K = 1.0e-9


@dataclass(frozen=True)
class RemovalResult:
    delta_h_mm: float
    status: str
    effective_K: float
    wear_factor: float


def removal_increment(
    *,
    pressure_MPa: float,
    relative_speed_mm_s: float,
    delta_t_s: float,
    elapsed_stage_s: float,
    model: RemovalModelConfig,
    station: StationConfig,
) -> RemovalResult:
    calibrated = bool(model.calibration_file or model.K or station.removal_K)
    effective_k = station.removal_K or model.K or UNVERIFIED_DEFAULT_K
    wear = math.exp(-station.wear_rate_per_min * elapsed_stage_s / 60.0)
    delta = (
        effective_k
        * pressure_MPa**model.alpha
        * relative_speed_mm_s**model.beta
        * delta_t_s
        * station.grit_factor
        * wear
    )
    maximum = model.max_step_removal_um / 1000.0
    return RemovalResult(
        delta_h_mm=min(maximum, max(0.0, delta)),
        status="CALIBRATED" if calibrated else "UNVERIFIED_DEFAULT",
        effective_K=effective_k,
        wear_factor=wear,
    )


def apply_removal(radius_mm: float, delta_h_mm: float) -> float:
    updated = radius_mm - delta_h_mm
    if updated <= 0:
        raise ValueError("material removal would create a non-positive radius")
    return updated

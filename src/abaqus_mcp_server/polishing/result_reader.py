"""Pure metric calculations shared with the fixed ODB worker."""

from __future__ import annotations

import math
from typing import Iterable, Sequence


def project_force(vector: Sequence[float], normal: Sequence[float]) -> float:
    if len(vector) != 3 or len(normal) != 3:
        raise ValueError("force vector and normal must have three components")
    values = [float(value) for value in (*vector, *normal)]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("force vector and normal must be finite")
    magnitude = math.sqrt(sum(float(value) ** 2 for value in normal))
    if magnitude == 0:
        raise ValueError("normal must be nonzero")
    return sum(float(vector[index]) * float(normal[index]) for index in range(3)) / magnitude


def integrate_pressure(pressures: Iterable[float], areas: Iterable[float]) -> float:
    pressure_values, area_values = list(pressures), list(areas)
    if len(pressure_values) != len(area_values) or not pressure_values:
        raise ValueError("pressures and areas must be non-empty and equally sized")
    total = 0.0
    for pressure, area in zip(pressure_values, area_values):
        if (
            isinstance(pressure, bool)
            or isinstance(area, bool)
            or not math.isfinite(float(pressure))
            or not math.isfinite(float(area))
            or float(pressure) < 0
            or float(area) <= 0
        ):
            raise ValueError("pressures must be nonnegative and areas positive")
        total += float(pressure) * float(area)
    return total  # MPa * mm^2 == N


def weighted_percentile(
    values: Iterable[float], weights: Iterable[float], percentile: float
) -> float:
    pairs = sorted(zip(values, weights), key=lambda item: item[0])
    if not pairs or not 0 <= percentile <= 100:
        raise ValueError("invalid weighted percentile input")
    if any(
        not math.isfinite(float(value))
        or not math.isfinite(float(weight))
        or float(weight) <= 0
        for value, weight in pairs
    ):
        raise ValueError("values must be finite and weights positive")
    threshold = sum(float(weight) for _, weight in pairs) * percentile / 100.0
    cumulative = 0.0
    for value, weight in pairs:
        cumulative += float(weight)
        if cumulative >= threshold:
            return float(value)
    return float(pairs[-1][0])


def force_balance_error_pct(*forces: float) -> float:
    magnitudes = [abs(float(force)) for force in forces]
    if not magnitudes or not all(math.isfinite(force) for force in magnitudes):
        raise ValueError("forces must be finite")
    reference = max(magnitudes)
    if reference == 0:
        return 0.0
    return 100.0 * (max(magnitudes) - min(magnitudes)) / reference


def contact_statistics(
    pressures: Sequence[float], areas: Sequence[float]
) -> dict[str, float]:
    force = integrate_pressure(pressures, areas)
    total_area = sum(float(area) for area in areas)
    mean = force / total_area
    return {
        "contact_integral_force_N": force,
        "contact_area_mm2": total_area,
        "mean_cpress_MPa": mean,
        "p50_cpress_MPa": weighted_percentile(pressures, areas, 50.0),
        "p90_cpress_MPa": weighted_percentile(pressures, areas, 90.0),
        "p95_cpress_MPa": weighted_percentile(pressures, areas, 95.0),
        "p99_cpress_MPa": weighted_percentile(pressures, areas, 99.0),
        "max_cpress_MPa": max(float(value) for value in pressures),
    }

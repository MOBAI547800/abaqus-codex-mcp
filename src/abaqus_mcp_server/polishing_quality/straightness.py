"""Straightness evaluation along cylindrical generatrices."""

from __future__ import annotations

from dataclasses import dataclass

from abaqus_mcp_server.polishing_quality.surface_grid import SurfaceGrid


@dataclass(frozen=True)
class StraightnessGeneratrix:
    theta_deg: float
    straightness_um: float
    slope_mm_per_mm: float
    intercept_mm: float


def evaluate_straightness(grid: SurfaceGrid) -> list[StraightnessGeneratrix]:
    return [
        _fit_generatrix(grid.theta_deg[itheta], grid.x_mm, grid.generatrix(itheta))
        for itheta in range(grid.nt)
    ]


def _fit_generatrix(
    theta_deg: float, xs: list[float], values: list[float]
) -> StraightnessGeneratrix:
    if len(xs) < 2:
        raise ValueError("straightness requires at least two axial points")
    mean_x = sum(xs) / len(xs)
    mean_y = sum(values) / len(values)
    denominator = sum((value - mean_x) ** 2 for value in xs)
    slope = (
        sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, values))
        / denominator
        if denominator
        else 0.0
    )
    intercept = mean_y - slope * mean_x
    residuals = [y - (slope * x + intercept) for x, y in zip(xs, values)]
    return StraightnessGeneratrix(
        theta_deg=theta_deg,
        straightness_um=(max(residuals) - min(residuals)) * 1000.0,
        slope_mm_per_mm=slope,
        intercept_mm=intercept,
    )

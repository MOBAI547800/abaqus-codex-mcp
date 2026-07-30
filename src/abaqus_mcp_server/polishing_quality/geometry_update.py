"""Geometry update and volume-conservation helpers."""

from __future__ import annotations

import math

from abaqus_mcp_server.polishing_quality.surface_grid import SurfaceGrid


def removed_volume_mm3(grid: SurfaceGrid) -> float:
    dtheta = math.radians(grid.angular_step_deg)
    volume = 0.0
    for index, (initial, current) in enumerate(
        zip(grid.initial_radius_mm, grid.radius_mm)
    ):
        if current > initial + 1.0e-12:
            raise ValueError(f"surface radius increased at cell {index}")
        volume += 0.5 * (initial * initial - current * current) * dtheta * grid.axial_step_mm
    return max(0.0, volume)


def depth_integral_volume_mm3(grid: SurfaceGrid) -> float:
    return sum(
        depth * 2.0 * math.pi * initial * grid.axial_step_mm / grid.nt
        for depth, initial in zip(grid.removed_depth_mm, grid.initial_radius_mm)
    )


def volume_conservation_error_pct(grid: SurfaceGrid) -> float:
    exact = removed_volume_mm3(grid)
    approximate = depth_integral_volume_mm3(grid)
    if exact == 0:
        return 0.0 if approximate == 0 else float("inf")
    return abs(approximate - exact) / exact * 100.0

"""Polishing efficiency metrics with explicit verification state."""

from __future__ import annotations

from dataclasses import dataclass

from abaqus_mcp_server.polishing_quality.geometry_update import removed_volume_mm3
from abaqus_mcp_server.polishing_quality.surface_grid import SurfaceGrid


@dataclass(frozen=True)
class EfficiencyMetrics:
    cycle_time_min: float
    removed_volume_mm3: float
    material_removal_efficiency_mm3_per_min: float
    qualified_surface_area_mm2: float
    qualified_area_efficiency_mm2_per_min: float
    qualified_area_ratio: float
    status: str


def evaluate_efficiency(
    grid: SurfaceGrid,
    *,
    process_time_s: float,
    removal_status: str,
) -> EfficiencyMetrics:
    if process_time_s <= 0:
        raise ValueError("process time must be positive")
    time_min = process_time_s / 60.0
    removed = removed_volume_mm3(grid)
    areas = [grid.cell_area_mm2(index) for index in range(grid.size)]
    total_area = sum(areas)
    qualified_area = sum(
        area for area, qualified in zip(areas, grid.qualified) if qualified
    )
    ratio = qualified_area / total_area if total_area else 0.0
    return EfficiencyMetrics(
        cycle_time_min=time_min,
        removed_volume_mm3=removed,
        material_removal_efficiency_mm3_per_min=removed / time_min,
        qualified_surface_area_mm2=qualified_area,
        qualified_area_efficiency_mm2_per_min=qualified_area / time_min,
        qualified_area_ratio=ratio,
        status="CALIBRATED" if removal_status == "CALIBRATED" else "UNVERIFIED",
    )

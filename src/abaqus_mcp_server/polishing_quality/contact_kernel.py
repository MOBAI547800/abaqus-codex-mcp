"""Discrete equivalent contact-pressure kernels normalized to normal force."""

from __future__ import annotations

import csv
import math
from pathlib import Path

from abaqus_mcp_server.polishing_quality.schema import StationConfig
from abaqus_mcp_server.polishing_quality.surface_grid import SurfaceGrid


def pressure_kernel(
    grid: SurfaceGrid,
    *,
    center_x_mm: float,
    center_theta_deg: float,
    station: StationConfig,
    measured_kernel_csv: Path | None = None,
) -> list[tuple[int, float]]:
    axial_half = station.tool.effective_length_mm / 2.0
    arc_half = station.circumferential_contact_width_mm / 2.0
    if axial_half <= 0 or arc_half <= 0:
        raise ValueError("contact dimensions must be positive")

    candidates: list[tuple[int, float, float]] = []
    for ix, x_value in enumerate(grid.x_mm):
        dx = x_value - center_x_mm
        if abs(dx) > axial_half + grid.axial_step_mm:
            continue
        for itheta, theta in enumerate(grid.theta_deg):
            index = grid.index(ix, itheta)
            delta_deg = ((theta - center_theta_deg + 180.0) % 360.0) - 180.0
            arc = grid.radius_mm[index] * math.radians(delta_deg)
            if abs(arc) > arc_half + grid.radius_mm[index] * math.radians(
                grid.angular_step_deg
            ):
                continue
            normalized_x = dx / axial_half
            normalized_arc = arc / arc_half
            value = _kernel_value(
                station.contact_kernel,
                normalized_x,
                normalized_arc,
                measured_kernel_csv,
            )
            if value > 0:
                candidates.append((index, value, grid.cell_area_mm2(index)))

    normalizer = sum(value * area for _, value, area in candidates)
    if normalizer <= 0:
        raise ValueError("contact kernel has no overlap with the surface grid")
    scale = station.normal_force_N / normalizer
    return [(index, value * scale) for index, value, _ in candidates]


def _kernel_value(
    kind: str,
    normalized_x: float,
    normalized_arc: float,
    measured_kernel_csv: Path | None,
) -> float:
    radius2 = normalized_x**2 + normalized_arc**2
    if kind == "uniform":
        return 1.0 if abs(normalized_x) <= 1 and abs(normalized_arc) <= 1 else 0.0
    if kind == "elliptical":
        return math.sqrt(max(0.0, 1.0 - radius2)) if radius2 <= 1 else 0.0
    if kind == "gaussian":
        return math.exp(-2.0 * radius2) if radius2 <= 4.0 else 0.0
    if kind == "measured_kernel":
        if measured_kernel_csv is None:
            raise ValueError("resolved measured kernel CSV is required")
        return _nearest_measured(measured_kernel_csv, normalized_x, normalized_arc)
    raise ValueError(f"unsupported contact kernel: {kind}")


def _nearest_measured(path: Path, x_value: float, y_value: float) -> float:
    nearest_distance = float("inf")
    nearest_value = 0.0
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not {"normalized_x", "normalized_y", "weight"}.issubset(
            reader.fieldnames
        ):
            raise ValueError("measured kernel requires normalized_x,normalized_y,weight")
        for row in reader:
            dx = float(row["normalized_x"]) - x_value
            dy = float(row["normalized_y"]) - y_value
            distance = dx * dx + dy * dy
            if distance < nearest_distance:
                nearest_distance = distance
                nearest_value = max(0.0, float(row["weight"]))
    return nearest_value


def integrated_force_N(grid: SurfaceGrid, kernel: list[tuple[int, float]]) -> float:
    return sum(pressure * grid.cell_area_mm2(index) for index, pressure in kernel)

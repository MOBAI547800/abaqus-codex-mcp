"""Periodic cylindrical surface state grid."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

from abaqus_mcp_server.polishing_quality.schema import RigidPolishingQualityConfig


@dataclass
class SurfaceGrid:
    x_mm: list[float]
    theta_deg: list[float]
    initial_radius_mm: list[float]
    radius_mm: list[float]
    initial_Ra_um: list[float]
    Ra_um: list[float]
    removed_depth_mm: list[float]
    dose: list[float]
    pressure_time_integral: list[float]
    sliding_distance_mm: list[float]
    dwell_time_s: list[float]
    rough_passes: list[int]
    fine_passes: list[int]
    qualified: list[bool]
    axial_step_mm: float
    angular_step_deg: float

    @property
    def nx(self) -> int:
        return len(self.x_mm)

    @property
    def nt(self) -> int:
        return len(self.theta_deg)

    @property
    def size(self) -> int:
        return self.nx * self.nt

    def index(self, ix: int, itheta: int) -> int:
        return ix * self.nt + (itheta % self.nt)

    def cell_area_mm2(self, index: int) -> float:
        circumference_step = (
            self.radius_mm[index] * math.radians(self.angular_step_deg)
        )
        return self.axial_step_mm * circumference_step

    def section(self, ix: int) -> list[float]:
        start = ix * self.nt
        return self.radius_mm[start : start + self.nt]

    def generatrix(self, itheta: int) -> list[float]:
        return [self.radius_mm[self.index(ix, itheta)] for ix in range(self.nx)]


def _axis(start: float, length: float, step: float) -> list[float]:
    count = int(round(length / step))
    if count < 1:
        raise ValueError("surface grid must contain at least two axial points")
    return [start + length * i / count for i in range(count + 1)]


def build_surface_grid(
    config: RigidPolishingQualityConfig,
    *,
    measured_csv: Path | None = None,
) -> SurfaceGrid:
    xs = _axis(
        config.polishing_zone.start_mm,
        config.polishing_zone.length_mm,
        config.surface_grid.axial_step_mm,
    )
    nt = int(round(360.0 / config.surface_grid.angular_step_deg))
    thetas = [i * 360.0 / nt for i in range(nt)]
    size = len(xs) * nt
    base_radius = config.workpiece.diameter_mm / 2.0
    initial = [base_radius] * size
    initial_ra = [config.workpiece.initial_surface.initial_Ra_um] * size

    source = config.workpiece.initial_surface
    if source.type == "synthetic_error":
        center_x = config.polishing_zone.start_mm + config.polishing_zone.length_mm / 2.0
        half_length = max(config.polishing_zone.length_mm / 2.0, 1.0e-12)
        for ix, x_value in enumerate(xs):
            normalized_x = (x_value - center_x) / half_length
            taper_mm = (
                source.taper_um_per_100mm * (x_value - center_x) / 100.0 / 1000.0
            )
            bow_mm = source.axis_bow_um / 1000.0 * (1.0 - normalized_x**2)
            for itheta, theta in enumerate(thetas):
                angle = math.radians(theta)
                error_mm = (
                    source.eccentricity_um / 1000.0 * math.cos(angle)
                    + source.ovality_um / 2000.0 * math.cos(2.0 * angle)
                    + taper_mm
                    + bow_mm
                    + source.local_waviness_um
                    / 1000.0
                    * math.sin(source.waviness_lobes * angle)
                )
                initial[ix * nt + itheta] += error_mm
    elif source.type == "measured_surface_csv":
        if measured_csv is None:
            raise ValueError("resolved measured surface CSV is required")
        _load_measured_surface(measured_csv, xs, thetas, initial, initial_ra)

    return SurfaceGrid(
        x_mm=xs,
        theta_deg=thetas,
        initial_radius_mm=initial.copy(),
        radius_mm=initial.copy(),
        initial_Ra_um=initial_ra.copy(),
        Ra_um=initial_ra.copy(),
        removed_depth_mm=[0.0] * size,
        dose=[0.0] * size,
        pressure_time_integral=[0.0] * size,
        sliding_distance_mm=[0.0] * size,
        dwell_time_s=[0.0] * size,
        rough_passes=[0] * size,
        fine_passes=[0] * size,
        qualified=[False] * size,
        axial_step_mm=config.surface_grid.axial_step_mm,
        angular_step_deg=config.surface_grid.angular_step_deg,
    )


def _load_measured_surface(
    path: Path,
    xs: list[float],
    thetas: list[float],
    radii: list[float],
    roughness: list[float],
) -> None:
    expected = {(round(x, 9), round(theta, 9)) for x in xs for theta in thetas}
    observed: set[tuple[float, float]] = set()
    lookup_x = {round(value, 9): index for index, value in enumerate(xs)}
    lookup_t = {round(value, 9): index for index, value in enumerate(thetas)}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"x_mm", "theta_deg", "radius_mm", "Ra_um"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError("measured CSV requires x_mm,theta_deg,radius_mm,Ra_um")
        for row in reader:
            key = (round(float(row["x_mm"]), 9), round(float(row["theta_deg"]) % 360.0, 9))
            if key in observed:
                raise ValueError(f"duplicate measured surface cell: {key}")
            if key not in expected:
                raise ValueError(f"measured surface cell is outside configured grid: {key}")
            observed.add(key)
            index = lookup_x[key[0]] * len(thetas) + lookup_t[key[1]]
            radii[index] = float(row["radius_mm"])
            roughness[index] = float(row["Ra_um"])
    missing = expected - observed
    if missing:
        raise ValueError(f"measured surface CSV is incomplete: {len(missing)} cells missing")

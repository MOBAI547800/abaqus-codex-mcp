"""Deterministic two-stage polishing kinematics."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from abaqus_mcp_server.polishing_quality.schema import RigidPolishingQualityConfig


@dataclass(frozen=True)
class KinematicSample:
    station: str
    time_s: float
    delta_t_s: float
    center_x_mm: float
    center_theta_deg: float


def cycle_time_s(config: RigidPolishingQualityConfig) -> float:
    base = 2.0 * config.traverse.stroke_mm / config.traverse.speed_mms
    reversal = 2.0 * config.traverse.acceleration_time_s
    active_stations = int(config.rough_station.enabled) + int(config.fine_station.enabled)
    return config.traverse.cycles * (base + reversal) * active_stations


def iter_kinematic_samples(
    config: RigidPolishingQualityConfig,
    *,
    custom_profile_csv: Path | None = None,
) -> Iterator[KinematicSample]:
    stage_duration = cycle_time_s(config) / (
        int(config.rough_station.enabled) + int(config.fine_station.enabled)
    )
    delta_t = config.removal_model.time_step_s
    global_time = 0.0
    for station_name, enabled in (
        ("rough", config.rough_station.enabled),
        ("fine", config.fine_station.enabled),
    ):
        if not enabled:
            continue
        steps = max(1, math.ceil(stage_duration / delta_t))
        for step in range(steps):
            local_time = min(step * delta_t, stage_duration)
            actual_dt = min(delta_t, stage_duration - local_time)
            if actual_dt <= 0:
                continue
            center = traverse_position(
                config,
                local_time,
                stage_duration,
                custom_profile_csv=custom_profile_csv,
            )
            rotation_sign = -1.0 if config.workpiece_motion.direction == "clockwise" else 1.0
            theta = (
                rotation_sign * config.workpiece_motion.rpm * 6.0 * global_time
            ) % 360.0
            yield KinematicSample(
                station=station_name,
                time_s=global_time,
                delta_t_s=actual_dt,
                center_x_mm=center,
                center_theta_deg=theta,
            )
            global_time += actual_dt


def traverse_position(
    config: RigidPolishingQualityConfig,
    time_s: float,
    stage_duration_s: float,
    *,
    custom_profile_csv: Path | None = None,
) -> float:
    start = config.polishing_zone.start_mm
    stroke = config.traverse.stroke_mm
    if config.traverse.profile == "custom_profile":
        if custom_profile_csv is None:
            raise ValueError("resolved custom profile CSV is required")
        fraction = _interpolate_custom_profile(custom_profile_csv, time_s, stage_duration_s)
    else:
        phase = (time_s / stage_duration_s * config.traverse.cycles) % 1.0
        if config.traverse.profile == "sinusoidal":
            fraction = 0.5 - 0.5 * math.cos(2.0 * math.pi * phase)
        else:
            raw = 2.0 * phase if phase < 0.5 else 2.0 * (1.0 - phase)
            smoothing = min(
                0.49,
                config.traverse.acceleration_time_s
                / max(stage_duration_s / config.traverse.cycles, 1.0e-12),
            )
            if smoothing > 0 and raw < smoothing:
                fraction = smoothing * 0.5 * (1.0 - math.cos(math.pi * raw / smoothing))
            elif smoothing > 0 and raw > 1.0 - smoothing:
                remaining = 1.0 - raw
                fraction = 1.0 - smoothing * 0.5 * (
                    1.0 - math.cos(math.pi * remaining / smoothing)
                )
            else:
                fraction = raw
    return start + stroke * min(1.0, max(0.0, fraction))


def _interpolate_custom_profile(path: Path, time_s: float, duration_s: float) -> float:
    points: list[tuple[float, float]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not {"time_fraction", "position_fraction"}.issubset(
            reader.fieldnames
        ):
            raise ValueError("custom profile requires time_fraction,position_fraction")
        for row in reader:
            points.append((float(row["time_fraction"]), float(row["position_fraction"])))
    if len(points) < 2 or points[0][0] != 0.0 or points[-1][0] != 1.0:
        raise ValueError("custom profile must span time_fraction 0..1")
    fraction = (time_s / duration_s) % 1.0
    for left, right in zip(points, points[1:]):
        if left[0] <= fraction <= right[0]:
            weight = (fraction - left[0]) / (right[0] - left[0])
            return left[1] + weight * (right[1] - left[1])
    return points[-1][1]

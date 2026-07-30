"""Calibration CSV validation and lightweight parameter fitting."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CalibrationFit:
    stage: str
    removal_K: float
    roughness_C: float
    sample_count: int


REQUIRED_COLUMNS = {
    "stage",
    "grit",
    "normal_force_N",
    "belt_speed_mps",
    "workpiece_rpm",
    "traverse_speed_mms",
    "passes",
    "initial_Ra_um",
    "final_Ra_um",
    "removed_depth_um",
}


def fit_calibration(path: Path) -> dict[str, CalibrationFit]:
    rows: dict[str, list[dict[str, float | str]]] = {"rough": [], "fine": []}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
            missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
            raise ValueError(f"calibration CSV is missing columns: {sorted(missing)}")
        for raw in reader:
            stage = raw["stage"].strip().lower()
            if stage not in rows:
                raise ValueError("calibration stage must be rough or fine")
            numeric = {
                key: float(raw[key])
                for key in REQUIRED_COLUMNS
                if key not in {"stage", "grit"}
            }
            if any(value < 0 for value in numeric.values()):
                raise ValueError("calibration values must be non-negative")
            rows[stage].append({**numeric, "grit": raw["grit"]})

    result: dict[str, CalibrationFit] = {}
    for stage, samples in rows.items():
        if not samples:
            continue
        k_values: list[float] = []
        c_values: list[float] = []
        for sample in samples:
            force = float(sample["normal_force_N"])
            speed_mm_s = float(sample["belt_speed_mps"]) * 1000.0
            passes = max(float(sample["passes"]), 1.0)
            removed_mm = float(sample["removed_depth_um"]) / 1000.0
            exposure = max(force * speed_mm_s * passes, 1.0e-18)
            k_values.append(removed_mm / exposure)
            initial = float(sample["initial_Ra_um"])
            final = float(sample["final_Ra_um"])
            if 0 < final < initial:
                import math

                c_values.append(-math.log(final / initial) / exposure)
        if not c_values:
            raise ValueError(f"{stage} calibration has no improving roughness sample")
        result[stage] = CalibrationFit(
            stage=stage,
            removal_K=sum(k_values) / len(k_values),
            roughness_C=sum(c_values) / len(c_values),
            sample_count=len(samples),
        )
    if not result:
        raise ValueError("calibration CSV contains no samples")
    return result

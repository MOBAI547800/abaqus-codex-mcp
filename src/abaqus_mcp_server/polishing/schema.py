"""Strict configuration models for dual-belt polishing."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

StrictPositive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
StrictNonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("*", mode="before")
    @classmethod
    def reject_bool_and_nonfinite(cls, value: Any) -> Any:
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("NaN and infinity are not allowed")
        return value


class UnitsConfig(StrictModel):
    length: Literal["mm"] = "mm"
    force: Literal["N"] = "N"
    time: Literal["s"] = "s"
    stress: Literal["MPa"] = "MPa"
    mass: Literal["tonne"] = "tonne"


class WorkpieceConfig(StrictModel):
    diameter_mm: StrictPositive = 26.0
    length_mm: StrictPositive = 160.0
    grinding_zone_start_mm: StrictNonNegative = 40.0
    grinding_zone_end_mm: StrictPositive = 120.0
    elastic_modulus_MPa: StrictPositive = 200000.0
    poisson_ratio: Annotated[float, Field(gt=-1.0, lt=0.5, allow_inf_nan=False)] = 0.3
    density_tonne_per_mm3: StrictPositive = 7.9e-9

    @model_validator(mode="after")
    def validate_zone(self) -> "WorkpieceConfig":
        if not self.grinding_zone_start_mm < self.grinding_zone_end_mm <= self.length_mm:
            raise ValueError("grinding zone must be ordered and inside the workpiece")
        return self


class StationConfig(StrictModel):
    enabled: bool = True
    big_pulley_diameter_mm: StrictPositive = 63.0
    small_pulley_diameter_mm: StrictPositive = 24.0
    center_distance_mm: StrictPositive = 207.0
    belt_width_mm: StrictPositive = 30.0
    target_force_N: StrictPositive
    pretension_force_N: StrictPositive
    friction_coefficient: Annotated[float, Field(ge=0.0, le=2.0, allow_inf_nan=False)]
    side: Literal[-1, 1]

    @model_validator(mode="after")
    def validate_pulley_geometry(self) -> "StationConfig":
        radius_difference = abs(
            self.big_pulley_diameter_mm - self.small_pulley_diameter_mm
        ) / 2.0
        if self.center_distance_mm <= radius_difference:
            raise ValueError("center distance must exceed the pulley radius difference")
        return self


class StationsConfig(StrictModel):
    rough: StationConfig = Field(
        default_factory=lambda: StationConfig(
            target_force_N=30.0,
            pretension_force_N=90.0,
            friction_coefficient=0.45,
            side=-1,
        )
    )
    fine: StationConfig = Field(
        default_factory=lambda: StationConfig(
            target_force_N=20.0,
            pretension_force_N=60.0,
            friction_coefficient=0.35,
            side=1,
        )
    )

    @model_validator(mode="after")
    def validate_mirror(self) -> "StationsConfig":
        if self.rough.side == self.fine.side:
            raise ValueError("rough and fine stations must occupy opposite mirrored sides")
        return self


class IsotropicShellConfig(StrictModel):
    elastic_modulus_MPa: StrictPositive = 4000.0
    poisson_ratio: Annotated[float, Field(gt=-1.0, lt=0.5, allow_inf_nan=False)] = 0.3
    density_tonne_per_mm3: StrictPositive = 1.2e-9


class OrthotropicShellConfig(StrictModel):
    E1_MPa: StrictPositive = 6000.0
    E2_MPa: StrictPositive = 2500.0
    nu12: Annotated[float, Field(gt=-1.0, lt=0.5, allow_inf_nan=False)] = 0.28
    G12_MPa: StrictPositive = 1200.0
    G13_MPa: StrictPositive = 1000.0
    G23_MPa: StrictPositive = 800.0
    density_tonne_per_mm3: StrictPositive = 1.2e-9


class BeltMaterialsConfig(StrictModel):
    model: Literal["isotropic_shell", "orthotropic_shell"] = "orthotropic_shell"
    thickness_mm: StrictPositive = 1.0
    isotropic: IsotropicShellConfig = Field(default_factory=IsotropicShellConfig)
    orthotropic: OrthotropicShellConfig = Field(default_factory=OrthotropicShellConfig)
    calibration_status: Literal["UNCALIBRATED_ENGINEERING_BASELINE"] = (
        "UNCALIBRATED_ENGINEERING_BASELINE"
    )


class ContactConfig(StrictModel):
    normal_behavior: Literal["hard", "penalty"] = "hard"
    tangential_behavior: Literal["penalty"] = "penalty"
    finite_sliding: Literal[True] = True
    stabilization: StrictNonNegative = 2.0e-4
    initial_clearance_mm: StrictNonNegative = 0.05


class ActuatorConfig(StrictModel):
    mode: Literal["rotational_compliance", "translational_compliance"] = (
        "rotational_compliance"
    )
    calibration_variable: Literal[
        "frame_zero_offset_deg", "actuator_displacement_mm"
    ] = "frame_zero_offset_deg"
    rotational_stiffness_Nmm_per_rad: StrictPositive = 600000.0
    translational_stiffness_N_per_mm: StrictPositive = 100.0
    damping_ratio: Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)] = 0.05
    max_offset_deg: StrictPositive = 2.0
    max_displacement_mm: StrictPositive = 2.0


class MeshConfig(StrictModel):
    workpiece_global_size_mm: StrictPositive = 4.0
    workpiece_contact_size_mm: StrictPositive = 1.0
    belt_global_size_mm: StrictPositive = 4.0
    belt_contact_size_mm: StrictPositive = 1.0
    circumferential_divisions: Annotated[int, Field(ge=24, le=240)] = 48
    radial_divisions: Annotated[int, Field(ge=2, le=30)] = 5


class StepConfig(StrictModel):
    pretension_time_s: StrictPositive = 1.0
    approach_time_s: StrictPositive = 1.0
    equilibrium_time_s: StrictPositive = 1.0
    hold_time_s: StrictPositive = 0.5
    initial_increment: StrictPositive = 0.01
    minimum_increment: StrictPositive = 1.0e-8
    maximum_increment: StrictPositive = 0.1


class OutputConfig(StrictModel):
    create_cae: bool = True
    write_input: bool = True
    field_variables: list[str] = Field(
        default_factory=lambda: [
            "S",
            "LE",
            "U",
            "RF",
            "CPRESS",
            "COPEN",
            "CSLIP",
            "CNORMF",
            "CSTATUS",
        ]
    )
    history_variables: list[str] = Field(
        default_factory=lambda: [
            "ALLIE",
            "ALLKE",
            "ALLSE",
            "ALLSD",
            "ALLAE",
            "ETOTAL",
        ]
    )


class SolverConfig(StrictModel):
    cpus: Annotated[int, Field(ge=1, le=64)] = 1
    timeout_sec: Annotated[int, Field(ge=1, le=86400)] = 3600
    max_jobs: Annotated[int, Field(ge=3, le=100)] = 24
    max_failed_jobs: Annotated[int, Field(ge=0, le=20)] = 4


class ValidationConfig(StrictModel):
    pretension_error_pct: StrictPositive = 2.0
    target_relative_error_pct: StrictPositive = 3.0
    target_absolute_error_N: StrictPositive = 0.5
    force_balance_error_pct: StrictPositive = 5.0
    stabilization_energy_ratio_pct: StrictPositive = 5.0
    kinetic_energy_ratio_pct: StrictPositive = 5.0
    max_penetration_mm: StrictPositive = 0.05
    max_cpress_MPa: StrictPositive = 230.0
    zero_force_tolerance_N: StrictPositive = 0.1
    jump_force_ratio: StrictPositive = 20.0
    jump_force_N: StrictPositive = 1000.0


class DualBeltPolishingConfig(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    project_name: str
    units: UnitsConfig = Field(default_factory=UnitsConfig)
    workpiece: WorkpieceConfig = Field(default_factory=WorkpieceConfig)
    stations: StationsConfig = Field(default_factory=StationsConfig)
    belt_materials: BeltMaterialsConfig = Field(default_factory=BeltMaterialsConfig)
    contact: ContactConfig = Field(default_factory=ContactConfig)
    actuator: ActuatorConfig = Field(default_factory=ActuatorConfig)
    mesh: MeshConfig = Field(default_factory=MeshConfig)
    steps: StepConfig = Field(default_factory=StepConfig)
    outputs: OutputConfig = Field(default_factory=OutputConfig)
    solver: SolverConfig = Field(default_factory=SolverConfig)
    validation: ValidationConfig = Field(default_factory=ValidationConfig)
    uncalibrated_parameters: list[str] = Field(
        default_factory=lambda: [
            "belt_materials",
            "contact.friction_coefficient",
            "stations.*.pretension_force_N",
            "actuator.stiffness",
            "stations.*.target_force_N",
        ]
    )

    @field_validator("project_name")
    @classmethod
    def safe_project_name(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value):
            raise ValueError(
                "project_name must be 1-64 safe ASCII letters, digits, _, -, or ."
            )
        if value in {".", ".."}:
            raise ValueError("unsafe project_name")
        return value

    def normalized_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_none=False)


def load_config(path: Path) -> DualBeltPolishingConfig:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("configuration root must be a JSON object")
    return DualBeltPolishingConfig.model_validate(data)

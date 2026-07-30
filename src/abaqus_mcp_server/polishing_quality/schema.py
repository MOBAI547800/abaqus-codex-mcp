"""Strict input contract for rigid-equivalent polishing-quality simulation."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


def _reject_numeric_bool(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("boolean is not a valid numeric value")
    return value


FiniteFloat = Annotated[
    float, BeforeValidator(_reject_numeric_bool), Field(allow_inf_nan=False)
]
PositiveFloat = Annotated[
    float, BeforeValidator(_reject_numeric_bool), Field(gt=0, allow_inf_nan=False)
]
NonNegativeFloat = Annotated[
    float, BeforeValidator(_reject_numeric_bool), Field(ge=0, allow_inf_nan=False)
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_bool_and_nonfinite(cls, value: Any) -> Any:
        if isinstance(value, bool):
            return value
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("NaN and infinity are not allowed")
        return value


class InitialSurfaceConfig(StrictModel):
    type: Literal["ideal_cylinder", "synthetic_error", "measured_surface_csv"] = (
        "ideal_cylinder"
    )
    csv_path: str | None = None
    initial_Ra_um: PositiveFloat = 1.2
    eccentricity_um: FiniteFloat = 0.0
    ovality_um: FiniteFloat = 0.0
    taper_um_per_100mm: FiniteFloat = 0.0
    axis_bow_um: FiniteFloat = 0.0
    local_waviness_um: FiniteFloat = 0.0
    waviness_lobes: Annotated[
        int, BeforeValidator(_reject_numeric_bool), Field(ge=1, le=100)
    ] = 6

    @model_validator(mode="after")
    def validate_source(self) -> "InitialSurfaceConfig":
        if self.type == "measured_surface_csv" and not self.csv_path:
            raise ValueError("csv_path is required for measured_surface_csv")
        if self.type != "measured_surface_csv" and self.csv_path is not None:
            raise ValueError("csv_path is only valid for measured_surface_csv")
        return self


class WorkpieceConfig(StrictModel):
    diameter_mm: PositiveFloat = 26.0
    length_mm: PositiveFloat = 160.0
    initial_surface: InitialSurfaceConfig = Field(default_factory=InitialSurfaceConfig)


class PolishingZoneConfig(StrictModel):
    start_mm: NonNegativeFloat = 0.0
    length_mm: PositiveFloat = 80.0


class SurfaceGridConfig(StrictModel):
    axial_step_mm: PositiveFloat = 0.5
    angular_step_deg: Annotated[
        float,
        BeforeValidator(_reject_numeric_bool),
        Field(gt=0, le=30, allow_inf_nan=False),
    ] = 2.0

    @field_validator("angular_step_deg")
    @classmethod
    def require_periodic_divisor(cls, value: float) -> float:
        divisions = 360.0 / value
        if abs(divisions - round(divisions)) > 1.0e-9:
            raise ValueError("angular_step_deg must divide 360 exactly")
        return value


class WorkpieceMotionConfig(StrictModel):
    rpm: PositiveFloat
    direction: Literal["clockwise", "counterclockwise"] = "clockwise"


class TraverseConfig(StrictModel):
    speed_mms: PositiveFloat
    stroke_mm: PositiveFloat = 80.0
    profile: Literal["triangle_wave", "sinusoidal", "custom_profile"] = "triangle_wave"
    cycles: Annotated[
        int, BeforeValidator(_reject_numeric_bool), Field(ge=1, le=10000)
    ]
    acceleration_time_s: PositiveFloat
    custom_profile_csv: str | None = None

    @model_validator(mode="after")
    def validate_profile(self) -> "TraverseConfig":
        if self.profile == "custom_profile" and not self.custom_profile_csv:
            raise ValueError("custom_profile_csv is required for custom_profile")
        if self.profile != "custom_profile" and self.custom_profile_csv is not None:
            raise ValueError("custom_profile_csv is only valid for custom_profile")
        return self


class RigidToolConfig(StrictModel):
    type: Literal["rigid_plane", "rigid_arc"] = "rigid_plane"
    width_mm: PositiveFloat = 30.0
    effective_length_mm: PositiveFloat = 8.0
    arc_radius_mm: PositiveFloat | None = None
    initial_clearance_mm: NonNegativeFloat = 0.05

    @model_validator(mode="after")
    def validate_arc(self) -> "RigidToolConfig":
        if self.type == "rigid_arc" and self.arc_radius_mm is None:
            raise ValueError("arc_radius_mm is required for rigid_arc")
        return self


class StationConfig(StrictModel):
    enabled: bool = True
    normal_force_N: PositiveFloat
    drive_pulley_diameter_mm: PositiveFloat = 63.0
    belt_rpm: PositiveFloat
    direction: Literal["clockwise", "counterclockwise"] = "clockwise"
    grit: str
    contact_kernel: Literal["uniform", "elliptical", "gaussian", "measured_kernel"] = (
        "elliptical"
    )
    measured_kernel_csv: str | None = None
    tool: RigidToolConfig = Field(default_factory=RigidToolConfig)
    circumferential_contact_width_mm: PositiveFloat = 4.0
    grit_factor: PositiveFloat = 1.0
    wear_rate_per_min: NonNegativeFloat = 0.0
    removal_K: PositiveFloat | None = None
    roughness_C: PositiveFloat | None = None
    Ra_floor_um: NonNegativeFloat = 0.15

    @field_validator("grit")
    @classmethod
    def validate_grit(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("grit must be explicit")
        return value

    @model_validator(mode="after")
    def validate_kernel(self) -> "StationConfig":
        if self.contact_kernel == "measured_kernel" and not self.measured_kernel_csv:
            raise ValueError("measured_kernel_csv is required for measured_kernel")
        return self


class RemovalModelConfig(StrictModel):
    type: Literal["preston_power"] = "preston_power"
    calibration_file: str | None = None
    K: PositiveFloat | None = None
    alpha: PositiveFloat = 1.0
    beta: PositiveFloat = 1.0
    time_step_s: Annotated[
        float,
        BeforeValidator(_reject_numeric_bool),
        Field(gt=0, le=1.0, allow_inf_nan=False),
    ] = 0.05
    max_step_removal_um: PositiveFloat = 0.1


class RoughnessModelConfig(StrictModel):
    type: Literal["empirical_exponential", "regression_surrogate"] = (
        "empirical_exponential"
    )
    calibration_file: str | None = None
    C: PositiveFloat | None = None
    nonuniformity_penalty: NonNegativeFloat = 0.0
    over_polishing_threshold: PositiveFloat | None = None
    over_polishing_penalty: NonNegativeFloat = 0.0


class QualityTargetsConfig(StrictModel):
    max_roundness_um: PositiveFloat | None = None
    max_straightness_um: PositiveFloat | None = None
    max_Ra_um: PositiveFloat | None = None
    minimum_efficiency_mm3_per_min: PositiveFloat | None = None


class RigidPolishingQualityConfig(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    project_name: str = "rigid_polishing_quality"
    belt_model: Literal["rigid_equivalent", "flexible_shell_legacy"] = (
        "rigid_equivalent"
    )
    workpiece: WorkpieceConfig = Field(default_factory=WorkpieceConfig)
    polishing_zone: PolishingZoneConfig = Field(default_factory=PolishingZoneConfig)
    surface_grid: SurfaceGridConfig = Field(default_factory=SurfaceGridConfig)
    workpiece_motion: WorkpieceMotionConfig
    traverse: TraverseConfig
    rough_station: StationConfig
    fine_station: StationConfig
    removal_model: RemovalModelConfig = Field(default_factory=RemovalModelConfig)
    roughness_model: RoughnessModelConfig = Field(default_factory=RoughnessModelConfig)
    quality_targets: QualityTargetsConfig = Field(default_factory=QualityTargetsConfig)

    @field_validator("project_name")
    @classmethod
    def validate_project_name(cls, value: str) -> str:
        if not value or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for char in value):
            raise ValueError("project_name must use only letters, digits, '_' or '-'")
        return value

    @model_validator(mode="after")
    def validate_geometry(self) -> "RigidPolishingQualityConfig":
        end = self.polishing_zone.start_mm + self.polishing_zone.length_mm
        if end > self.workpiece.length_mm + 1.0e-9:
            raise ValueError("polishing_zone must stay inside the workpiece")
        if self.traverse.stroke_mm > self.polishing_zone.length_mm + 1.0e-9:
            raise ValueError("traverse stroke cannot exceed polishing zone length")
        if not self.rough_station.enabled and not self.fine_station.enabled:
            raise ValueError("at least one station must be enabled")
        return self

    @property
    def removal_calibrated(self) -> bool:
        return bool(
            self.removal_model.calibration_file
            or self.removal_model.K
            or all(
                not station.enabled or station.removal_K
                for station in (self.rough_station, self.fine_station)
            )
        )

    @property
    def roughness_calibrated(self) -> bool:
        return bool(
            self.roughness_model.calibration_file
            or self.roughness_model.C
            or all(
                not station.enabled or station.roughness_C
                for station in (self.rough_station, self.fine_station)
            )
        )


def load_quality_config(path: Path) -> RigidPolishingQualityConfig:
    return RigidPolishingQualityConfig.model_validate_json(path.read_text(encoding="utf-8"))

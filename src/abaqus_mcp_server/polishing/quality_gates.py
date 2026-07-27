"""G0-G7 quality gates; convergence never overrides failed physics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GateResult:
    gate: str
    passed: bool
    message: str


def evaluate_quality_gates(
    evidence: dict[str, Any],
    *,
    target_force_N: float,
    limits: dict[str, float],
) -> list[GateResult]:
    metric = lambda name, default=float("inf"): float(evidence.get(name, default))
    gates = [
        GateResult("G0", bool(evidence.get("input_valid")), "schema, units, and paths"),
        GateResult(
            "G1",
            all(
                bool(evidence.get(name))
                for name in ("true_cylinder", "belt_closed", "mirror_valid")
            )
            and metric("initial_penetration_mm") <= limits["max_penetration_mm"],
            "geometry and initial clearance",
        ),
        GateResult(
            "G2",
            int(evidence.get("zero_volume_elements", 1)) == 0
            and bool(evidence.get("contact_mesh_valid"))
            and bool(evidence.get("lineage_stable")),
            "mesh and belt lineage",
        ),
        GateResult(
            "G3",
            metric("pretension_error_pct")
            <= limits["pretension_error_pct"]
            and not bool(evidence.get("compressive_buckling")),
            "belt pretension",
        ),
        GateResult(
            "G4",
            abs(metric("zero_force_N")) <= limits["zero_force_tolerance_N"]
            and metric("zero_contact_area_mm2", 0.0) <= 0.0,
            "zero-load contact",
        ),
        GateResult(
            "G5",
            bool(evidence.get("bracket_found"))
            and bool(evidence.get("monotonic"))
            and not bool(evidence.get("jump_detected")),
            "calibration response",
        ),
    ]
    final_force = metric("support_force_N")
    force_error = abs(final_force - target_force_N)
    relative_error = 100.0 * force_error / target_force_N
    gates.append(
        GateResult(
            "G6",
            bool(evidence.get("final_independent"))
            and (
                force_error <= limits["target_absolute_error_N"]
                or relative_error <= limits["target_relative_error_pct"]
            ),
            "target force and independent rerun",
        )
    )
    allie = metric("allie", 0.0)
    gates.append(
        GateResult(
            "G7",
            metric("force_balance_error_pct")
            <= limits["force_balance_error_pct"]
            and (0.0 if allie == 0 else 100.0 * metric("allsd", 0.0) / abs(allie))
            <= limits["stabilization_energy_ratio_pct"]
            and (0.0 if allie == 0 else 100.0 * metric("allke", 0.0) / abs(allie))
            <= limits["kinetic_energy_ratio_pct"]
            and metric("contact_area_mm2", 0.0) > 0
            and metric("max_penetration_mm") <= limits["max_penetration_mm"]
            and metric("max_cpress_MPa") <= limits["max_cpress_MPa"],
            "force balance, energy, area, penetration, and pressure",
        )
    )
    return gates


def all_gates_pass(gates: list[GateResult]) -> bool:
    return len(gates) == 8 and all(gate.passed for gate in gates)

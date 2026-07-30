from abaqus_mcp_server.polishing.quality_gates import (
    all_gates_pass,
    evaluate_quality_gates,
)
from abaqus_mcp_server.polishing.schema import ValidationConfig


def valid_evidence():
    return {
        "input_valid": True,
        "true_cylinder": True,
        "belt_closed": True,
        "mirror_valid": True,
        "initial_penetration_mm": 0.0,
        "zero_volume_elements": 0,
        "contact_mesh_valid": True,
        "lineage_stable": True,
        "pretension_error_pct": 1.0,
        "compressive_buckling": False,
        "zero_force_N": 0.0,
        "zero_contact_area_mm2": 0.0,
        "bracket_found": True,
        "monotonic": True,
        "jump_detected": False,
        "support_force_N": 30.0,
        "final_independent": True,
        "force_balance_error_pct": 2.0,
        "contact_area_mm2": 2.0,
        "max_penetration_mm": 0.01,
        "max_cpress_MPa": 20.0,
        "allie": 100.0,
        "allke": 1.0,
        "allsd": 1.0,
    }


def test_all_gates_must_pass():
    limits = ValidationConfig().model_dump()
    gates = evaluate_quality_gates(valid_evidence(), target_force_N=30.0, limits=limits)
    assert all_gates_pass(gates)
    evidence = valid_evidence()
    evidence["force_balance_error_pct"] = 10.0
    assert not all_gates_pass(
        evaluate_quality_gates(evidence, target_force_N=30.0, limits=limits)
    )

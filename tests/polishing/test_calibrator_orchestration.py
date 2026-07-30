import json

import pytest

from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.polishing.calibrator import (
    _materialize_candidate,
    _solver_quality_evidence,
    calibration_preview_text,
    prepare_calibration,
)
from abaqus_mcp_server.polishing.schema import DualBeltPolishingConfig


def make_project(workspace):
    project = workspace / "projects" / "baseline"
    (project / "config").mkdir(parents=True)
    (project / "manifests").mkdir()
    config = DualBeltPolishingConfig(project_name="baseline")
    (project / "config" / "normalized_config.json").write_text(
        config.model_dump_json(indent=2), encoding="utf-8"
    )
    (project / "manifests" / "model_manifest.json").write_text(
        json.dumps(
            {
                "config_sha256": "a" * 64,
                "model_hash": "b" * 64,
            }
        ),
        encoding="utf-8",
    )
    return project, config


def test_prepare_preview_and_reject_ambiguous_override(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    project, _ = make_project(workspace)
    monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", str(workspace))
    prepared = prepare_calibration(
        project_dir=str(project.relative_to(workspace)),
        station="rough",
        calibration_config_path=None,
        target_force_N=31.0,
        cpus=1,
        server_config=AbaqusServerConfig(),
    )
    assert prepared["targets"]["rough"] == 31.0
    assert len(prepared["config_sha256"]) == 64
    preview = calibration_preview_text(prepared)
    assert "max_jobs:" in preview
    assert prepared["config_sha256"] in preview
    with pytest.raises(ValueError, match="ambiguous"):
        prepare_calibration(
            project_dir=str(project.relative_to(workspace)),
            station="both",
            calibration_config_path=None,
            target_force_N=30.0,
            cpus=1,
            server_config=AbaqusServerConfig(),
        )
    with pytest.raises(ValueError, match="positive"):
        prepare_calibration(
            project_dir=str(project.relative_to(workspace)),
            station="rough",
            calibration_config_path=None,
            target_force_N=0.0,
            cpus=1,
            server_config=AbaqusServerConfig(),
        )
    bad_settings = workspace / "bad-calibration.json"
    bad_settings.write_text('{"unknown": 1}', encoding="utf-8")
    with pytest.raises(ValueError, match="unknown"):
        prepare_calibration(
            project_dir=str(project.relative_to(workspace)),
            station="rough",
            calibration_config_path=str(bad_settings.relative_to(workspace)),
            target_force_N=None,
            cpus=1,
            server_config=AbaqusServerConfig(),
        )


def test_candidate_materialization_changes_only_selected_station():
    config = DualBeltPolishingConfig(project_name="baseline")
    base = """*Heading
*Step, name=ContactApproach, nlgeom=YES
*Boundary, op=MOD
ACTUATOR_RP_ROUGH, 2, 2, 0.0
ACTUATOR_RP_FINE, 2, 2, 0.0
*End Step
"""
    result = _materialize_candidate(
        base,
        job_name="candidate",
        candidates={"rough": 0.1, "fine": 0.0},
        config=config,
    )
    assert "CALIBRATION_JOB=candidate" in result
    assert "ACTUATOR_RP_ROUGH, 2, 2, 0.0" not in result
    assert "ACTUATOR_RP_FINE, 2, 2, -0" in result


def test_prepare_rejects_station_and_cpu_before_filesystem_access(tmp_path):
    server_config = AbaqusServerConfig(workspace_dir=str(tmp_path), max_cpus=2)
    with pytest.raises(ValueError, match="station"):
        prepare_calibration(
            project_dir="missing",
            station="invalid",
            calibration_config_path=None,
            target_force_N=None,
            cpus=1,
            server_config=server_config,
        )
    with pytest.raises(ValueError, match="cpus"):
        prepare_calibration(
            project_dir="missing",
            station="rough",
            calibration_config_path=None,
            target_force_N=None,
            cpus=3,
            server_config=server_config,
        )


def test_solver_quality_evidence_reads_real_log_text(tmp_path):
    (tmp_path / "case.dat").write_text(
        "***WARNING: 480 elements are distorted\nZERO-VOLUME warning",
        encoding="utf-8",
    )
    (tmp_path / "case.msg").write_text("compressive buckling", encoding="utf-8")
    evidence = _solver_quality_evidence(tmp_path, "case")
    assert evidence == {
        "distorted_elements": 480,
        "zero_volume_warning": True,
        "contact_mesh_valid": False,
        "compressive_buckling": True,
    }
    assert _solver_quality_evidence(tmp_path, "missing")["contact_mesh_valid"]

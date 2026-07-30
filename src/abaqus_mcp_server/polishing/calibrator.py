"""Abaqus job orchestration for resumable contact-force calibration."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from abaqus_mcp_server.abaqus_cli import AbaqusCLI, AbaqusCLIError, reconcile_job_status
from abaqus_mcp_server.atomic_io import atomic_write_json, atomic_write_text
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.job_registry import JobRegistry
from abaqus_mcp_server.polishing.calibration import (
    CalibrationError,
    CalibrationPoint,
    ContactForceCalibrator,
)
from abaqus_mcp_server.polishing.calibration_state import (
    load_state,
    save_state,
    verify_resume_state,
)
from abaqus_mcp_server.polishing.manifests import sha256_value
from abaqus_mcp_server.polishing.quality_gates import (
    all_gates_pass,
    evaluate_quality_gates,
)
from abaqus_mcp_server.polishing.schema import DualBeltPolishingConfig
from abaqus_mcp_server.security import validate_path
from abaqus_mcp_server.temp_artifacts import TempArtifactSession


class CalibratorOrchestrationError(RuntimeError):
    pass


def _positive_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError(f"{field} must be a positive number")
    return float(value)


def prepare_calibration(
    *,
    project_dir: str,
    station: str,
    calibration_config_path: str | None,
    target_force_N: float | None,
    cpus: int,
    server_config: AbaqusServerConfig,
) -> dict[str, Any]:
    if station not in {"rough", "fine", "both"}:
        raise ValueError("station must be rough, fine, or both")
    if isinstance(cpus, bool) or not isinstance(cpus, int) or not 1 <= cpus <= server_config.max_cpus:
        raise ValueError(f"cpus must be an integer from 1 to {server_config.max_cpus}")
    workspace = server_config.resolve_workspace()
    project = validate_path(project_dir, workspace=workspace, must_exist=True)
    normalized_path = project / "config" / "normalized_config.json"
    manifest_path = project / "manifests" / "model_manifest.json"
    if not normalized_path.is_file() or not manifest_path.is_file():
        raise ValueError("project is missing normalized config or model manifest")
    config = DualBeltPolishingConfig.model_validate_json(
        normalized_path.read_text(encoding="utf-8")
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    settings: dict[str, Any] = {
        "calibration_variable": config.actuator.calibration_variable,
        "initial_step": 0.01,
        "max_jobs": config.solver.max_jobs,
        "max_failed_jobs": config.solver.max_failed_jobs,
        "timeout_sec": config.solver.timeout_sec,
        "maximum_force_N": 1000.0,
    }
    if calibration_config_path:
        calibration_path = validate_path(
            calibration_config_path, workspace=workspace, must_exist=True
        )
        loaded = json.loads(calibration_path.read_text(encoding="utf-8"))
        allowed = set(settings)
        unknown = set(loaded) - allowed
        if unknown:
            raise ValueError(
                "unknown calibration configuration fields: " + ", ".join(sorted(unknown))
            )
        settings.update(loaded)
    targets = {
        "rough": config.stations.rough.target_force_N,
        "fine": config.stations.fine.target_force_N,
    }
    if target_force_N is not None:
        if station == "both":
            raise ValueError("target_force_N is ambiguous when station='both'")
        targets[station] = _positive_number(target_force_N, "target_force_N")
    maximum_candidate = (
        config.actuator.max_offset_deg
        if settings["calibration_variable"] == "frame_zero_offset_deg"
        else config.actuator.max_displacement_mm
    )
    approval_payload = {
        "base_model_hash": manifest["model_hash"],
        "config_sha256": manifest["config_sha256"],
        "station": station,
        "targets_N": targets,
        "calibration_variable": settings["calibration_variable"],
        "initial_step": _positive_number(settings["initial_step"], "initial_step"),
        "maximum_candidate": maximum_candidate,
        "max_jobs": int(settings["max_jobs"]),
        "max_failed_jobs": int(settings["max_failed_jobs"]),
        "timeout_sec": int(settings["timeout_sec"]),
        "maximum_force_N": _positive_number(
            settings["maximum_force_N"], "maximum_force_N"
        ),
        "cpus": cpus,
    }
    return {
        "project": project,
        "config": config,
        "manifest": manifest,
        "settings": settings,
        "targets": targets,
        "approval_payload": approval_payload,
        "config_sha256": sha256_value(approval_payload),
    }


def calibration_preview_text(prepared: dict[str, Any]) -> str:
    payload = prepared["approval_payload"]
    return "\n".join(
        [
            "=== Contact Force Calibration Preview ===",
            f"project_dir: {prepared['project']}",
            f"station: {payload['station']}",
            f"targets_N: {payload['targets_N']}",
            f"variable: {payload['calibration_variable']}",
            f"initial_step: {payload['initial_step']}",
            f"maximum_candidate: {payload['maximum_candidate']}",
            f"max_jobs: {payload['max_jobs']}",
            f"max_failed_jobs: {payload['max_failed_jobs']}",
            f"timeout_sec: {payload['timeout_sec']}",
            f"cpus: {payload['cpus']}",
            f"base_model_hash: {payload['base_model_hash']}",
            f"config_sha256: {prepared['config_sha256']}",
            "Execution creates real Abaqus jobs, ODB files, and resumable state.",
            "Confirm with confirmed=true and the same approved_config_sha256.",
        ]
    )


def _materialize_candidate(
    base_text: str,
    *,
    job_name: str,
    candidates: dict[str, float],
    config: DualBeltPolishingConfig,
) -> str:
    lines = base_text.splitlines()
    output: list[str] = []
    in_approach = False
    actuator_pattern = re.compile(
        r"^(ACTUATOR_RP_(ROUGH|FINE)),\s*2,\s*2,\s*[-+0-9.eE]+$"
    )
    for line in lines:
        if line.upper().startswith("*HEADING"):
            output.append(line)
            output.append(f"** CALIBRATION_JOB={job_name}")
            continue
        if line.upper().startswith("*STEP, NAME=CONTACTAPPROACH"):
            in_approach = True
        elif in_approach and line.upper().startswith("*END STEP"):
            in_approach = False
        match = actuator_pattern.match(line.strip()) if in_approach else None
        if match:
            station = match.group(2).lower()
            candidate = float(candidates.get(station, 0.0))
            side = getattr(config.stations, station).side
            if config.actuator.calibration_variable == "frame_zero_offset_deg":
                lever = getattr(config.stations, station).center_distance_mm
                displacement = lever * __import__("math").sin(
                    __import__("math").radians(candidate)
                )
            else:
                displacement = candidate
            output.append(f"{match.group(1)}, 2, 2, {-side * displacement:.12g}")
        else:
            output.append(line)
    return "\n".join(output) + "\n"


def _solver_quality_evidence(directory: Path, job_name: str) -> dict[str, Any]:
    def read_log(suffix: str) -> str:
        path = directory / f"{job_name}.{suffix}"
        return (
            path.read_text(encoding="utf-8", errors="replace")
            if path.is_file()
            else ""
        )

    dat_text = read_log("dat")
    msg_text = read_log("msg")
    distorted_matches = re.findall(
        r"(\d+)\s+elements are distorted", dat_text, flags=re.IGNORECASE
    )
    distorted_elements = max(
        (int(value) for value in distorted_matches), default=0
    )
    zero_volume_warning = bool(
        re.search(r"zero[- ]volume", dat_text, flags=re.IGNORECASE)
    )
    return {
        "distorted_elements": distorted_elements,
        "zero_volume_warning": zero_volume_warning,
        "contact_mesh_valid": (
            distorted_elements == 0 and not zero_volume_warning
        ),
        "compressive_buckling": bool(
            re.search(r"buckl", dat_text + "\n" + msg_text, flags=re.IGNORECASE)
        ),
    }


async def _extract_metrics(
    *,
    odb_path: Path,
    station: str,
    server_config: AbaqusServerConfig,
) -> dict[str, Any]:
    worker = Path(__file__).with_name("workers") / "extract_contact_metrics.py"
    with TempArtifactSession(
        server_config.resolve_workspace(),
        prefix="polishing_metrics_",
        keep=server_config.keep_temp_artifacts,
    ) as session:
        payload_path = session.directory / "payload.json"
        result_path = session.directory / "result.json"
        side = -1.0 if station == "rough" else 1.0
        atomic_write_json(
            payload_path,
            {
                "odb_path": str(odb_path),
                "step": "CalibrationHold",
                "frame": -1,
                "station": station,
                "local_normal": [0.0, side, 0.0],
            },
            overwrite=False,
        )
        result = await AbaqusCLI(server_config).run_python_script(
            worker,
            args=[str(payload_path), str(result_path)],
            cwd=session.directory,
            timeout=server_config.script_timeout,
        )
        if result.returncode != 0 or not result_path.is_file():
            raise CalibratorOrchestrationError(
                "contact metrics worker failed: " + (result.stderr or result.stdout)[-2000:]
            )
        value = json.loads(result_path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise CalibratorOrchestrationError("metrics worker returned invalid JSON")
        return value


async def execute_calibration(
    prepared: dict[str, Any],
    *,
    approved_config_sha256: str,
    resume: bool,
    server_config: AbaqusServerConfig,
) -> dict[str, Any]:
    if approved_config_sha256 != prepared["config_sha256"]:
        raise CalibratorOrchestrationError(
            "approved_config_sha256 does not match current calibration inputs"
        )
    project: Path = prepared["project"]
    config: DualBeltPolishingConfig = prepared["config"]
    calibration_id = prepared["config_sha256"][:16]
    root = project / "calibration" / calibration_id
    cases_root = root / "cases"
    final_root = root / "final"
    logs_root = root / "logs"
    for directory in (cases_root, final_root, logs_root):
        directory.mkdir(parents=True, exist_ok=True)
    state_path = root / "state.json"
    existing = load_state(state_path)
    if existing:
        if not resume:
            raise CalibratorOrchestrationError(
                "calibration state exists; use resume=true or a different configuration"
            )
        verify_resume_state(
            existing,
            config_sha256=prepared["config_sha256"],
            base_model_hash=prepared["manifest"]["model_hash"],
        )
        state = existing
    else:
        state = {
            "schema_version": "1.0",
            "status": "VALIDATE_BASE_MODEL",
            "config_sha256": prepared["config_sha256"],
            "base_model_hash": prepared["manifest"]["model_hash"],
            "station": prepared["approval_payload"]["station"],
            "cases": {},
            "best_result": None,
            "last_error": None,
        }
        save_state(state_path, state)
    base_inp = project / "model" / f"{config.project_name}.inp"
    if not base_inp.is_file():
        raise CalibratorOrchestrationError("base project INP is missing")
    base_text = base_inp.read_text(encoding="utf-8")
    registry = JobRegistry(server_config.resolve_workspace())
    cli = AbaqusCLI(server_config)
    calibrated: dict[str, Any] = {}

    async def run_case(
        station: str, candidate: float, final: bool
    ) -> CalibrationPoint:
        case_payload = {
            "base_model_hash": prepared["manifest"]["model_hash"],
            "station": station,
            "candidate": round(float(candidate), 12),
            "calibration_variable": config.actuator.calibration_variable,
            "solver_settings": {
                "cpus": prepared["approval_payload"]["cpus"],
                "timeout_sec": prepared["approval_payload"]["timeout_sec"],
            },
            "final": final,
        }
        case_hash = sha256_value(case_payload)
        cached = state["cases"].get(case_hash)
        if cached and not final:
            metrics_path = root / cached["metrics_path"]
            odb_path = root / cached["odb_path"]
            if metrics_path.is_file() and odb_path.is_file():
                metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
                return CalibrationPoint(
                    candidate=candidate,
                    force_N=float(metrics["support_force_N"]),
                    contact_area_mm2=float(metrics["contact_area_mm2"]),
                    converged=True,
                    job_id=cached["job_id"],
                    metrics=metrics,
                )
        directory = (
            final_root / f"{station}_{case_hash[:12]}"
            if final
            else cases_root / f"{station}_{case_hash[:12]}"
        )
        directory.mkdir(parents=True, exist_ok=True)
        job_name = f"cal_{station}_{case_hash[:12]}"
        inp_path = directory / f"{job_name}.inp"
        candidates = {"rough": 0.0, "fine": 0.0}
        candidates[station] = float(candidate)
        atomic_write_text(
            inp_path,
            _materialize_candidate(
                base_text,
                job_name=job_name,
                candidates=candidates,
                config=config,
            ),
            overwrite=False,
        )
        state["status"] = "ITERATE" if not final else "FINAL_VERIFY"
        state["candidate"] = candidate
        save_state(state_path, state)
        try:
            process = await cli.run_job(
                inp_path,
                job_name=job_name,
                cpus=prepared["approval_payload"]["cpus"],
                cwd=directory,
                timeout=prepared["approval_payload"]["timeout_sec"],
            )
        except AbaqusCLIError as exc:
            state["last_error"] = str(exc)
            save_state(state_path, state)
            return CalibrationPoint(candidate, 0.0, 0.0, False)
        file_status = await cli.get_job_status(job_name, cwd=directory)
        status = reconcile_job_status(
            file_status,
            launcher_returncode=process.returncode,
            execution_mode="synchronous",
        )
        record = registry.new_record(
            job_name=job_name,
            input_file=inp_path,
            cpus=prepared["approval_payload"]["cpus"],
            execution_mode="synchronous",
            launcher_pid=None,
            initial_state=status,
            launcher_returncode=process.returncode,
        )
        registry.save(record)
        if status != "completed":
            state["last_error"] = f"{job_name}: status={status}"
            save_state(state_path, state)
            return CalibrationPoint(candidate, 0.0, 0.0, False, record.job_id)
        odb_path = directory / f"{job_name}.odb"
        metrics = await _extract_metrics(
            odb_path=odb_path,
            station=station,
            server_config=server_config,
        )
        metrics.update(_solver_quality_evidence(directory, job_name))
        metrics_path = directory / "metrics.json"
        atomic_write_json(metrics_path, metrics, overwrite=False)
        relative_metrics = metrics_path.relative_to(root).as_posix()
        relative_odb = odb_path.relative_to(root).as_posix()
        state["cases"][case_hash] = {
            "job_id": record.job_id,
            "candidate": candidate,
            "station": station,
            "metrics_path": relative_metrics,
            "odb_path": relative_odb,
            "final": final,
        }
        save_state(state_path, state)
        return CalibrationPoint(
            candidate=candidate,
            force_N=float(metrics["support_force_N"]),
            contact_area_mm2=float(metrics["contact_area_mm2"]),
            converged=True,
            job_id=record.job_id,
            metrics=metrics,
        )

    requested = (
        ("rough", "fine")
        if prepared["approval_payload"]["station"] == "both"
        else (prepared["approval_payload"]["station"],)
    )
    geometry_report = json.loads(
        (project / "reports" / "geometry_validation.json").read_text(
            encoding="utf-8"
        )
    )
    try:
        for station in requested:
            target = prepared["targets"][station]
            algorithm = ContactForceCalibrator(
                target_force_N=target,
                absolute_tolerance_N=config.validation.target_absolute_error_N,
                relative_tolerance_pct=config.validation.target_relative_error_pct,
                maximum_candidate=prepared["approval_payload"]["maximum_candidate"],
                maximum_force_N=prepared["approval_payload"]["maximum_force_N"],
                maximum_jobs=prepared["approval_payload"]["max_jobs"],
                maximum_failures=prepared["approval_payload"]["max_failed_jobs"],
                jump_force_N=config.validation.jump_force_N,
                jump_ratio=config.validation.jump_force_ratio,
            )
            result = await algorithm.calibrate(
                lambda candidate, final, selected=station: run_case(
                    selected, candidate, final
                ),
                initial_step=prepared["approval_payload"]["initial_step"],
            )
            metrics = result["metrics"]
            pretension_target = getattr(config.stations, station).pretension_force_N
            metrics["pretension_error_pct"] = (
                100.0
                * abs(float(metrics.get("pretension_actual_N", 0.0)) - pretension_target)
                / pretension_target
            )
            zero_metrics = next(
                (
                    point.metrics
                    for point in algorithm.points
                    if point.candidate == 0.0 and point.metrics
                ),
                {},
            )
            evidence = {
                **metrics,
                "input_valid": True,
                "true_cylinder": (
                    geometry_report["workpiece"]["max_radius_error_mm"] < 0.05
                    and geometry_report["workpiece"]["volume_error_pct"] < 0.5
                ),
                "belt_closed": bool(
                    geometry_report["stations"][station].get("closed_path")
                ),
                "mirror_valid": bool(geometry_report.get("mirror_valid")),
                "initial_penetration_mm": zero_metrics.get(
                    "max_penetration_mm", float("inf")
                ),
                "zero_volume_elements": geometry_report["workpiece"][
                    "zero_volume_elements"
                ],
                "lineage_stable": bool(
                    prepared["manifest"].get("belt_lineage_sha256", {}).get(station)
                ),
                "zero_force_N": zero_metrics.get("support_force_N", 0.0),
                "zero_contact_area_mm2": zero_metrics.get("contact_area_mm2", 0.0),
                "bracket_found": True,
                "monotonic": True,
                "jump_detected": False,
                "final_independent": result["final_independent"],
            }
            gates = evaluate_quality_gates(
                evidence,
                target_force_N=target,
                limits=config.validation.model_dump(),
            )
            result["quality_gates"] = [
                {
                    "gate": gate.gate,
                    "passed": gate.passed,
                    "message": gate.message,
                }
                for gate in gates
            ]
            result["converged"] = all_gates_pass(gates)
            calibrated[station] = result
            if not result["converged"]:
                raise CalibrationError(
                    "QUALITY_GATES_FAILED",
                    f"{station} independent job did not pass all G0-G7 gates",
                )
        if prepared["approval_payload"]["station"] == "both":
            raise CalibrationError(
                "COMBINED_VERIFICATION_REQUIRED",
                "rough and fine must pass a new combined independent verification job",
            )
    except (CalibrationError, CalibratorOrchestrationError) as exc:
        state["status"] = "FAILED"
        state["last_error"] = f"{getattr(exc, 'code', type(exc).__name__)}: {exc}"
        state["best_result"] = calibrated or None
        save_state(state_path, state)
        raise
    state["status"] = "CONVERGED"
    state["best_result"] = calibrated
    state["last_error"] = None
    save_state(state_path, state)
    atomic_write_json(root / "iterations.json", calibrated, overwrite=True)
    with (root / "iterations.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["station", "candidate", "force_N", "job_id", "converged"],
        )
        writer.writeheader()
        for station, result in calibrated.items():
            for point in result["points"]:
                writer.writerow({"station": station, **point})
    report = ["# Contact force calibration report", ""]
    for station, result in calibrated.items():
        report.extend(
            [
                f"## {station}",
                "",
                f"- Target: {prepared['targets'][station]:g} N",
                f"- Calibrated value: {result['candidate']:.12g}",
                f"- Support force: {result['force_N']:.6g} N",
                f"- Final job_id: {result['job_id']}",
                f"- Independent final rerun: {result['final_independent']}",
                f"- G0-G7: {'PASS' if result['converged'] else 'FAIL'}",
                "",
            ]
        )
    atomic_write_text(root / "calibration_report.md", "\n".join(report), overwrite=True)
    return {
        "status": "CONVERGED",
        "calibration_id": calibration_id,
        "calibration_dir": str(root),
        "stations": calibrated,
    }

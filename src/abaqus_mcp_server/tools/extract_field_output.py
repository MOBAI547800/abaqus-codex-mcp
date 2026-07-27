"""Extract field output through the fixed JSON-payload worker."""

from __future__ import annotations

from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.odb_runner import (
    OdbRunnerError,
    run_odb_operation,
    validate_odb_text,
)
from abaqus_mcp_server.security import validate_path
from abaqus_mcp_server.tool_annotations import WORKSPACE_WRITE


@mcp.tool(
    annotations=WORKSPACE_WRITE,
    name="extract_field_output",
    description=(
        "Extract scalar, vector, or tensor field data to CSV using a fixed "
        "internal ODB worker. Components and invariants are resolved separately; "
        "instance filtering is applied with getSubset(region=...)."
    ),
)
async def extract_field_output(
    odb_path: str,
    step: str,
    frame: int = -1,
    variable: str = "S",
    component: str | None = None,
    instance: str | None = None,
    output_csv: str | None = None,
    allow_overwrite: bool = False,
) -> str:
    cfg = AbaqusServerConfig()
    workspace = cfg.resolve_workspace()
    try:
        if isinstance(frame, bool) or not isinstance(frame, int):
            raise OdbRunnerError("frame must be an integer")
        payload = {
            "step": validate_odb_text(step, field="step"),
            "frame": frame,
            "variable": validate_odb_text(variable, field="variable"),
            "component": (
                validate_odb_text(component, field="component")
                if component is not None
                else None
            ),
            "instance": (
                validate_odb_text(instance, field="instance")
                if instance is not None
                else None
            ),
        }
        odb = validate_path(odb_path, workspace=workspace, must_exist=True)
        data = await run_odb_operation(
            "field",
            odb_path=odb,
            config=cfg,
            payload=payload,
            output_csv=output_csv,
            allow_overwrite=allow_overwrite,
        )
    except (OdbRunnerError, OSError, ValueError) as exc:
        return f"Error extracting field output: {str(exc)[:1000]}"

    lines = [
        "=== Field Output ===",
        f"ODB: {odb.relative_to(workspace).as_posix()}",
        f"Step: {data['step']}  Frame: {data['frame']}",
        f"Variable: {data['variable']}",
        f"Selection: {data['selection']} {data.get('component', '')}".rstrip(),
        f"Instance: {data['instance']}",
        f"Data points: {data['num_points']}",
        f"CSV: {data['csv_path']}",
        "Statistics:",
    ]
    for label, stats in data.get("statistics", {}).items():
        lines.append(
            f"  {label}: min={stats['min']:.6g}, max={stats['max']:.6g}, "
            f"avg={stats['avg']:.6g}"
        )
    return "\n".join(lines)

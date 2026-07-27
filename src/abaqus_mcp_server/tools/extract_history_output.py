"""Extract history output through the fixed JSON-payload worker."""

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
    name="extract_history_output",
    description=(
        "Extract Abaqus HistoryOutput time/value pairs to CSV through a fixed "
        "worker and JSON payload. Region matching is exact-first and rejects "
        "ambiguous fuzzy matches."
    ),
)
async def extract_history_output(
    odb_path: str,
    step: str,
    variable: str,
    region_keyword: str = "Assembly",
    output_csv: str | None = None,
    allow_overwrite: bool = False,
) -> str:
    cfg = AbaqusServerConfig()
    workspace = cfg.resolve_workspace()
    try:
        payload = {
            "step": validate_odb_text(step, field="step"),
            "variable": validate_odb_text(variable, field="variable"),
            "region_keyword": validate_odb_text(
                region_keyword, field="region_keyword"
            ),
        }
        odb = validate_path(odb_path, workspace=workspace, must_exist=True)
        data = await run_odb_operation(
            "history",
            odb_path=odb,
            config=cfg,
            payload=payload,
            output_csv=output_csv,
            allow_overwrite=allow_overwrite,
        )
    except (OdbRunnerError, OSError, ValueError) as exc:
        return f"Error extracting history output: {str(exc)[:1000]}"

    stats = data["statistics"]
    return "\n".join(
        [
            "=== History Output ===",
            f"ODB: {odb.relative_to(workspace).as_posix()}",
            f"Step: {data['step']}",
            f"Variable: {data['variable']}  Region: {data['region']}",
            f"Data points: {data['num_points']}",
            f"Min: {stats['min']:.6g}  Max: {stats['max']:.6g}  "
            f"Avg: {stats['avg']:.6g}  Final: {stats['final']:.6g}",
            f"CSV: {data['csv_path']}",
        ]
    )

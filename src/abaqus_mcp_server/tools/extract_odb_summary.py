"""Extract ODB metadata through the fixed JSON-payload worker."""

from __future__ import annotations

from abaqus_mcp_server.app import mcp
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.odb_runner import OdbRunnerError, run_odb_operation
from abaqus_mcp_server.security import validate_path
from abaqus_mcp_server.tool_annotations import WORKSPACE_WRITE


@mcp.tool(
    annotations=WORKSPACE_WRITE,
    name="extract_odb_summary",
    description=(
        "Extract ODB steps, frame counts, instances, fields, and history regions "
        "using a fixed internal worker plus a JSON payload. No user value is "
        "inserted into Python source."
    ),
)
async def extract_odb_summary(odb_path: str) -> str:
    cfg = AbaqusServerConfig()
    workspace = cfg.resolve_workspace()
    try:
        odb = validate_path(odb_path, workspace=workspace, must_exist=True)
        data = await run_odb_operation(
            "summary", odb_path=odb, config=cfg, payload={}
        )
    except (OdbRunnerError, OSError, ValueError) as exc:
        return f"Error extracting ODB summary: {str(exc)[:1000]}"

    lines = [
        f"=== ODB Summary: {odb.name} ===",
        f"Path: {odb.relative_to(workspace).as_posix()}",
        f"Steps: {', '.join(data.get('steps', [])) or '(none)'}",
        f"Instances: {', '.join(data.get('instances', [])) or '(none)'}",
        f"Field outputs: {', '.join(data.get('field_outputs', [])) or '(none)'}",
        f"History regions: {', '.join(data.get('history_regions', [])) or '(none)'}",
        "Frames:",
    ]
    for step, count in data.get("frames", {}).items():
        lines.append(f"  {step}: {count}")
    return "\n".join(lines)


def _make_summary_script(odb_path: object) -> str:
    """Deprecated compatibility wrapper; never interpolates *odb_path*."""
    del odb_path
    return (
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "odb_worker.py"
    ).read_text(encoding="utf-8")

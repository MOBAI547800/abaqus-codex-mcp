"""Run a static ODB worker with JSON data, never generated user code."""

from __future__ import annotations

import json
import logging
import re
import uuid
from pathlib import Path
from typing import Any

from abaqus_mcp_server.abaqus_cli import AbaqusCLI, AbaqusCLIError
from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.security import validate_path
from abaqus_mcp_server.temp_artifacts import TempArtifactSession, publish_file

logger = logging.getLogger(__name__)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class OdbRunnerError(ValueError):
    """Raised for invalid payloads or failed ODB workers."""


def validate_odb_text(value: str, *, field: str, allow_empty: bool = False) -> str:
    """Validate an ODB selector as data, allowing quotes but no controls."""
    if not isinstance(value, str):
        raise OdbRunnerError(f"{field} must be a string")
    if not allow_empty and not value:
        raise OdbRunnerError(f"{field} must not be empty")
    if len(value) > 256:
        raise OdbRunnerError(f"{field} must not exceed 256 characters")
    if _CONTROL_RE.search(value):
        raise OdbRunnerError(f"{field} contains a control character")
    return value


async def run_odb_operation(
    operation: str,
    *,
    odb_path: Path,
    config: AbaqusServerConfig,
    payload: dict[str, Any],
    output_csv: str | None = None,
    allow_overwrite: bool | None = None,
) -> dict[str, Any]:
    """Execute the package's fixed worker with a temporary JSON payload."""
    workspace = config.resolve_workspace()
    odb = validate_path(odb_path, workspace=workspace, must_exist=True)
    if odb.suffix.lower() != ".odb":
        raise OdbRunnerError("ODB path must have a .odb extension")
    if operation not in {"summary", "field", "history"}:
        raise OdbRunnerError(f"Unsupported ODB operation: {operation}")

    final_csv: Path | None = None
    if operation in {"field", "history"}:
        if output_csv:
            final_csv = validate_path(output_csv, workspace=workspace)
            if final_csv.suffix.lower() != ".csv":
                raise OdbRunnerError("output_csv must have a .csv extension")
            effective_overwrite = (
                config.allow_overwrite
                if allow_overwrite is None
                else allow_overwrite
            )
            if final_csv.exists() and not effective_overwrite:
                raise OdbRunnerError(
                    f"Output already exists: {final_csv.name}; "
                    "set allow_overwrite=True or choose another path"
                )
        else:
            selector = str(payload.get("variable", "output"))
            safe_selector = re.sub(r"[^A-Za-z0-9_-]+", "_", selector)[:40] or "output"
            final_csv = validate_path(
                f"results/{odb.stem}_{safe_selector}_{operation}_"
                f"{uuid.uuid4().hex[:8]}.csv",
                workspace=workspace,
            )

    with TempArtifactSession(
        workspace,
        prefix=f"odb_{operation}_",
        keep=bool(getattr(config, "keep_temp_artifacts", False)),
    ) as session:
        payload_path = session.create_path("payload.json")
        result_path = session.create_path("result.json")
        temp_csv = session.create_path("output.csv") if final_csv else None
        worker_path = Path(__file__).with_name("odb_worker.py").resolve()
        worker_payload = {
            **payload,
            "operation": operation,
            "odb_path": odb.as_posix(),
            "csv_path": temp_csv.as_posix() if temp_csv else None,
        }
        payload_path.write_text(
            json.dumps(worker_payload, ensure_ascii=False), encoding="utf-8"
        )
        cli = AbaqusCLI(config)
        try:
            result = await cli.run_python_script(
                worker_path,
                args=[str(payload_path), str(result_path)],
                cwd=session.directory,
                timeout=min(int(getattr(config, "script_timeout", 300)), 600),
            )
        except AbaqusCLIError as exc:
            raise OdbRunnerError(f"Abaqus ODB worker could not start: {exc}") from exc
        if not result_path.exists() or not result_path.read_text(
            encoding="utf-8", errors="replace"
        ).strip():
            detail = (result.stderr or result.stdout)[: config.max_output_chars]
            raise OdbRunnerError(
                f"ODB worker produced no result (exit code {result.returncode}): {detail}"
            )
        try:
            data = json.loads(result_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raw = result_path.read_text(
                encoding="utf-8", errors="replace"
            )[: config.max_output_chars]
            raise OdbRunnerError(f"ODB worker returned invalid JSON: {exc}; {raw}") from exc
        if not data.get("ok"):
            raise OdbRunnerError(str(data.get("message", "ODB worker failed"))[:1000])
        if result.returncode != 0:
            raise OdbRunnerError(
                f"ODB worker exited with code {result.returncode}: "
                f"{result.stderr[:config.max_output_chars]}"
            )
        if final_csv and temp_csv:
            overwrite = (
                bool(getattr(config, "allow_overwrite", False))
                if allow_overwrite is None
                else allow_overwrite
            )
            publish_file(temp_csv, final_csv, overwrite=overwrite)
            data["csv_path"] = final_csv.relative_to(workspace).as_posix()
        return data

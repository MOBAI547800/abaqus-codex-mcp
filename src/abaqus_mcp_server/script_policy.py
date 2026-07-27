"""Content-bound approval and conservative AST risk checks for user scripts."""

from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from abaqus_mcp_server.atomic_io import atomic_write_json
from abaqus_mcp_server.security import validate_path

HIGH_RISK_IMPORTS = {
    "subprocess",
    "socket",
    "ctypes",
    "winreg",
    "multiprocessing",
}
HIGH_RISK_CALLS = {
    "os.system",
    "os.popen",
    "eval",
    "exec",
    "compile",
    "__import__",
    "shutil.rmtree",
    "os.remove",
    "os.unlink",
    "os.rmdir",
}


class ScriptPolicyError(ValueError):
    """Raised when a script cannot pass the execution policy."""


@dataclass(frozen=True)
class ScriptInspection:
    """Immutable script content and risk summary."""

    path: Path
    relative_path: str
    size: int
    sha256: str
    risks: tuple[str, ...]


def inspect_script(
    path: Path, *, workspace: Path, max_bytes: int
) -> ScriptInspection:
    """Read, hash, parse, and scan one workspace-confined Python script."""
    resolved = validate_path(path, workspace=workspace, must_exist=True)
    if resolved.suffix.lower() != ".py":
        raise ScriptPolicyError("Script must have a .py extension")
    raw = resolved.read_bytes()
    if len(raw) > max_bytes:
        raise ScriptPolicyError(
            f"Script is {len(raw)} bytes; maximum allowed is {max_bytes}"
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ScriptPolicyError(f"Script is not valid UTF-8: {exc}") from exc
    try:
        tree = ast.parse(text, filename=resolved.name)
    except SyntaxError as exc:
        raise ScriptPolicyError(
            f"Script has invalid Python syntax at line {exc.lineno}: {exc.msg}"
        ) from exc
    risks = tuple(sorted(_scan_tree(tree)))
    return ScriptInspection(
        path=resolved,
        relative_path=resolved.relative_to(workspace.resolve()).as_posix(),
        size=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
        risks=risks,
    )


def _scan_tree(tree: ast.AST) -> set[str]:
    risks: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root in HIGH_RISK_IMPORTS:
                    risks.add(f"high-risk import: {root}")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".", 1)[0]
            if root in HIGH_RISK_IMPORTS:
                risks.add(f"high-risk import: {root}")
        elif isinstance(node, ast.Call):
            name = _call_name(node.func)
            if name in HIGH_RISK_CALLS or name.startswith("subprocess."):
                risks.add(f"high-risk call: {name}")
    return risks


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def record_generated_script(
    *,
    workspace: Path,
    relative_path: str,
    sha256: str,
    task: str,
    model_name: str,
) -> Path:
    """Atomically record generation metadata without granting execution trust."""
    state_dir = validate_path(".mcp_state/scripts", workspace=workspace)
    state_dir.mkdir(parents=True, exist_ok=True)
    manifest_name = hashlib.sha256(relative_path.encode("utf-8")).hexdigest() + ".json"
    manifest = state_dir / manifest_name
    atomic_write_json(
        manifest,
        {
            "relative_path": relative_path,
            "sha256": sha256,
            "generator": "generate_script",
            "task": task,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "model_name": model_name,
        },
    )
    return manifest

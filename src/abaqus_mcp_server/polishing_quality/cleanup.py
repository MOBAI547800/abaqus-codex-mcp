"""Conservative inventory, planning, and confirmed cleanup of polishing artifacts."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import shutil
import time
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from abaqus_mcp_server.atomic_io import atomic_write_json, atomic_write_text
from abaqus_mcp_server.polishing_quality.manifests import sha256_file, sha256_value

CATEGORIES = {"KEEP", "ARCHIVE_THEN_DELETE", "DELETE_REBUILDABLE", "MANUAL_REVIEW"}
HEAVY_EXTENSIONS = {".odb", ".sim", ".stt", ".mdl", ".res", ".prt"}
KNOWN_SCAN_NAMES = {
    "dual_belt_baseline_inp_v9",
    "dual_belt_quality_medium",
    "dual_belt_quality_fine",
    "dual_belt_quality_closure",
    "dual_belt_delivery_closure",
    "contact_resultant_reference_20260729_v3",
}


@dataclass(frozen=True)
class InventoryRecord:
    relative_path: str
    kind: str
    bytes: int
    modified_utc: float
    category: str
    reason: str
    sha256: str | None


def inventory_workspace(
    workspace: Path,
    *,
    recent_seconds: int = 7 * 24 * 60 * 60,
) -> list[InventoryRecord]:
    root = workspace.resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"workspace does not exist: {root}")
    now = time.time()
    records: list[InventoryRecord] = []
    for current, directory_names, file_names in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        directory_names[:] = sorted(directory_names)
        file_names.sort()
        for name in list(directory_names):
            path = current_path / name
            if path.is_symlink():
                records.append(
                    _record(path, root, "symlink", "MANUAL_REVIEW", "symlink is never followed")
                )
                directory_names.remove(name)
        if not directory_names and not file_names and current_path != root:
            records.append(
                _record(current_path, root, "directory", "DELETE_REBUILDABLE", "empty directory")
            )
        for name in file_names:
            path = current_path / name
            if path.is_symlink():
                records.append(
                    _record(path, root, "symlink", "MANUAL_REVIEW", "symlink is never followed")
                )
                continue
            category, reason = classify_path(path, root, now=now, recent_seconds=recent_seconds)
            records.append(_record(path, root, "file", category, reason))
    return records


def classify_path(
    path: Path,
    workspace: Path,
    *,
    now: float,
    recent_seconds: int,
) -> tuple[str, str]:
    relative = path.relative_to(workspace).as_posix()
    lower = relative.lower()
    suffix = path.suffix.lower()
    age = max(0.0, now - path.stat().st_mtime)
    if age < recent_seconds:
        return "MANUAL_REVIEW", "recently modified file"
    if any(
        token in lower
        for token in (
            "/archive/",
            "cleanup_inventory",
            "cleanup_plan",
            "cleanup_summary",
            "cleanup_receipt",
            "cleanup_deleted_files",
            "cleanup_archive_manifest",
        )
    ):
        return "KEEP", "cleanup evidence or existing archive"
    if suffix in {".md", ".json", ".csv", ".yaml", ".yml", ".toml", ".py", ".inp", ".cae"}:
        return "KEEP", "source, input, configuration, manifest, summary, or user data"
    if suffix == ".lck":
        return "DELETE_REBUILDABLE", "Abaqus lock file"
    if any(token in lower for token in ("failed", "superseded", "temporary", "temp_probe")):
        return "DELETE_REBUILDABLE", "explicit failed, superseded, or temporary artifact"
    if suffix in HEAVY_EXTENSIONS and any(
        token in lower
        for token in (
            "flexible",
            "contact_resultant_reference",
            "restart",
            "quality_medium",
            "quality_fine",
        )
    ):
        return "ARCHIVE_THEN_DELETE", "legacy flexible/contact/restart heavy evidence"
    if suffix in HEAVY_EXTENSIONS:
        return "MANUAL_REVIEW", "unrecognized Abaqus heavy artifact"
    return "MANUAL_REVIEW", "unrecognized file or missing manifest classification"


def create_cleanup_plan(
    workspace: Path,
    output_dir: Path,
    *,
    recent_seconds: int = 7 * 24 * 60 * 60,
) -> dict[str, Any]:
    root = workspace.resolve()
    output = output_dir.resolve()
    if output != root and root not in output.parents:
        raise ValueError("cleanup output directory must stay inside workspace")
    if output.exists():
        raise FileExistsError(f"cleanup output directory already exists: {output}")
    records = inventory_workspace(root, recent_seconds=recent_seconds)
    output.mkdir(parents=True, exist_ok=False)
    inventory_csv = _inventory_csv(records)
    atomic_write_text(output / "cleanup_inventory.csv", inventory_csv, overwrite=False)
    deletable = [
        record
        for record in records
        if record.category in {"ARCHIVE_THEN_DELETE", "DELETE_REBUILDABLE"}
    ]
    plan_core = {
        "schema_version": "1.0",
        "workspace": str(root),
        "created_utc": time.time(),
        "known_scan_names": {
            name: (root / name).exists() for name in sorted(KNOWN_SCAN_NAMES)
        },
        "current_bytes": sum(record.bytes for record in records if record.kind == "file"),
        "estimated_release_bytes": sum(record.bytes for record in deletable),
        "counts": {
            category: sum(record.category == category for record in records)
            for category in sorted(CATEGORIES)
        },
        "actions": [asdict(record) for record in deletable],
    }
    plan_sha = sha256_value(plan_core)
    plan = {**plan_core, "plan_sha256": plan_sha}
    atomic_write_json(output / "cleanup_plan.json", plan, overwrite=False)
    atomic_write_text(
        output / "cleanup_summary.md",
        _summary_markdown(plan),
        overwrite=False,
    )
    return {
        **plan,
        "plan_path": str(output / "cleanup_plan.json"),
        "inventory_path": str(output / "cleanup_inventory.csv"),
        "summary_path": str(output / "cleanup_summary.md"),
    }


def apply_cleanup_plan(plan_path: Path, *, confirm_sha: str) -> dict[str, Any]:
    plan_file = plan_path.resolve()
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    plan_core = {key: value for key, value in plan.items() if key != "plan_sha256"}
    actual_sha = sha256_value(plan_core)
    if actual_sha != plan.get("plan_sha256") or confirm_sha != actual_sha:
        raise ValueError("cleanup plan SHA-256 confirmation mismatch")
    workspace = Path(plan["workspace"]).resolve()
    if plan_file != workspace and workspace not in plan_file.parents:
        raise ValueError("cleanup plan is outside its declared workspace")
    actions = plan["actions"]
    archive_actions = [
        action for action in actions if action["category"] == "ARCHIVE_THEN_DELETE"
    ]
    delete_actions = [
        action for action in actions if action["category"] == "DELETE_REBUILDABLE"
    ]
    output = plan_file.parent
    archive_path = workspace / "archive" / "flexible_belt_legacy_20260730.zip"
    archive_manifest: dict[str, Any] = {"files": [], "archive_path": str(archive_path)}
    if archive_actions:
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        if archive_path.exists():
            raise FileExistsError(f"archive already exists: {archive_path}")
        temporary_archive = archive_path.with_suffix(".zip.staging")
        try:
            with zipfile.ZipFile(
                temporary_archive, "x", compression=zipfile.ZIP_DEFLATED, allowZip64=True
            ) as archive:
                for action in archive_actions:
                    source = _resolve_action(workspace, action)
                    if source.is_file():
                        archive.write(source, arcname=action["relative_path"])
                        archive_manifest["files"].append(
                            {
                                "relative_path": action["relative_path"],
                                "sha256": sha256_file(source),
                                "bytes": source.stat().st_size,
                            }
                        )
            os.replace(temporary_archive, archive_path)
        except Exception:
            temporary_archive.unlink(missing_ok=True)
            raise
        archive_manifest["archive_sha256"] = sha256_file(archive_path)
        atomic_write_json(output / "cleanup_archive_manifest.json", archive_manifest)

    deleted_rows: list[dict[str, Any]] = []
    before_free = shutil.disk_usage(workspace).free
    for action in [*archive_actions, *delete_actions]:
        target = _resolve_action(workspace, action)
        if not target.exists():
            continue
        if target.is_dir():
            target.rmdir()
        else:
            sha = sha256_file(target)
            target.unlink()
            deleted_rows.append(
                {
                    "relative_path": action["relative_path"],
                    "bytes": action["bytes"],
                    "sha256": sha,
                    "reason": action["reason"],
                }
            )
    after_free = shutil.disk_usage(workspace).free
    _write_rows(output / "cleanup_deleted_files.csv", deleted_rows)
    receipt = {
        "schema_version": "1.0",
        "plan_sha256": actual_sha,
        "archive": archive_manifest if archive_actions else None,
        "deleted_count": len(deleted_rows),
        "actual_released_bytes": max(0, after_free - before_free),
        "failed": [],
    }
    atomic_write_json(output / "cleanup_receipt.json", receipt)
    return receipt


def _resolve_action(workspace: Path, action: dict[str, Any]) -> Path:
    target = (workspace / action["relative_path"]).resolve()
    if target == workspace or workspace not in target.parents:
        raise ValueError(f"cleanup target escapes workspace: {target}")
    if target.is_symlink():
        raise ValueError(f"cleanup target became a symlink: {target}")
    stat = target.stat()
    size_changed = (
        action.get("kind") == "file"
        and int(stat.st_size) != int(action["bytes"])
    )
    if size_changed or abs(stat.st_mtime - action["modified_utc"]) > 1.0e-6:
        raise ValueError(f"cleanup target changed after planning: {target}")
    if target.is_file() and action.get("sha256") and sha256_file(target) != action["sha256"]:
        raise ValueError(f"cleanup target hash changed after planning: {target}")
    return target


def _record(
    path: Path, workspace: Path, kind: str, category: str, reason: str
) -> InventoryRecord:
    stat = path.lstat()
    digest = sha256_file(path) if kind == "file" else None
    return InventoryRecord(
        relative_path=path.relative_to(workspace).as_posix(),
        kind=kind,
        bytes=stat.st_size if kind == "file" else 0,
        modified_utc=stat.st_mtime,
        category=category,
        reason=reason,
        sha256=digest,
    )


def _inventory_csv(records: Iterable[InventoryRecord]) -> str:
    buffer = io.StringIO(newline="")
    fieldnames = list(InventoryRecord.__dataclass_fields__)
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(asdict(record) for record in records)
    return buffer.getvalue()


def _write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    buffer = io.StringIO(newline="")
    fieldnames = list(rows[0]) if rows else ["relative_path", "bytes", "sha256", "reason"]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    atomic_write_text(path, buffer.getvalue())


def _summary_markdown(plan: dict[str, Any]) -> str:
    return "\n".join(
        [
            "# 抛光仿真旧制品清理计划（dry-run）",
            "",
            f"- 当前占用：{plan['current_bytes']} bytes",
            f"- 预计释放：{plan['estimated_release_bytes']} bytes",
            f"- 计划 SHA-256：`{plan['plan_sha256']}`",
            "",
            "未提供与计划一致的 SHA-256 明确确认前，不执行删除。",
            "",
        ]
    )

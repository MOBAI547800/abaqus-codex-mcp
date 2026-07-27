"""Persistent job identity, location tracking, and compatibility discovery."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from abaqus_mcp_server.atomic_io import atomic_write_json
from abaqus_mcp_server.security import SecurityError, validate_filename, validate_path

_JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class JobRegistryError(ValueError):
    """Raised for invalid, corrupt, missing, or ambiguous job references."""


@dataclass
class JobRecord:
    job_id: str
    job_name: str
    input_file: str
    relative_directory: str
    cpus: int
    execution_mode: str
    submitted_at: str
    launcher_pid: int | None
    launcher_stdout: str
    launcher_stderr: str
    initial_state: str
    launcher_returncode: int | None = None
    last_error: str | None = None
    updated_at: str | None = None


class JobRegistry:
    """Atomic JSON registry rooted inside one Abaqus workspace."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()
        self.jobs_dir = validate_path(".mcp_state/jobs", workspace=self.workspace)
        self.logs_dir = validate_path(
            ".mcp_state/launch_logs", workspace=self.workspace
        )
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def new_record(
        self,
        *,
        job_id: str | None = None,
        job_name: str,
        input_file: Path,
        cpus: int,
        execution_mode: str,
        launcher_pid: int | None,
        initial_state: str,
        launcher_returncode: int | None = None,
        last_error: str | None = None,
    ) -> JobRecord:
        validate_filename(job_name)
        resolved_input = validate_path(
            input_file, workspace=self.workspace, must_exist=True
        )
        job_id = job_id or uuid.uuid4().hex
        if not _JOB_ID_RE.fullmatch(job_id):
            raise JobRegistryError("Unsafe job_id")
        directory = resolved_input.parent.relative_to(self.workspace).as_posix()
        stdout = f".mcp_state/launch_logs/{job_id}.stdout.log"
        stderr = f".mcp_state/launch_logs/{job_id}.stderr.log"
        return JobRecord(
            job_id=job_id,
            job_name=job_name,
            input_file=resolved_input.relative_to(self.workspace).as_posix(),
            relative_directory=directory if directory != "." else "",
            cpus=cpus,
            execution_mode=execution_mode,
            submitted_at=datetime.now(timezone.utc).isoformat(),
            launcher_pid=launcher_pid,
            launcher_stdout=stdout,
            launcher_stderr=stderr,
            initial_state=initial_state,
            launcher_returncode=launcher_returncode,
            last_error=last_error,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    def create_job_id(self) -> str:
        return uuid.uuid4().hex

    def log_paths(self, job_id: str) -> tuple[Path, Path]:
        if not _JOB_ID_RE.fullmatch(job_id):
            raise JobRegistryError("Unsafe job_id")
        return (
            self.logs_dir / f"{job_id}.stdout.log",
            self.logs_dir / f"{job_id}.stderr.log",
        )

    def save(self, record: JobRecord) -> Path:
        self._validate_record_paths(record)
        path = self.jobs_dir / f"{record.job_id}.json"
        atomic_write_json(path, asdict(record))
        return path

    def update(self, record: JobRecord, **changes: object) -> JobRecord:
        """Create and atomically persist an updated record with the same ID."""
        if "job_id" in changes and changes["job_id"] != record.job_id:
            raise JobRegistryError("Job updates cannot change job_id")
        updated = replace(
            record,
            **changes,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        self.save(updated)
        return updated

    def load(self, job_id: str) -> JobRecord:
        if not _JOB_ID_RE.fullmatch(job_id):
            raise JobRegistryError("job_id must be a 32-character lowercase hex ID")
        path = self.jobs_dir / f"{job_id}.json"
        if not path.exists():
            raise JobRegistryError(f"No registered job has job_id '{job_id}'")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            record = JobRecord(**raw)
            self._validate_record_paths(record)
            return record
        except (OSError, json.JSONDecodeError, TypeError, SecurityError) as exc:
            raise JobRegistryError(
                f"Job registry entry '{job_id}' is corrupt or unsafe: {exc}"
            ) from exc

    def records(self) -> tuple[list[JobRecord], list[str]]:
        records: list[JobRecord] = []
        warnings: list[str] = []
        for path in sorted(self.jobs_dir.glob("*.json")):
            try:
                records.append(self.load(path.stem))
            except JobRegistryError as exc:
                warnings.append(str(exc))
        return records, warnings

    def resolve(
        self,
        *,
        job_id: str | None,
        job_name: str | None,
        job_dir: str | None,
    ) -> tuple[str, Path, JobRecord | None, list[str]]:
        """Resolve a stable job reference using documented precedence."""
        if job_id:
            record = self.load(job_id)
            return (
                record.job_name,
                self._record_directory(record),
                record,
                [],
            )
        if not job_name:
            raise JobRegistryError("Provide job_id or job_name")
        validate_filename(job_name)
        if job_dir is not None:
            directory = validate_path(job_dir or ".", workspace=self.workspace)
            if not directory.is_dir():
                raise JobRegistryError(f"job_dir is not a directory: {job_dir}")
            return job_name, directory, None, []

        records, warnings = self.records()
        matches = [record for record in records if record.job_name == job_name]
        if len(matches) == 1:
            record = matches[0]
            return job_name, self._record_directory(record), record, warnings
        if len(matches) > 1:
            candidates = ", ".join(
                f"{record.job_id} ({record.relative_directory or '.'})"
                for record in matches[:10]
            )
            raise JobRegistryError(
                f"Job name '{job_name}' is ambiguous; use job_id or job_dir. "
                f"Candidates: {candidates}"
            )

        directories = self._discover(job_name)
        if len(directories) == 1:
            return job_name, directories[0], None, warnings
        if len(directories) > 1:
            candidates = ", ".join(
                directory.relative_to(self.workspace).as_posix() or "."
                for directory in directories[:10]
            )
            raise JobRegistryError(
                f"Job name '{job_name}' is ambiguous in workspace; provide job_dir. "
                f"Candidates: {candidates}"
            )
        raise JobRegistryError(
            f"Job '{job_name}' was not found in registry or workspace"
        )

    def _record_directory(self, record: JobRecord) -> Path:
        return validate_path(
            record.relative_directory or ".", workspace=self.workspace
        )

    def _validate_record_paths(self, record: JobRecord) -> None:
        if not _JOB_ID_RE.fullmatch(record.job_id):
            raise SecurityError("Unsafe job registry ID")
        validate_filename(record.job_name)
        validate_path(record.input_file, workspace=self.workspace)
        validate_path(record.relative_directory or ".", workspace=self.workspace)
        validate_path(record.launcher_stdout, workspace=self.workspace)
        validate_path(record.launcher_stderr, workspace=self.workspace)

    def _discover(self, job_name: str) -> list[Path]:
        extensions = (".sta", ".lck", ".msg", ".dat", ".log", ".inp")
        found: set[Path] = set()
        for extension in extensions:
            for path in self.workspace.rglob(f"{job_name}{extension}"):
                relative_parts = path.relative_to(self.workspace).parts
                if relative_parts and relative_parts[0] in {".mcp_tmp", ".mcp_state"}:
                    continue
                found.add(path.parent.resolve())
        return sorted(found)

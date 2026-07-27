"""Abaqus command-line interface abstraction.

All subprocess interaction with Abaqus goes through this module.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from abaqus_mcp_server.config import AbaqusServerConfig
from abaqus_mcp_server.constants import JOB_UNKNOWN

logger = logging.getLogger(__name__)


@dataclass
class AbaqusResult:
    """Result from an Abaqus subprocess call."""

    returncode: int
    stdout: str
    stderr: str
    elapsed: float  # seconds


@dataclass
class BackgroundSubmission:
    """Result of starting an Abaqus launcher without waiting for the solve."""

    pid: int
    returncode: int | None
    elapsed: float
    stdout_path: Path
    stderr_path: Path
    observed_state: str = "submitted"
    startup_message: str = ""
    startup_probe_seconds: float = 0.0


class AbaqusCLIError(Exception):
    """Raised when an Abaqus CLI operation fails."""


class AbaqusCLITimeoutError(AbaqusCLIError):
    """Raised when an Abaqus command exceeds its timeout."""


class AbaqusCLI:
    """Encapsulates all subprocess calls to Abaqus.

    Args:
        config: Server configuration (abaqus command path, timeouts, etc.).
    """

    def __init__(self, config: AbaqusServerConfig) -> None:
        self._config = config
        self._abaqus_cmd = config.resolve_abaqus_command()

    # ── Public API ───────────────────────────────────────────────────────────

    async def check_environment(self) -> AbaqusResult:
        """Run ``abaqus information=release`` to verify the installation."""
        return await self._run(["information=release"], timeout=30)

    async def run_python_script(
        self,
        script_path: Path,
        *,
        args: list[str] | None = None,
        cwd: Path | None = None,
        timeout: int | None = None,
    ) -> AbaqusResult:
        """Run a Python script with Abaqus's bundled Python.

        Equivalent to: ``abaqus python script.py``

        The Abaqus Python has ``odbAccess`` and other Abaqus-specific
        modules available.

        Args:
            script_path: Path to the Python script (must exist).
            cwd: Working directory for the subprocess.
            timeout: Seconds before the process is killed.
        """
        if not script_path.exists():
            raise AbaqusCLIError(f"Script not found: {script_path}")

        timeout = timeout or self._config.script_timeout
        return await self._run(
            ["python", str(script_path), *(args or [])],
            cwd=cwd,
            timeout=timeout,
        )

    async def run_cae_script(
        self,
        script_path: Path,
        *,
        args: list[str] | None = None,
        cwd: Path | None = None,
        timeout: int | None = None,
    ) -> AbaqusResult:
        """Run a fixed script inside the Abaqus/CAE kernel in noGUI mode."""
        if not script_path.exists():
            raise AbaqusCLIError(f"Script not found: {script_path}")
        timeout = timeout or self._config.script_timeout
        return await self._run(
            ["cae", f"noGUI={script_path}", "--", *(args or [])],
            cwd=cwd,
            timeout=timeout,
        )

    async def run_job(
        self,
        input_file: Path,
        *,
        job_name: str | None = None,
        cpus: int = 1,
        cwd: Path | None = None,
        timeout: int | None = None,
    ) -> AbaqusResult:
        """Run an Abaqus analysis synchronously in interactive mode.

        Equivalent to: ``abaqus job=<name> input=<file> cpus=<n> interactive``

        Args:
            input_file: Path to the ``.inp`` file.
            job_name: Job name (defaults to stem of *input_file*).
            cpus: Number of CPUs (clamped to config.max_cpus).
            cwd: Working directory.
            timeout: Seconds before the process is killed.
        """
        if not input_file.exists():
            raise AbaqusCLIError(f"Input file not found: {input_file}")

        name = job_name or input_file.stem
        cpus = _validate_cpus(cpus, self._config.max_cpus)
        timeout = timeout or self._config.job_timeout

        return await self._run(
            [
                f"job={name}",
                f"input={input_file.name}",
                f"cpus={cpus}",
                "interactive",
            ],
            cwd=cwd or input_file.parent,
            timeout=timeout,
        )

    async def submit_job_background(
        self,
        input_file: Path,
        *,
        stdout_path: Path,
        stderr_path: Path,
        job_name: str | None = None,
        cpus: int = 1,
        cwd: Path | None = None,
        startup_timeout: int | None = None,
    ) -> BackgroundSubmission:
        """Start an Abaqus background job and return after a short probe."""
        if not input_file.exists():
            raise AbaqusCLIError(f"Input file not found: {input_file}")
        name = job_name or input_file.stem
        cpus = _validate_cpus(cpus, self._config.max_cpus)
        probe = (
            self._config.background_startup_timeout
            if startup_timeout is None
            else startup_timeout
        )
        if isinstance(probe, bool) or not 1 <= probe <= 300:
            raise AbaqusCLIError("startup_timeout must be an integer from 1 to 300")
        command = _build_windows_command(
            self._abaqus_cmd,
            [
                f"job={name}",
                f"input={input_file.name}",
                f"cpus={cpus}",
                "background",
            ],
        )
        stdout_path.parent.mkdir(parents=True, exist_ok=True)
        stderr_path.parent.mkdir(parents=True, exist_ok=True)
        creationflags = _creation_flags()
        started = time.perf_counter()
        try:
            with stdout_path.open("ab", buffering=0) as stdout_file, stderr_path.open(
                "ab", buffering=0
            ) as stderr_file:
                process = subprocess.Popen(
                    command,
                    cwd=str(cwd or input_file.parent),
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    shell=False,
                    creationflags=creationflags,
                )
            observed_state, startup_message = await _probe_background_startup(
                process,
                job_name=name,
                job_directory=(cwd or input_file.parent),
                startup_timeout=float(probe),
            )
            return BackgroundSubmission(
                pid=process.pid,
                returncode=process.poll(),
                elapsed=time.perf_counter() - started,
                stdout_path=stdout_path,
                stderr_path=stderr_path,
                observed_state=observed_state,
                startup_message=startup_message,
                startup_probe_seconds=float(probe),
            )
        except OSError as exc:
            raise AbaqusCLIError(f"Could not start Abaqus background job: {exc}") from exc

    # Backward-compatible internal alias: this remains synchronous.
    submit_job = run_job

    async def get_job_status(self, job_name: str, *, cwd: Path) -> str:
        """Check the status of a job by reading its ``.sta`` and ``.lck`` files.

        Returns one of: ``completed``, ``running``, ``failed``, ``aborted``,
        ``submitted``, or ``unknown``.
        """
        sta_path = cwd / f"{job_name}.sta"
        lck_path = cwd / f"{job_name}.lck"

        if lck_path.exists():
            return "running"

        if not sta_path.exists():
            return JOB_UNKNOWN

        content = sta_path.read_text(encoding="utf-8", errors="replace")
        return _classify_sta_content(content)

    async def read_file(
        self, file_path: Path, tail_lines: int = 200
    ) -> str:
        """Read a text file, returning the last *tail_lines* lines."""
        if not file_path.exists():
            raise AbaqusCLIError(f"File not found: {file_path}")

        content = file_path.read_text(encoding="utf-8", errors="replace")
        lines = content.splitlines()
        if len(lines) <= tail_lines:
            return content
        return "\n".join(lines[-tail_lines:])

    async def clean_job(self, job_name: str, *, cwd: Path) -> list[Path]:
        """Delete intermediate files for a job.

        Returns a list of files that were deleted.
        """
        from abaqus_mcp_server.constants import CLEANABLE_EXTENSIONS

        deleted: list[Path] = []
        for ext in CLEANABLE_EXTENSIONS:
            f = cwd / f"{job_name}{ext}"
            if f.exists():
                f.unlink()
                deleted.append(f)
        return deleted

    # ── Private implementation ────────────────────────────────────────────────

    async def _run(
        self,
        abaqus_args: list[str],
        *,
        cwd: Path | None = None,
        timeout: int,
    ) -> AbaqusResult:
        """Execute an Abaqus command via subprocess.

        On Windows, wraps the call with ``cmd.exe /c "call abaqus.bat ..."``
        because Abaqus uses batch files.
        """
        if cwd is None:
            cwd = Path.cwd()

        cmd = _build_windows_command(self._abaqus_cmd, abaqus_args)
        logger.info("Running: %s (cwd=%s, timeout=%ds)", " ".join(cmd), cwd, timeout)

        t0 = time.perf_counter()
        proc: asyncio.subprocess.Process | None = None
        with tempfile.TemporaryDirectory(
            prefix="abaqus_mcp_process_", ignore_cleanup_errors=True
        ) as temp_dir:
            stdout_path = Path(temp_dir) / "stdout.txt"
            stderr_path = Path(temp_dir) / "stderr.txt"

            # Abaqus batch launchers may spawn descendants that inherit stdout
            # handles. Capturing with asyncio.PIPE can therefore wait forever for
            # EOF inside an MCP STDIO process even after cmd.exe exits. File-backed
            # capture isolates Abaqus output from the JSON-RPC transport.
            with stdout_path.open("wb") as stdout_file, stderr_path.open(
                "wb"
            ) as stderr_file:
                try:
                    proc = await asyncio.create_subprocess_exec(
                        *cmd,
                        cwd=str(cwd),
                        stdin=asyncio.subprocess.DEVNULL,
                        stdout=stdout_file,
                        stderr=stderr_file,
                        creationflags=_creation_flags(),
                    )
                    await asyncio.wait_for(proc.wait(), timeout=timeout)
                except asyncio.TimeoutError:
                    if proc is not None:
                        try:
                            await _terminate_process_tree(proc.pid)
                            await asyncio.wait_for(proc.wait(), timeout=5)
                        except Exception:
                            try:
                                proc.kill()
                            except ProcessLookupError:
                                pass
                    raise AbaqusCLITimeoutError(
                        f"Abaqus command timed out after {timeout}s: {' '.join(cmd)}"
                    )

            stdout_bytes = stdout_path.read_bytes()
            stderr_bytes = stderr_path.read_bytes()

        elapsed = time.perf_counter() - t0
        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace")

        result = AbaqusResult(
            returncode=(proc.returncode if proc is not None else -1) or 0,
            stdout=stdout,
            stderr=stderr,
            elapsed=elapsed,
        )

        logger.info(
            "Abaqus command finished: returncode=%d elapsed=%.1fs",
            result.returncode,
            result.elapsed,
        )
        if result.returncode != 0:
            logger.warning("Abaqus stderr: %s", result.stderr[:500])

        return result


# ── Private helpers ──────────────────────────────────────────────────────────

def _build_windows_command(abaqus_path: str, args: list[str]) -> list[str]:
    """Build a subprocess arg list that invokes abaqus.bat correctly on Windows.

    Batch files require ``cmd.exe /c "call ..."`` so that the batch file's
    ``endlocal`` doesn't destroy the environment mid-execution.
    """
    return ["cmd.exe", "/c", "call", abaqus_path, *args]


def _validate_cpus(cpus: int, maximum: int) -> int:
    if isinstance(cpus, bool) or not isinstance(cpus, int):
        raise AbaqusCLIError("cpus must be an integer")
    if not 1 <= cpus <= maximum:
        raise AbaqusCLIError(f"cpus must be between 1 and {maximum}")
    return cpus


def _creation_flags() -> int:
    if os.name != "nt":
        return 0
    return subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW


async def _terminate_process_tree(pid: int) -> None:
    """Terminate one owned process tree using fixed arguments."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        raise AbaqusCLIError("Invalid process ID for termination")
    if os.name == "nt":
        process = await asyncio.create_subprocess_exec(
            "taskkill.exe",
            "/PID",
            str(pid),
            "/T",
            "/F",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(process.wait(), timeout=15)
        return
    try:
        os.kill(pid, 15)
    except ProcessLookupError:
        return


def _classify_sta_content(content: str) -> str:
    """Inspect ``.sta`` content and classify job status."""
    if "THE ANALYSIS HAS COMPLETED SUCCESSFULLY" in content:
        return "completed"
    if "THE ANALYSIS HAS BEEN TERMINATED" in content:
        return "aborted"
    if "THE ANALYSIS HAS NOT BEEN COMPLETED" in content:
        return "failed"
    if content.strip():
        return "running"
    return JOB_UNKNOWN


def reconcile_job_status(
    file_status: str,
    *,
    launcher_returncode: int | None,
    execution_mode: str,
    initial_state: str | None = None,
) -> str:
    """Combine status-file evidence with launcher and registry evidence.

    Status files remain authoritative. A non-zero launcher exit only turns an
    otherwise unknown state into ``failed`` and therefore cannot overwrite a
    verified successful ``.sta`` marker.
    """
    if file_status in {"running", "completed", "aborted", "failed"}:
        return file_status
    if launcher_returncode not in (None, 0):
        return "failed"
    if initial_state:
        return initial_state
    if execution_mode == "background" and launcher_returncode == 0:
        return "submitted"
    return JOB_UNKNOWN


async def _probe_background_startup(
    process: subprocess.Popen[bytes],
    *,
    job_name: str,
    job_directory: Path,
    startup_timeout: float,
) -> tuple[str, str]:
    """Observe launcher startup without waiting for the complete solve."""
    probe_started = time.monotonic()
    deadline, stable_running_window = _startup_probe_limits(
        probe_started, startup_timeout
    )
    sta_path = job_directory / f"{job_name}.sta"
    lck_path = job_directory / f"{job_name}.lck"

    while True:
        returncode = process.poll()
        if returncode not in (None, 0):
            return "failed", f"Launcher exited with code {returncode}"

        if lck_path.exists():
            return "running", "Observed Abaqus lock file"

        if sta_path.exists():
            sta_status = _classify_sta_content(
                sta_path.read_text(encoding="utf-8", errors="replace")
            )
            if sta_status in {"failed", "aborted"}:
                return "failed", f"Observed Abaqus .sta status: {sta_status}"
            return (
                "running" if sta_status == "running" else "submitted",
                f"Observed Abaqus .sta status: {sta_status}",
            )

        now = time.monotonic()
        if returncode == 0:
            if _launcher_logs_indicate_failure(job_directory, job_name):
                return "failed", "Launcher exited and Abaqus logs contain fatal/error"
            return "submitted", "Launcher exited successfully after submission"
        if now >= deadline:
            return (
                "startup_timeout",
                "Startup confirmation timed out while launcher remained active",
            )
        if now - probe_started >= stable_running_window:
            return "submitted", "Launcher remained active through the stable window"
        await asyncio.sleep(min(0.05, max(0.0, deadline - now)))


def _startup_probe_limits(
    started_at: float, startup_timeout: float
) -> tuple[float, float]:
    """Return the configured hard deadline and the short stable-run window."""
    return started_at + startup_timeout, min(1.0, startup_timeout)


def _launcher_logs_indicate_failure(job_directory: Path, job_name: str) -> bool:
    """Conservatively detect explicit startup failures in small log tails."""
    for extension in (".msg", ".dat", ".log"):
        path = job_directory / f"{job_name}{extension}"
        if not path.exists():
            continue
        try:
            tail = path.read_bytes()[-64_000:].decode("utf-8", errors="replace")
        except OSError:
            continue
        lowered = tail.casefold()
        if any(
            marker in lowered
            for marker in ("fatal", "***error", "error:", "error in")
        ):
            return True
    return False

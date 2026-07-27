"""Unique, workspace-confined temporary artifacts and atomic publication."""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from pathlib import Path

from abaqus_mcp_server.security import SecurityError, validate_path

logger = logging.getLogger(__name__)


class TempArtifactSession:
    """Own one unique directory under ``<workspace>/.mcp_tmp``."""

    def __init__(
        self, workspace: Path, *, prefix: str, keep: bool = False
    ) -> None:
        self.workspace = workspace.resolve()
        self.root = validate_path(".mcp_tmp", workspace=self.workspace)
        self.root.mkdir(parents=True, exist_ok=True)
        self.directory = Path(
            tempfile.mkdtemp(prefix=prefix, dir=str(self.root))
        ).resolve()
        self.keep = keep
        self._created: set[Path] = set()

    def __enter__(self) -> "TempArtifactSession":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if not self.keep:
            self.cleanup()

    def create_path(self, name: str) -> Path:
        """Exclusively create and register a simple filename in this session."""
        if not name or Path(name).name != name:
            raise SecurityError("Temporary artifact name must be a simple filename")
        path = (self.directory / name).resolve()
        if path.parent != self.directory:
            raise SecurityError("Temporary artifact path escaped its session")
        with path.open("xb"):
            pass
        self._created.add(path)
        return path

    def cleanup(self) -> None:
        """Remove only this session directory after revalidating containment."""
        try:
            directory = self.directory.resolve()
            directory.relative_to(self.root.resolve())
            directory.relative_to(self.workspace)
            if directory == self.root or directory == self.workspace:
                raise SecurityError("Refusing to remove a non-session directory")
            shutil.rmtree(directory)
        except FileNotFoundError:
            return
        except Exception as exc:
            logger.warning("Could not clean temporary session %s: %s", self.directory, exc)


def publish_file(temp_path: Path, destination: Path, *, overwrite: bool) -> None:
    """Atomically publish a completed artifact without silent overwrite."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if overwrite:
        os.replace(temp_path, destination)
        return
    try:
        os.link(temp_path, destination)
    except FileExistsError:
        raise FileExistsError(
            f"Output already exists: {destination.name}; set allow_overwrite=True "
            "or choose another path"
        )
    except OSError:
        # Same-volume hard links are expected because both paths are in workspace.
        # If unavailable, exclusive creation still prevents overwrite, although
        # publication is no longer a single metadata operation.
        try:
            with destination.open("xb") as output, temp_path.open("rb") as source:
                shutil.copyfileobj(source, output)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
    temp_path.unlink(missing_ok=True)

"""Tests for configuration module."""

from __future__ import annotations

import os
from pathlib import Path

from abaqus_mcp_server.config import AbaqusServerConfig


class TestConfigDefaults:
    """Verify default configuration values."""

    def test_default_workspace(self):
        cfg = AbaqusServerConfig()
        assert cfg.workspace_dir == "./abaqus_work"

    def test_default_timeouts(self):
        cfg = AbaqusServerConfig()
        assert cfg.script_timeout == 300
        assert cfg.job_timeout == 3600

    def test_default_max_cpus(self):
        cfg = AbaqusServerConfig()
        assert cfg.max_cpus == 4

    def test_default_max_output_chars(self):
        cfg = AbaqusServerConfig()
        assert cfg.max_output_chars == 20000

    def test_allow_overwrite_defaults_false(self):
        cfg = AbaqusServerConfig()
        assert cfg.allow_overwrite is False

    def test_new_security_defaults_are_conservative(self):
        cfg = AbaqusServerConfig()
        assert cfg.allow_high_risk_scripts is False
        assert cfg.keep_temp_artifacts is False
        assert cfg.script_max_bytes == 2_000_000
        assert cfg.background_startup_timeout == 30


class TestConfigFromEnv:
    """Verify environment variable overrides."""

    def test_workspace_dir_from_env(self, monkeypatch):
        monkeypatch.setenv("ABAQUS_MCP_WORKSPACE_DIR", "/custom/workspace")
        cfg = AbaqusServerConfig()
        assert cfg.workspace_dir == "/custom/workspace"

    def test_job_timeout_from_env(self, monkeypatch):
        monkeypatch.setenv("ABAQUS_MCP_JOB_TIMEOUT", "7200")
        cfg = AbaqusServerConfig()
        assert cfg.job_timeout == 7200

    def test_max_cpus_from_env(self, monkeypatch):
        monkeypatch.setenv("ABAQUS_MCP_MAX_CPUS", "8")
        cfg = AbaqusServerConfig()
        assert cfg.max_cpus == 8

    def test_allow_overwrite_from_env(self, monkeypatch):
        monkeypatch.setenv("ABAQUS_MCP_ALLOW_OVERWRITE", "true")
        cfg = AbaqusServerConfig()
        assert cfg.allow_overwrite is True

    def test_script_policy_from_env(self, monkeypatch):
        monkeypatch.setenv("ABAQUS_MCP_ALLOW_HIGH_RISK_SCRIPTS", "true")
        monkeypatch.setenv("ABAQUS_MCP_SCRIPT_MAX_BYTES", "4096")
        monkeypatch.setenv("ABAQUS_MCP_KEEP_TEMP_ARTIFACTS", "true")
        monkeypatch.setenv("ABAQUS_MCP_BACKGROUND_STARTUP_TIMEOUT", "10")
        cfg = AbaqusServerConfig()
        assert cfg.allow_high_risk_scripts is True
        assert cfg.script_max_bytes == 4096
        assert cfg.keep_temp_artifacts is True
        assert cfg.background_startup_timeout == 10

    def test_abaqus_command_from_env(self, monkeypatch):
        monkeypatch.setenv("ABAQUS_MCP_ABAQUS_COMMAND", r"C:\custom\abaqus.bat")
        cfg = AbaqusServerConfig()
        assert cfg.abaqus_command == r"C:\custom\abaqus.bat"

    def test_unprefixed_abaqus_command_compatibility(self, monkeypatch):
        monkeypatch.delenv("ABAQUS_MCP_ABAQUS_COMMAND", raising=False)
        monkeypatch.setenv("ABAQUS_COMMAND", r"D:\SIMULIA\Commands\abaqus.bat")
        cfg = AbaqusServerConfig()
        assert cfg.abaqus_command == r"D:\SIMULIA\Commands\abaqus.bat"

    def test_prefixed_abaqus_command_takes_precedence(self, monkeypatch):
        monkeypatch.setenv("ABAQUS_COMMAND", r"D:\legacy\abaqus.bat")
        monkeypatch.setenv("ABAQUS_MCP_ABAQUS_COMMAND", r"D:\preferred\abaqus.bat")
        cfg = AbaqusServerConfig()
        assert cfg.abaqus_command == r"D:\preferred\abaqus.bat"


class TestConfigHelpers:
    """Verify derived configuration helpers."""

    def test_resolve_workspace_absolute(self):
        cfg = AbaqusServerConfig(workspace_dir=r"D:\abaqus_workspace")
        resolved = cfg.resolve_workspace()
        assert resolved == Path(r"D:\abaqus_workspace")

    def test_resolve_abaqus_command_returns_set_value(self):
        cfg = AbaqusServerConfig(abaqus_command="my_abaqus")
        assert cfg.resolve_abaqus_command() == "my_abaqus"

    def test_resolve_abaqus_command_autodetect(self):
        cfg = AbaqusServerConfig(abaqus_command="")
        cmd = cfg.resolve_abaqus_command()
        # Should return something truthy on this system (abaqus is installed)
        assert cmd

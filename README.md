# Abaqus Codex MCP

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![MCP](https://img.shields.io/badge/MCP-stdio-orange)](https://modelcontextprotocol.io/)

A secure local STDIO MCP server that lets OpenAI Codex automate Abaqus FEM
workflows: create model scripts, submit jobs, monitor solver logs, and extract
ODB results.

This project is a Codex-focused derivative of
[`MOBAI547800/abaqus-mcp-server`](https://github.com/MOBAI547800/abaqus-mcp-server).
See [UPSTREAM.md](UPSTREAM.md) for provenance and the maintained differences.

中文安装说明：[docs/CODEX_SETUP.zh-CN.md](docs/CODEX_SETUP.zh-CN.md)

## What makes this the Codex edition

- Codex-ready `config.toml` example and Windows installer.
- Server-level MCP instructions that teach Codex the safe Abaqus workflow.
- Read/write/destructive MCP annotations for Codex tool approval policies.
- Explicit confirmation gates for script execution, job submission, and cleanup.
- Reproducible protocol tests, including the parser fixtures missing upstream.
- Both `ABAQUS_COMMAND` and `ABAQUS_MCP_ABAQUS_COMMAND` are supported.
- Abaqus-specific project artifacts are excluded from the reusable server distribution.

## Requirements

- Windows 10 or 11
- Python 3.10+
- OpenAI Codex CLI, ChatGPT desktop app, or Codex IDE extension
- Abaqus (tested against an Abaqus 2025-style command layout)

Abaqus and its license are not bundled.

## Quick start on Windows

```powershell
git clone https://github.com/MOBAI547800/abaqus-codex-mcp.git
Set-Location abaqus-codex-mcp

powershell -ExecutionPolicy Bypass -File .\scripts\install-codex.ps1 `
  -AbaqusCommand "D:\SIMULIA\Commands\abaqus.bat" `
  -Workspace "D:\AbaqusCodexWorkspace"
```

Restart the ChatGPT desktop app or Codex extension after registration, then ask:

> Check the Abaqus environment and validate the workspace. Do not submit a job.

The installer creates `.venv`, installs the package, creates the workspace, and
registers the server with `codex mcp add`. If the Codex executable is unavailable,
it still completes the local install and prints the manual configuration path.

## Manual Codex configuration

Codex stores MCP configuration in `~/.codex/config.toml`. Replace the paths:

```toml
[mcp_servers.abaqus]
command = "D:\\path\\to\\abaqus-codex-mcp\\.venv\\Scripts\\python.exe"
args = ["-m", "abaqus_mcp_server.cli", "serve"]
cwd = "D:\\path\\to\\abaqus-codex-mcp"
startup_timeout_sec = 30
tool_timeout_sec = 7200
default_tools_approval_mode = "writes"
enabled = true

[mcp_servers.abaqus.env]
ABAQUS_COMMAND = "D:\\SIMULIA\\Commands\\abaqus.bat"
ABAQUS_MCP_WORKSPACE_DIR = "D:\\AbaqusCodexWorkspace"
ABAQUS_MCP_MAX_CPUS = "4"
ABAQUS_MCP_SCRIPT_TIMEOUT = "300"
ABAQUS_MCP_JOB_TIMEOUT = "3600"
ABAQUS_MCP_LOG_LEVEL = "WARNING"
```

The desktop app, Codex CLI, and IDE extension share this configuration on the
same Codex host.

## Tools

| Tool | Effect | Confirmation |
|---|---|---|
| `check_environment` | Read-only environment check | No |
| `validate_workspace` | Creates workspace folders | Codex write approval |
| `generate_script` | Writes an Abaqus Python script | Codex write approval |
| `run_script` | Executes an Abaqus Python script | `confirmed=true` |
| `submit_job` | Starts an Abaqus solve | `confirmed=true` |
| `job_status` | Reads `.sta` and `.lck` status | No |
| `read_job_logs` | Reads solver logs | No |
| `extract_odb_summary` | Runs Abaqus Python for ODB metadata | Codex write approval |
| `extract_field_output` | Writes field output CSV | Codex write approval |
| `extract_history_output` | Writes history output CSV | Codex write approval |
| `clean_job` | Deletes regenerable intermediates | `confirmed=true` |

All user-controlled paths are constrained to `ABAQUS_MCP_WORKSPACE_DIR`.
`clean_job` never deletes `.odb`, `.inp`, or `.cae`.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `ABAQUS_COMMAND` | auto-detect | Abaqus launcher path |
| `ABAQUS_MCP_ABAQUS_COMMAND` | auto-detect | Prefixed alias; takes precedence |
| `ABAQUS_MCP_WORKSPACE_DIR` | `./abaqus_work` | Sandboxed workspace |
| `ABAQUS_MCP_MAX_CPUS` | `4` | Maximum CPUs per job |
| `ABAQUS_MCP_SCRIPT_TIMEOUT` | `300` | Script timeout in seconds |
| `ABAQUS_MCP_JOB_TIMEOUT` | `3600` | Job timeout in seconds |
| `ABAQUS_MCP_MAX_OUTPUT_CHARS` | `20000` | Per-tool output limit |
| `ABAQUS_MCP_ALLOW_OVERWRITE` | `false` | Allow tool file overwrite |
| `ABAQUS_MCP_LOG_LEVEL` | `WARNING` | Server stderr log level |

## Development and verification

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest tests -v
.\.venv\Scripts\python.exe -m pytest tests --cov=abaqus_mcp_server --cov-report=term-missing
```

The default suite does not require Abaqus. A real local verification can be run
after installation through the safe `check_environment` tool.

## Security model

- No arbitrary shell command tool.
- Subprocess calls use explicit argument arrays and never `shell=True`.
- Paths are resolved and checked against the configured workspace.
- Output is truncated before returning it to the model.
- Execution and deletion require both Codex approval policy and server-side
  confirmation where applicable.
- Solver success is reported only from actual Abaqus output/status files.

## License

MIT. The original upstream copyright and license are preserved in [LICENSE](LICENSE).

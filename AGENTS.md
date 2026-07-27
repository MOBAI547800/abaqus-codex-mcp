# Repository guidance

## Scope

This repository implements a local STDIO MCP server for OpenAI Codex and Abaqus.
Keep Abaqus execution local and constrain every file operation to
`ABAQUS_MCP_WORKSPACE_DIR`.

## Required checks

Before submitting changes:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
```

For packaging or dependency changes, reinstall into a clean virtual environment
and run the MCP protocol tests in `tests/test_cli.py`.

## Safety rules

- Never add an arbitrary shell execution tool.
- Never use `shell=True`.
- Validate user-provided paths through `security.validate_path`.
- Mark tools accurately with MCP read/write/destructive annotations.
- Keep explicit `confirmed=true` gates for script execution, solve submission,
  and file deletion.
- Do not claim a live Abaqus result from mocked tests.

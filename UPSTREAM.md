# Upstream provenance

This project is derived from:

- Repository: `MOBAI547800/abaqus-mcp-server`
- Upstream branch: `main`
- Imported commit: `9145b2d1980fc02bd17bff3898de42d1cd1cbc9a`
- License: MIT

## Codex edition differences

- Reframed documentation and packaging for OpenAI Codex.
- Added Codex MCP configuration and Windows installation tooling.
- Added MCP server instructions and tool behavior annotations.
- Fixed the `ABAQUS_COMMAND` environment-variable compatibility gap.
- Added the missing confirmation gate to `run_script`.
- Added missing log parser fixtures so clean-clone tests are reproducible.
- Removed the unrelated `polishing_analysis/` project artifacts from the reusable
  server distribution.

Upstream changes should be reviewed and cherry-picked intentionally because the
Codex edition has additional safety metadata and deployment contracts.

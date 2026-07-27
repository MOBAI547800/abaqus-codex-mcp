[CmdletBinding()]
param(
    [string]$AbaqusCommand = "D:\SIMULIA\Commands\abaqus.bat",
    [string]$Workspace = "D:\AbaqusCodexWorkspace",
    [switch]$SkipTests,
    [switch]$SkipCodexRegistration
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$venvDir = Join-Path $projectRoot ".venv"
$pythonExe = Join-Path $venvDir "Scripts\python.exe"

if (-not (Test-Path -LiteralPath $AbaqusCommand)) {
    throw "Abaqus command not found: $AbaqusCommand"
}

if (-not (Test-Path -LiteralPath $pythonExe)) {
    python -m venv $venvDir
}

& $pythonExe -m pip install --upgrade pip
& $pythonExe -m pip install -e "$projectRoot[dev]"

$workspacePath = [System.IO.Path]::GetFullPath($Workspace)
New-Item -ItemType Directory -Path $workspacePath -Force | Out-Null

if (-not $SkipTests) {
    & $pythonExe -m pytest (Join-Path $projectRoot "tests") -q
}

if (-not $SkipCodexRegistration) {
    $codexCommand = Get-Command codex -ErrorAction SilentlyContinue
    if ($null -eq $codexCommand) {
        Write-Warning "Codex CLI not found. Add the server manually using .codex\config.toml.example."
    }
    else {
        $registrationArgs = @(
            "mcp", "add", "abaqus",
            "--env", "ABAQUS_COMMAND=$AbaqusCommand",
            "--env", "ABAQUS_MCP_WORKSPACE_DIR=$workspacePath",
            "--env", "ABAQUS_MCP_MAX_CPUS=4",
            "--env", "ABAQUS_MCP_SCRIPT_TIMEOUT=300",
            "--env", "ABAQUS_MCP_JOB_TIMEOUT=3600",
            "--env", "ABAQUS_MCP_ALLOW_HIGH_RISK_SCRIPTS=false",
            "--env", "ABAQUS_MCP_SCRIPT_MAX_BYTES=2000000",
            "--env", "ABAQUS_MCP_KEEP_TEMP_ARTIFACTS=false",
            "--env", "ABAQUS_MCP_BACKGROUND_STARTUP_TIMEOUT=30",
            "--",
            $pythonExe, "-m", "abaqus_mcp_server.cli", "serve"
        )

        try {
            & $codexCommand.Source @registrationArgs
            & $codexCommand.Source mcp list
        }
        catch {
            Write-Warning "Codex registration failed: $($_.Exception.Message)"
            Write-Warning "The Python server is installed. Register it in the desktop MCP settings or merge .codex\config.toml.example."
        }
    }
}

$env:ABAQUS_COMMAND = $AbaqusCommand
$env:ABAQUS_MCP_WORKSPACE_DIR = $workspacePath
& $pythonExe -c "from abaqus_mcp_server.config import AbaqusServerConfig; c=AbaqusServerConfig(); print('Abaqus command:', c.resolve_abaqus_command()); print('Workspace:', c.resolve_workspace())"

Write-Host "Abaqus Codex MCP local installation completed."

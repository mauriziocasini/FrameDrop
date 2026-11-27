#Requires -Version 5.1
<#
.SYNOPSIS
    FrameDrop bootstrap for Windows.

.DESCRIPTION
    Builds a self-contained runtime under .runtime\

    .runtime\python    Standalone CPython
    .runtime\uv        uv package manager
    .runtime\venv      Project virtual environment
    .runtime\ffmpeg    Static FFmpeg

    Components are managed by independent modules. Every PowerShell module in
    scripts\modules\tools is registered automatically and must expose an
    Install-Runtime<Name> function matching its filename.

    Re-running is safe and idempotent.
    Pass -Force to rebuild the runtime from scratch.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 -Force
#>

[CmdletBinding()]
param(
    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ModulesDir  = Join-Path $PSScriptRoot 'modules'
$PinsFile    = Join-Path $PSScriptRoot 'runtime.pins'

$Runtime     = Join-Path $ProjectRoot '.runtime'
$PyProject   = Join-Path $ProjectRoot 'pyproject.toml'

# ---------------------------------------------------------------------------
# Load shared functions
# ---------------------------------------------------------------------------
$CommonModule = Join-Path $ModulesDir 'common.ps1'

if (-not (Test-Path $CommonModule))
{
    throw "common module not found: $CommonModule"
}

. $CommonModule

Write-Host ''
Write-Host '========================================' -ForegroundColor Cyan
Write-Host '          FrameDrop Bootstrap' -ForegroundColor Cyan
Write-Host '========================================' -ForegroundColor Cyan
Write-Host ''

# ---------------------------------------------------------------------------
# Load runtime pins
# ---------------------------------------------------------------------------
if (-not (Test-Path $PinsFile))
{
    Stop-Bootstrap "runtime.pins not found: $PinsFile"
}

$Pins = @{}

Get-Content -LiteralPath $PinsFile | ForEach-Object {
    $Line = $_.Trim()

    if (-not $Line -or $Line.StartsWith('#'))
    {
        return
    }

    if ($Line -notmatch '^([^=]+)=(.*)$')
    {
        Stop-Bootstrap "invalid runtime.pins entry: $Line"
    }

    $Name  = $Matches[1].Trim()
    $Value = $Matches[2].Trim()

    if (-not $Name -or -not $Value)
    {
        Stop-Bootstrap "invalid runtime.pins entry: $Line"
    }

    $Pins[$Name] = $Value
}

# Required configuration entries.
$RequiredPins = @(
    'PYTHON_SERIES',
    'PYTHON_PBS_TAG',
    'UV_VERSION',
    'FFMPEG_RELEASE',
    'FFMPEG_WIN64',
    'FFMPEG_WINARM64',
    'RIFE_TAG'
)

foreach ($Pin in $RequiredPins)
{
    if (-not $Pins.ContainsKey($Pin))
    {
        Stop-Bootstrap "missing configuration in runtime.pins: $Pin"
    }
}

# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------
# Handle 32-bit PowerShell running on 64-bit Windows.
$HostArch = if ($env:PROCESSOR_ARCHITEW6432)
{
    $env:PROCESSOR_ARCHITEW6432
}
else
{
    $env:PROCESSOR_ARCHITECTURE
}

switch ($HostArch)
{
    'AMD64'
    {
        $PbsArch = 'x86_64'
    }
    'ARM64'
    {
        $PbsArch = 'aarch64'
    }
    default
    {
        Stop-Bootstrap "unsupported Windows architecture: $HostArch"
    }
}

$PbsTriple = "$PbsArch-pc-windows-msvc"

Write-Log "platform: Windows/$PbsArch"
Write-Log "Python build triple: $PbsTriple"

# ---------------------------------------------------------------------------
# Required system tools
# ---------------------------------------------------------------------------
$Tar = Get-Command tar.exe -CommandType Application -ErrorAction SilentlyContinue

if (-not $Tar)
{
    Stop-Bootstrap 'tar.exe not found (Windows 10 1803 or newer required)'
}

# ---------------------------------------------------------------------------
# Force rebuild
# ---------------------------------------------------------------------------
if ($Force -and (Test-Path $Runtime))
{
    Write-Warn "Force enabled: removing $Runtime"
    Remove-Item -LiteralPath $Runtime -Recurse -Force
}

# ---------------------------------------------------------------------------
# Runtime context
# ---------------------------------------------------------------------------
$Context = @{
    ProjectRoot = $ProjectRoot
    ModulesDir  = $ModulesDir
    Runtime     = $Runtime

    Pins        = $Pins
    Force       = $Force

    PbsArch     = $PbsArch
    PbsTriple   = $PbsTriple

    UA = @{
        'User-Agent' = 'FrameDrop-bootstrap'
    }

    PyDir       = Join-Path $Runtime 'python'
    PyExe       = Join-Path $Runtime 'python\python.exe'

    UvDir       = Join-Path $Runtime 'uv'
    UvExe       = Join-Path $Runtime 'uv\uv.exe'

    VenvDir     = Join-Path $Runtime 'venv'
    VenvPy      = Join-Path $Runtime 'venv\Scripts\python.exe'

    FfmpegDir   = Join-Path $Runtime 'ffmpeg'
    FfmpegExe   = $null

    RifeDir     = Join-Path $Runtime 'rife'
    RifeExe     = $null

    PyProject   = $PyProject

    Tmp         = $null
}

# ---------------------------------------------------------------------------
# Prepare runtime
# ---------------------------------------------------------------------------
New-RuntimeDirectory $Context

# Temporary staging directory.
$Context.Tmp = Join-Path $Runtime (
    '.stage.' + [IO.Path]::GetRandomFileName()
)

New-Item -ItemType Directory -Force -Path $Context.Tmp | Out-Null

# ---------------------------------------------------------------------------
# Load component modules
# ---------------------------------------------------------------------------
$ModuleFiles = @(
    'python.ps1',
    'uv.ps1',
    'environment.ps1',
    'dependencies.ps1'
)

foreach ($ModuleFile in $ModuleFiles)
{
    $ModulePath = Join-Path $ModulesDir $ModuleFile

    if (-not (Test-Path $ModulePath))
    {
        Stop-Bootstrap "required module not found: $ModulePath"
    }

    Write-Log "loading module: $ModuleFile"

    . $ModulePath
}

$ToolModulesDir = Join-Path $ModulesDir 'tools'
$ToolModules = @(Get-ChildItem -LiteralPath $ToolModulesDir -Filter '*.ps1' -File | Sort-Object Name)

if ($ToolModules.Count -eq 0)
{
    Stop-Bootstrap "no tool modules registered in: $ToolModulesDir"
}

foreach ($ToolModule in $ToolModules)
{
    $ModulePath = $ToolModule.FullName

    Write-Log "loading tool module: $($ToolModule.Name)"
    . $ModulePath
}

# ---------------------------------------------------------------------------
# UV configuration
# ---------------------------------------------------------------------------
# Keep everything inside .runtime.
$env:UV_PROJECT_ENVIRONMENT = $Context.VenvDir
$env:UV_CACHE_DIR = Join-Path $Runtime 'uv-cache'

# Never download or select another managed Python.
$env:UV_PYTHON_DOWNLOADS = 'never'
$env:UV_NO_MANAGED_PYTHON = '1'

# ---------------------------------------------------------------------------
# Bootstrap execution
# ---------------------------------------------------------------------------
try
{
    # 1. Python
    Write-Host ''
    Write-Host '--- Python --------------------------------' -ForegroundColor White

    $PythonBefore = Get-ExecutableVersion -Executable $Context.PyExe

    Install-RuntimePython $Context

    $PythonAfter = Get-ExecutableVersion -Executable $Context.PyExe

    if (-not $PythonAfter)
    {
        throw 'Python installation verification failed'
    }

    # Rebuild the venv if its base Python has changed.
    if ($PythonBefore -ne $PythonAfter -and (Test-Path $Context.VenvDir))
    {
        Write-Warn 'Python changed: rebuilding virtual environment'
        Remove-Item -LiteralPath $Context.VenvDir -Recurse -Force
    }

    # 2. uv
    Write-Host ''
    Write-Host '--- uv ------------------------------------' -ForegroundColor White

    Install-RuntimeUv $Context

    # 3. Virtual environment
    Write-Host ''
    Write-Host '--- Environment --------------------------' -ForegroundColor White

    Initialize-RuntimeEnvironment $Context

    # 4. Python dependencies
    Write-Host ''
    Write-Host '--- Dependencies -------------------------' -ForegroundColor White

    Update-RuntimeDependencies $Context

    # 5. Additional tools
    Write-Host ''
    Write-Host '--- Additional tools ---------------------' -ForegroundColor White

    foreach ($ToolModule in $ToolModules)
    {
        $ToolName = $ToolModule.BaseName
        $InstallFunction = "Install-Runtime$ToolName"

        if (-not (Get-Command -Name $InstallFunction -CommandType Function -ErrorAction SilentlyContinue))
        {
            throw "tool module '$($ToolModule.Name)' must define $InstallFunction"
        }

        Write-Host "--- $ToolName -------------------------------" -ForegroundColor White
        & $InstallFunction $Context
    }

    # 6. Manifest
    Write-Host ''
    Write-Host '--- Manifest -----------------------------' -ForegroundColor White

    Update-RuntimeManifest $Context

    Write-Host ''
    Write-Host '========================================' -ForegroundColor Green
    Write-Ok 'FrameDrop bootstrap completed successfully.'
    Write-Host '========================================' -ForegroundColor Green

    Write-Host ''
    Write-Host 'Runtime: .runtime' -ForegroundColor Gray
    Write-Host 'Launch:  scripts\run.ps1' -ForegroundColor Gray
    Write-Host ''
}
catch
{
    Write-Host ''
    Write-Host '========================================' -ForegroundColor Red
    Write-ErrorMessage 'FrameDrop bootstrap failed.'
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host '========================================' -ForegroundColor Red
    Write-Host ''

    exit 1
}
finally
{
    # Remove temporary extraction/download files.
    if ($Context.Tmp -and (Test-Path $Context.Tmp))
    {
        Remove-Item -LiteralPath $Context.Tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

exit 0
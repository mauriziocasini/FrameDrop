#Requires -Version 5.1
<#
.SYNOPSIS
    Launch FrameDrop using the encapsulated runtime under .runtime\

.DESCRIPTION
    Runs bootstrap automatically the first time if the venv is missing.
    Any extra arguments are forwarded to the application.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\run.ps1
#>
[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$AppArgs = @()
)

$ModulesDir  = Join-Path $PSScriptRoot 'modules'

# ---------------------------------------------------------------------------
# Load shared functions
# ---------------------------------------------------------------------------
$CommonModule = Join-Path $ModulesDir 'common.ps1'

if (-not (Test-Path $CommonModule))
{
    throw "common module not found: $CommonModule"
}

. $CommonModule

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ProjectName = Split-Path -Path $ProjectRoot -Leaf
$VenvPy      = Join-Path $ProjectRoot '.runtime\venv\Scripts\python.exe'

& (Join-Path $PSScriptRoot 'bootstrap.ps1')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Banner -Text $ProjectName

$srcPath = Join-Path $ProjectRoot 'src'
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$srcPath;$env:PYTHONPATH" } else { $srcPath }

$procArgs = @('-m', $ProjectName) + $AppArgs
$proc = Start-Process -FilePath $VenvPy -ArgumentList $procArgs -WindowStyle Hidden -PassThru
exit $proc.ExitCode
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

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPy      = Join-Path $ProjectRoot '.runtime\venv\Scripts\python.exe'

& (Join-Path $PSScriptRoot 'bootstrap.ps1')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ''
Write-Host '========================================' -ForegroundColor Cyan
Write-Host '          FrameDrop' -ForegroundColor Cyan
Write-Host '========================================' -ForegroundColor Cyan
Write-Host ''

$srcPath = Join-Path $ProjectRoot 'src'
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$srcPath;$env:PYTHONPATH" } else { $srcPath }

$procArgs = @('-m', 'FrameDrop') + $AppArgs
$proc = Start-Process -FilePath $VenvPy -ArgumentList $procArgs -WindowStyle Hidden -PassThru
exit $proc.ExitCode
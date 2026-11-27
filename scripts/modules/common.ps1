
#Requires -Version 5.1
<#
    FrameDrop runtime - shared functions

    Responsibilities:
    - Logging
    - Download management
    - Runtime directory management
    - Manifest generation
    - Shared error handling
#>

function Write-Log {
    param([Parameter(Mandatory)][string]$Message)
    Write-Host "> $Message" -ForegroundColor Cyan
}

function Write-Ok {
    param([Parameter(Mandatory)][string]$Message)
    Write-Host "OK $Message" -ForegroundColor Green
}

function Write-Warn {
    param([Parameter(Mandatory)][string]$Message)
    Write-Host "!  $Message" -ForegroundColor Yellow
}

function Write-ErrorMessage {
    param([Parameter(Mandatory)][string]$Message)
    Write-Host "X  $Message" -ForegroundColor Red
}

function Stop-Bootstrap {
    param([Parameter(Mandatory)][string]$Message)
    throw $Message
}

function New-RuntimeDirectory {
    param([Parameter(Mandatory)][hashtable]$Context)

    if (-not (Test-Path $Context.Runtime)) {
        New-Item -ItemType Directory -Force -Path $Context.Runtime |
            Out-Null
    }

    Write-Log "runtime directory: $($Context.Runtime)"
}

function Get-Download {
    param(
        [Parameter(Mandatory)][string]$Url,
        [Parameter(Mandatory)][string]$OutFile,
        [hashtable]$Headers = @{}
    )

    $Parent = Split-Path -Parent $OutFile

    if ($Parent -and -not (Test-Path $Parent)) {
        New-Item -ItemType Directory -Force -Path $Parent |
            Out-Null
    }

    Write-Log "downloading $(Split-Path -Leaf $OutFile)"

    try {
        Invoke-WebRequest `
            -Uri $Url `
            -OutFile $OutFile `
            -UseBasicParsing `
            -Headers $Headers `
            -ErrorAction Stop
    }
    catch {
        throw "download failed: $Url`n$($_.Exception.Message)"
    }

    if (-not (Test-Path $OutFile)) {
        throw "download failed: output file not found: $OutFile"
    }

    $File = Get-Item -LiteralPath $OutFile

    if ($File.Length -eq 0) {
        throw "download failed: empty file: $OutFile"
    }

    Write-Ok "download completed: $($File.Name)"
}

function Get-ExecutableVersion {
    param(
        [Parameter(Mandatory)][string]$Executable,
        [string[]]$Arguments = @('--version')
    )

    if (-not (Test-Path $Executable)) {
        return $null
    }

    try {
        $Output = & $Executable @Arguments 2>&1
        $ExitCode = $LASTEXITCODE

        if ($ExitCode -ne 0) {
            return $null
        }

        return (($Output | Select-Object -First 1).ToString())
    }
    catch {
        return $null
    }
}

function Update-RuntimeManifest {
    param([Parameter(Mandatory)][hashtable]$Context)

    Write-Log 'updating runtime manifest...'

    $PythonVersion = Get-ExecutableVersion `
        -Executable $Context.PyExe

    $UvVersion = Get-ExecutableVersion `
        -Executable $Context.UvExe

    $FfmpegVersion = $null

    if ($Context.FfmpegExe -and (Test-Path $Context.FfmpegExe)) {
        $FfmpegVersion = Get-ExecutableVersion `
            -Executable $Context.FfmpegExe `
            -Arguments @('-version')
    }

    $FfmpegInstalled = $Context.FfmpegExe -and (Test-Path $Context.FfmpegExe)
    $RifeInstalled = $Context.RifeExe -and (Test-Path $Context.RifeExe)

    $Manifest = [ordered]@{
        application = 'FrameDrop'
        updated_at = (Get-Date).ToString('o')

        python = [ordered]@{
            version = $PythonVersion
            pbs_tag = $Context.Pins['PYTHON_PBS_TAG']
            path = '.runtime/python'
        }

        uv = [ordered]@{
            version = $UvVersion
            pinned_version = $Context.Pins['UV_VERSION']
            path = '.runtime/uv/uv.exe'
        }

        environment = [ordered]@{
            path = '.runtime/venv'
            python = '.runtime/venv/Scripts/python.exe'
        }

        dependencies = [ordered]@{
            manager = 'uv'
            project = 'pyproject.toml'
            lockfile = (Test-Path (Join-Path $Context.ProjectRoot 'uv.lock'))
            status = 'ok'
        }

        tools = [ordered]@{
            ffmpeg = [ordered]@{
                status = if ($FfmpegInstalled) { 'installed' } else { 'not_installed' }
                version = $FfmpegVersion
                release = $Context.Pins['FFMPEG_RELEASE']
                path = if ($Context.FfmpegExe -and $Context.FfmpegExe.StartsWith($Context.Runtime, [StringComparison]::OrdinalIgnoreCase)) {
                    '.runtime/ffmpeg/bin/ffmpeg.exe'
                } else {
                    $Context.FfmpegExe
                }
            }

            rife = [ordered]@{
                status = if ($RifeInstalled) { 'installed' } else { 'not_installed' }
                version = $null
                release = $Context.Pins['RIFE_TAG']
                path = if ($Context.RifeExe -and $Context.RifeExe.StartsWith($Context.Runtime, [StringComparison]::OrdinalIgnoreCase)) {
                    '.runtime/rife/bin/rife-ncnn-vulkan.exe'
                } else {
                    $Context.RifeExe
                }
            }
        }
    }

    $ManifestPath = Join-Path $Context.Runtime 'manifest.json'

    $Manifest |
        ConvertTo-Json -Depth 8 |
        Set-Content -LiteralPath $ManifestPath -Encoding UTF8

    Write-Ok "manifest updated: $ManifestPath"
}

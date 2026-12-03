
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
        [Parameter(Mandatory)] [string]$Url,
        [Parameter(Mandatory)] [string]$OutFile
    )

    if (-not ([System.Management.Automation.PSTypeName]'System.Net.Http.HttpClient').Type) {
        Add-Type -AssemblyName System.Net.Http -ErrorAction SilentlyContinue *>$null
    }

    $destDir = Split-Path -Parent $OutFile
    if ($destDir -and -not (Test-Path -LiteralPath $destDir)) {
        New-Item -ItemType Directory -Force -Path $destDir | Out-Null
    }

    Write-Log "downloading: $Url"

    $barWidth  = 28
    $fillChar  = [char]0x2588  # █
    $emptyChar = [char]0x2591  # ░
    $sw        = [System.Diagnostics.Stopwatch]::StartNew()
    $http      = [System.Net.Http.HttpClient]::new()
    $resp      = $null

    try {
        $resp = $http.GetAsync($Url, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
        [void]$resp.EnsureSuccessStatusCode()

        $totalBytes = $resp.Content.Headers.ContentLength
        $inStream   = $resp.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
        $outStream  = [System.IO.File]::Create($OutFile)

        try {
            $buffer    = New-Object byte[] 65536
            $readTotal = 0L
            $lastPrint = -200L

            while (($read = $inStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                $outStream.Write($buffer, 0, $read)
                $readTotal += $read

                if (($sw.ElapsedMilliseconds - $lastPrint) -ge 120) {
                    $mbDone = '{0:N1}' -f ($readTotal / 1MB)
                    $speed  = if ($sw.Elapsed.TotalSeconds -gt 0) {
                        '{0:N1} MB/s' -f (($readTotal / 1MB) / $sw.Elapsed.TotalSeconds)
                    } else { '0.0 MB/s' }

                    if ($totalBytes -and $totalBytes -gt 0) {
                        $ratio   = [math]::Min(1.0, $readTotal / $totalBytes)
                        $filled  = [int][math]::Round($ratio * $barWidth)
                        $empty   = $barWidth - $filled
                        $bar     = ($fillChar.ToString() * $filled) + ($emptyChar.ToString() * $empty)
                        $pct     = '{0,5:N1}%' -f ($ratio * 100)
                        $mbTotal = '{0:N1}' -f ($totalBytes / 1MB)
                        Write-Host "`r  [$bar] $pct  $mbDone/$mbTotal MB  ($speed)   " -NoNewline
                    }
                    else {
                        $pos = [int](($sw.ElapsedMilliseconds / 120) % $barWidth)
                        $bar = ($emptyChar.ToString() * $pos) + ($fillChar.ToString() * 3) + ($emptyChar.ToString() * [math]::Max(0, $barWidth - $pos - 3))
                        Write-Host "`r  [$bar]  $mbDone MB  ($speed)   " -NoNewline
                    }

                    $lastPrint = $sw.ElapsedMilliseconds
                }
            }

            if ($totalBytes -and $totalBytes -gt 0) {
                $fullBar = $fillChar.ToString() * $barWidth
                $mbTotal = '{0:N1}' -f ($totalBytes / 1MB)
                Write-Host "`r  [$fullBar] 100.0%  $mbTotal/$mbTotal MB              " -NoNewline
            }
        }
        finally {
            $outStream.Dispose()
            $inStream.Dispose()
        }
    }
    finally {
        if ($resp) { $resp.Dispose() }
        $http.Dispose()
    }

    $sw.Stop()
    $finalMb = '{0:N2}' -f ((Get-Item -LiteralPath $OutFile).Length / 1MB)
    $sec     = '{0:N1}' -f $sw.Elapsed.TotalSeconds
    Write-Host ''
    Write-Ok "saved $OutFile ($finalMb MB in ${sec}s)"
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

function Write-Banner {
    param([string]$Text, [int]$Width = 60, [ConsoleColor]$Color = 'Cyan')
    $centered = $Text.PadLeft([math]::Floor(($Width + $Text.Length) / 2))
    Write-Host ''
    Write-Host ('=' * $Width) -ForegroundColor $Color
    Write-Host $centered -ForegroundColor $Color
    Write-Host ('=' * $Width) -ForegroundColor $Color
    Write-Host ''
}

function Write-Title {
    param([string]$Text, [int]$Width = 60, [ConsoleColor]$Color = 'White')
    Write-Host ''

    $fillChar  = '-'
    $totalPad = [Math]::Max(0, $width - $Text.Length - 3)  # 5 accounts for the "--- " prefix and space after the name
    $bothSides = "> $Text " + ($fillChar.ToString() * $totalPad)
    Write-Host $bothSides -ForegroundColor White
}

function Write-SubTitle {
    param([string]$Text, [int]$Width = 60, [ConsoleColor]$Color = 'White')

    $fillChar  = '.'
    $totalPad = [Math]::Max(0, $width - $Text.Length - 4)  # 5 accounts for the "--- " prefix and space after the name
    $bothSides = " > $Text " + ($fillChar.ToString() * $totalPad)
    Write-Host $bothSides -ForegroundColor White
}
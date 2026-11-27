function Find-RuntimeFfmpeg {
    param([hashtable]$Context)

    $FfExe = Join-Path $Context.FfmpegDir 'bin\ffmpeg.exe'

    if (Test-Path -LiteralPath $FfExe -PathType Leaf) {
        return $FfExe
    }

    $SystemFfmpeg = Get-Command -Name 'ffmpeg.exe' -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1

    if ($SystemFfmpeg -and $SystemFfmpeg.Source) {
        return $SystemFfmpeg.Source
    }

    return $null
}


function Install-RuntimeFfmpeg {
    param([hashtable]$Context)

    $FfmpegDir = $Context.FfmpegDir
    $FfExe = Join-Path $FfmpegDir 'bin\ffmpeg.exe'
    $Pins = $Context.Pins

    $ExistingExe = Find-RuntimeFfmpeg -Context $Context

    if ($ExistingExe) {
        $Version = (& $ExistingExe -version 2>&1 | Select-Object -First 1).ToString()
        $SourceLabel = if ($ExistingExe -eq $FfExe) {
            "ffmpeg already present: $Version"
        }
        else {
            "ffmpeg found in system PATH: $Version"
        }

        Write-Ok $SourceLabel
        $Context.FfmpegExe = $ExistingExe
        return
    }

    # Download static build.
    $Release = $Pins['FFMPEG_RELEASE']

    $FfAsset = if ($Context.PbsArch -eq 'x86_64') {
        $Pins['FFMPEG_WIN64']
    }
    else {
        $Pins['FFMPEG_WINARM64']
    }

    if (-not $Release -or -not $FfAsset) {
        throw 'FFmpeg release configuration missing from runtime.pins'
    }

    Write-Log "downloading ffmpeg release $Release..."

    $Url = "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/$Release/$FfAsset"
    $Archive = Join-Path $Context.Tmp 'ffmpeg.zip'

    Get-Download $Url $Archive

    Write-Log 'extracting ffmpeg...'

    $ExtractDir = Join-Path $Context.Tmp 'ffx'
    Expand-Archive -LiteralPath $Archive -DestinationPath $ExtractDir -Force

    $Found = Get-ChildItem -Path $ExtractDir -Recurse -Filter 'ffmpeg.exe' -File | Select-Object -First 1

    if (-not $Found) {
        throw 'unexpected FFmpeg archive layout'
    }

    # Install all binaries and supporting files from the same directory.
    if (Test-Path $FfmpegDir) {
        Remove-Item -Recurse -Force $FfmpegDir
    }

    $FfmpegBin = Join-Path $FfmpegDir 'bin'

    New-Item -ItemType Directory -Force -Path $FfmpegBin | Out-Null

    Get-ChildItem -LiteralPath $Found.Directory.FullName -Force | Copy-Item -Destination $FfmpegBin -Recurse -Force

    if (-not (Test-Path $FfExe)) {
        throw 'FFmpeg installation failed: ffmpeg.exe not found'
    }

    Write-Ok "ffmpeg installed: $FfExe"

    $OutputLines = & $FfExe -version 2>&1

    if ($LASTEXITCODE -ne 0) {
        throw "FFmpeg installation verification failed (exit code: $LASTEXITCODE)"
    }

    $Version = ($OutputLines | Select-Object -First 1).ToString()

    Write-Ok "ffmpeg installed: $Version"

    $Context.FfmpegExe = $FfExe
}
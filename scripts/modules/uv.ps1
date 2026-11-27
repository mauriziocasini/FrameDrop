function Install-RuntimeUv {
    param([hashtable]$Context)

    $UvExe = $Context.UvExe
    $UvDir = $Context.UvDir
    $UvVersion = $Context.Pins['UV_VERSION']

    Write-Log 'checking runtime uv...'
    $CurrentVersion = Get-ExecutableVersion -Executable $UvExe

    if ($CurrentVersion -and $CurrentVersion -match [regex]::Escape($UvVersion)) {
        Write-Ok "uv already present: $CurrentVersion"
        return
    }

    if (Test-Path $UvDir) {
        if ($CurrentVersion) {
            Write-Warn "uv version mismatch: $CurrentVersion (expected $UvVersion)"
        }
        else {
            Write-Warn 'uv is missing or not working; installing the pinned version'
        }

        Remove-Item -Recurse -Force $UvDir
    }

    Write-Log "downloading uv $UvVersion..."

    $UvAsset = if ($Context.PbsArch -eq 'x86_64') {
        'uv-x86_64-pc-windows-msvc.zip'
    }
    else {
        'uv-aarch64-pc-windows-msvc.zip'
    }

    $UvUrl = "https://github.com/astral-sh/uv/releases/download/$UvVersion/$UvAsset"
    $Archive = Join-Path $Context.Tmp 'uv.zip'

    Get-Download $UvUrl $Archive

    Write-Log 'extracting uv...'

    $ExtractDir = Join-Path $Context.Tmp 'uvx'
    Expand-Archive -LiteralPath $Archive -DestinationPath $ExtractDir -Force

    $Found = Get-ChildItem -Path $ExtractDir -Recurse -Filter 'uv.exe' -File |
        Select-Object -First 1

    if (-not $Found) {
        throw 'unexpected uv archive layout'
    }

    New-Item -ItemType Directory -Force -Path $UvDir | Out-Null

    Copy-Item -LiteralPath $Found.FullName -Destination $UvExe -Force

    if (-not (Test-Path $UvExe)) {
        throw 'uv installation failed: uv.exe not found'
    }

    $InstalledVersion = (& $UvExe --version 2>&1).ToString()

    if ($LASTEXITCODE -ne 0 -or $InstalledVersion -notmatch [regex]::Escape($UvVersion)) {
        throw "uv version verification failed: $InstalledVersion"
    }

    Write-Ok "uv installed: $InstalledVersion"
}
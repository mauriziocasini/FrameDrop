function Install-RuntimePython {
    param([hashtable]$Context)

    $PyExe = $Context.PyExe
    $PyDir = $Context.PyDir
    $Pins  = $Context.Pins

    $PySeries = $Pins['PYTHON_SERIES']
    $PbsTag   = $Pins['PYTHON_PBS_TAG']
    $PbsTriple = "$($Context.PbsArch)-pc-windows-msvc"

    Write-Log 'checking runtime Python...'
    $CurrentVersion = Get-ExecutableVersion -Executable $PyExe

    if ($CurrentVersion -and $CurrentVersion -match [regex]::Escape($PySeries)) {
        Write-Ok "python already present: $CurrentVersion"
        return
    }

    if (Test-Path $PyDir) {
        if ($CurrentVersion) {
            Write-Warn "Python version mismatch: $CurrentVersion (expected $PySeries)"
        }
        else {
            Write-Warn 'Python is missing or not working; installing the pinned runtime'
        }

        Remove-Item -Recurse -Force $PyDir
    }

    Write-Log "resolving python-build-standalone $PbsTag..."

    $Api = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/tags/$PbsTag"

    try {
        $Release = Invoke-RestMethod -Uri $Api -Headers $Context.UA
    }
    catch {
        throw "could not query python-build-standalone release: $Api"
    }

    # Exclude stripped builds.
    $Asset = $Release.assets |
        Where-Object {
            $_.name -like "cpython-$PySeries.*" -and
            $_.name -like "*$PbsTriple*" -and
            $_.name -like '*install_only.tar.gz'
        } |
        Select-Object -First 1

    if (-not $Asset) {
        throw "could not find CPython $PySeries for $PbsTriple"
    }

    $Archive = Join-Path $Context.Tmp 'python.tar.gz'
    Get-Download $Asset.browser_download_url $Archive

    Write-Log 'extracting Python...'

    $ExtractDir = Join-Path $Context.Tmp 'pyx'
    New-Item -ItemType Directory -Force -Path $ExtractDir | Out-Null

    & tar.exe -xzf $Archive -C $ExtractDir

    if ($LASTEXITCODE -ne 0) {
        throw 'failed to extract Python archive'
    }

    # Prefer the expected top-level python directory.
    $Extracted = Join-Path $ExtractDir 'python'

    if (-not (Test-Path (Join-Path $Extracted 'python.exe'))) {
        $Found = Get-ChildItem -Path $ExtractDir -Recurse -Filter 'python.exe' -File |
            Where-Object {
                $_.Directory.Name -eq 'python' -or
                $_.Directory.Parent.FullName -eq $ExtractDir
            } |
            Select-Object -First 1

        if (-not $Found) {
            throw 'unexpected Python archive layout'
        }

        $Extracted = $Found.Directory.FullName
    }

    if (Test-Path $PyDir) {
        Remove-Item -Recurse -Force $PyDir
    }

    Move-Item -LiteralPath $Extracted -Destination $PyDir

    if (-not (Test-Path $PyExe)) {
        throw 'Python installation failed: python.exe not found'
    }

    Write-Ok "python installed: $(& $PyExe --version)"
}
function Initialize-RuntimeEnvironment {
    param([hashtable]$Context)

    $VenvPy = $Context.VenvPy

    Write-Log 'checking virtual environment...'
    $EnvironmentVersion = Get-ExecutableVersion `
        -Executable $VenvPy `
        -Arguments @('-c', 'import sys; print(sys.version)')

    if ($EnvironmentVersion -and $EnvironmentVersion -match [regex]::Escape($Context.Pins['PYTHON_SERIES'])) {
        Write-Ok "virtual environment already present: Python $($EnvironmentVersion.Split(' ')[0])"
        return
    }

    if (Test-Path $Context.VenvDir) {
        Write-Warn 'virtual environment is missing, invalid, or uses the wrong Python; recreating it'
        Remove-Item -LiteralPath $Context.VenvDir -Recurse -Force
    }

    Write-Log 'creating virtual environment...'

    $env:UV_PROJECT_ENVIRONMENT = $Context.VenvDir
    $env:UV_PYTHON_DOWNLOADS = 'never'
    $env:UV_NO_MANAGED_PYTHON = '1'
    $env:UV_CACHE_DIR = Join-Path $Context.Runtime 'uv-cache'

    & $Context.UvExe venv `
        --python $Context.PyExe `
        $Context.VenvDir

    if ($LASTEXITCODE -ne 0) {
        throw 'virtual environment creation failed'
    }

    if (-not (Test-Path $VenvPy)) {
        throw 'virtual environment executable not found'
    }

    Write-Ok 'virtual environment created'
}
function Update-RuntimeDependencies {
    param([hashtable]$Context)

    Write-Log 'checking and installing missing project dependencies...'

    $env:UV_PROJECT_ENVIRONMENT = $Context.VenvDir
    $env:UV_PYTHON_DOWNLOADS = 'never'
    $env:UV_NO_MANAGED_PYTHON = '1'
    $env:UV_CACHE_DIR = Join-Path $Context.Runtime 'uv-cache'

    & $Context.UvExe sync `
        --project $Context.ProjectRoot `
        --python $Context.PyExe

    if ($LASTEXITCODE -ne 0) {
        throw 'uv sync failed'
    }

    Write-Log 'verifying installed dependency consistency...'

    & $Context.UvExe pip check --python $Context.VenvPy

    if ($LASTEXITCODE -ne 0) {
        throw 'dependency consistency check failed'
    }

    & $Context.VenvPy -c "import PySide6, cv2, numpy, opentimelineio, OpenImageIO"

    if ($LASTEXITCODE -ne 0) {
        throw 'dependency verification failed'
    }

    Write-Ok 'dependencies synchronized'
}
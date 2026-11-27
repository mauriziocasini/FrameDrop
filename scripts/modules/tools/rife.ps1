function Install-RuntimeRife {
    param([hashtable]$Context)

    $RifeDir = $Context.RifeDir
    $RifeExe = Join-Path $RifeDir 'bin\rife-ncnn-vulkan.exe'
    $Pins = $Context.Pins

    # Check local installation.
    if (Test-Path $RifeExe) {
        #$Version = (& $RifeExe -version 2>&1 | Select-Object -First 1).ToString()

        #Write-Ok "rife already present: $Version"
        Write-Ok "rife already present"
        $Context.RifeExe = $RifeExe
        return
    }

    # Check system installation.
    $SystemRife = Get-Command rife-ncnn-vulkan.exe -CommandType Application -ErrorAction SilentlyContinue

    if ($SystemRife) {
        $RifeExe = $SystemRife.Source
        #$Version = (& $RifeExe -version 2>&1 | Select-Object -First 1).ToString()

        #Write-Ok "rife found in system PATH: $Version"
        Write-Ok "rife found in system PATH"
        $Context.RifeExe = $RifeExe
        return
    }

    # Download static build.
    $Release = $Pins['RIFE_TAG']

    #$FfAsset = if ($Context.PbsArch -eq 'x86_64') {
    #    $Pins['FFMPEG_WIN64']
    #}
    #else {
    #    $Pins['FFMPEG_WINARM64']
    #}
    #
    #if (-not $Release -or -not $FfAsset) {
    #    throw 'FFmpeg release configuration missing from runtime.pins'
    #}

    Write-Log "downloading rife release $Release..."

    $Url = "https://github.com/nihui/rife-ncnn-vulkan/releases/download/$Release/rife-ncnn-vulkan-$Release-windows.zip"
    $Archive = Join-Path $Context.Tmp 'rife-windows.zip'

    Get-Download $Url $Archive

    Write-Log 'extracting rife...'

    $ExtractDir = Join-Path $Context.Tmp 'rife-windows'
    Expand-Archive -LiteralPath $Archive -DestinationPath $ExtractDir -Force

    $Found = Get-ChildItem -Path $ExtractDir -Recurse -Filter 'rife-ncnn-vulkan.exe' -File | Select-Object -First 1

    if (-not $Found) {
        throw 'unexpected Rife archive layout'
    }

    # Install all binaries and supporting files from the same directory.
    if (Test-Path $RifeDir) {
        Remove-Item -Recurse -Force $RifeDir
    }

    $RifeBin = Join-Path $RifeDir 'bin'

    New-Item -ItemType Directory -Force -Path $RifeBin | Out-Null

    Get-ChildItem -LiteralPath $Found.Directory.FullName -Force | Copy-Item -Destination $RifeBin -Recurse -Force

    if (-not (Test-Path $RifeExe)) {
        throw 'Rife installation failed: rife-ncnn-vulkan.exe not found'
    }

    Write-Ok "Rife installed: $RifeExe"

    #$Version = (& $RifeExe -version 2>&1 | Select-Object -First 1).ToString()

    #if ($LASTEXITCODE -ne 0) {
    #    throw 'FFmpeg installation verification failed'
    #}

    #Write-Ok "Rife installed: $Version"

    $Context.RifeExe = $RifeExe
}
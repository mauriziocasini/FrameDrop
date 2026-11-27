# FrameDrop

FrameDrop is a lightweight Windows desktop app for converting videos to image sequences and image sequences back to video. Drop media onto the floating tray-area target, choose output options, and let FFmpeg handle the conversion.

## Features

- Convert videos to PNG, JPG, or WebP image sequences.
- Turn image sequences into MP4, MOV, MKV, or AVI videos.
- Convert videos between supported video formats.
- Choose a video codec: H.264, H.265, ProRes, or Motion JPEG.
- Keep or discard source audio when exporting video.
- Preserve the source frame rate or choose an output rate from 1 to 120 FPS.
- Resize using presets (4K, 2K, 1080p, 720p, 75%, 50%, or 25%) or custom dimensions.
- View source format, resolution, frame rate, frame count, and duration before conversion.
- Monitor progress, cancel an active conversion, and optionally open the output folder or show a tray notification.

Video inputs can be AVI, MKV, MOV, MP4, WebM, FLV, or WMV. Image-sequence folders support PNG, JPG/JPEG, WebP, TIFF, BMP, and EXR files; frames are sorted naturally by filename.

## Quick start on Windows

1. Clone or download the project.
2. Run the launcher from PowerShell:

   ```powershell
   .\scripts\run.ps1
   ```

On first launch, the bootstrap downloads the pinned Python and `uv` runtimes, creates the project environment, installs dependencies, and provisions the registered tools, including FFmpeg. Python does not need to be installed separately. An internet connection is required for the initial setup.

To run the bootstrap separately:

```powershell
.\scripts\bootstrap.ps1
```

The bootstrap is safe to rerun. Pass `-Force` to rebuild the bundled runtime:

```powershell
.\scripts\bootstrap.ps1 -Force
```

Windows 10 version 1803 or newer is required for the built-in `tar.exe` used during setup.

## Using FrameDrop

- Drag a video or image-sequence folder onto the floating drop target, or open **Open UI...** from the tray menu. Drag the target itself to reposition it; its position is saved and restored on the next launch.
- Select the output type and configure format, codec, frame rate, and resolution in the studio window.
- For image sequences, set the image format and filename prefix.
- Click **Run** to start. Click **Stop** or the drop target during processing to cancel.
- The output is saved next to the source. Video frames go into a new `<video-name>_frames` folder; an image sequence is exported as a video in its parent folder.
- Right-click the drop target to open the tray menu. Use it to change output settings, show or hide the target, update its position, or exit.

Settings are saved automatically in `settings.json` under the current user's application configuration folder and restored when FrameDrop is restarted. The last selected source and studio window size are remembered too.

## Development

The project uses Python 3.10 or newer, `uv`, and PySide6. To install dependencies and run from the source tree:

```powershell
uv sync
uv run FrameDrop
```

The Windows bootstrap and launcher use the self-contained runtime under `.runtime\`.

## Project layout

- `src/FrameDrop\`: application code and the Qt stylesheet (`theme.qss`).
- `src/FrameDrop/ui\`: Qt Designer interface.
- `scripts\bootstrap.ps1`: provisions Python, `uv`, the virtual environment, dependencies, and registered tools.
- `scripts\modules\`: bootstrap modules for runtime components and tools.
- `scripts\run.ps1`: bootstraps the runtime if needed and launches FrameDrop.
- `pyproject.toml` and `uv.lock`: project metadata and locked dependencies.

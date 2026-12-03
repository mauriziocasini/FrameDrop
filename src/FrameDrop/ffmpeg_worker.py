#!/usr/bin/env python
# -*- coding:utf-8 -*-
#
# Maurizio Casini
#
import os
import re
import json
import shutil
import tempfile
import subprocess
from PySide6.QtCore import QThread, Signal
import FrameDrop.constants as constants


def natural_sort_key(text: str):
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r'(\d+)', text)]


def list_sequence_images(folder_path: str) -> list[str]:
    """Ritorna la lista ordinata naturalmente dei percorsi immagine nella cartella."""
    if not os.path.isdir(folder_path):
        return []
    files = [
        f for f in os.listdir(folder_path)
        if os.path.isfile(os.path.join(folder_path, f)) and f.lower().endswith(constants.INPUT_ALLOWED_IMAGE_FORMATS)
    ]
    files.sort(key=natural_sort_key)
    return [os.path.join(folder_path, f) for f in files]


def _write_concat_list(image_paths: list[str], fps: float) -> str:
    """Crea un file temporaneo ffconcat con durata per frame calcolata da fps."""
    frame_dur = 1.0 / max(1.0, fps)
    fd, list_path = tempfile.mkstemp(prefix="ffseq_", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("ffconcat version 1.0\n")
        for img in image_paths:
            escaped = img.replace("\\", "/").replace("'", "'\\''")
            f.write(f"file '{escaped}'\n")
            f.write(f"duration {frame_dur:.8f}\n")
        if image_paths:
            escaped_last = image_paths[-1].replace("\\", "/").replace("'", "'\\''")
            f.write(f"file '{escaped_last}'\n")
    return list_path


def resolve_binaries() -> tuple[str, str]:
    root_folder = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".runtime", "ffmpeg", "bin")
    ffmpeg_exe = shutil.which("ffmpeg") or os.path.join(root_folder, "ffmpeg.exe")
    ffprobe_exe = shutil.which("ffprobe") or os.path.join(root_folder, "ffprobe.exe")
    return ffmpeg_exe, ffprobe_exe


def probe_video(video_path: str, ffprobe_exe: str) -> dict:
    """Estrae larghezza, altezza, fps e durata (secondi) tramite ffprobe."""
    info = {"width": 0, "height": 0, "fps": 24.0, "duration": 0.0}
    try:
        cmd = [
            ffprobe_exe,
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate:format=duration",
            "-of", "json",
            video_path,
        ]
        print(' '.join(cmd))
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            creationflags=creationflags,
            timeout=10,
        )
        if proc.returncode == 0 and proc.stdout:
            data = json.loads(proc.stdout)
            streams = data.get("streams") or []
            if streams:
                st = streams[0]
                info["width"] = int(st.get("width") or 0)
                info["height"] = int(st.get("height") or 0)
                rate = str(st.get("r_frame_rate") or "24/1")
                if "/" in rate:
                    num, den = rate.split("/", 1)
                    if float(den) != 0:
                        info["fps"] = float(num) / float(den)
                else:
                    info["fps"] = float(rate) or 24.0
            fmt = data.get("format") or {}
            info["duration"] = float(fmt.get("duration") or 0.0)
    except Exception:
        pass
    return info


def build_scale_filter(src_w: int, src_h: int, cfg: dict) -> tuple[str | None, str]:
    """Ritorna (filtro_vf_o_None, etichetta_risoluzione)."""
    preset = cfg.get("res_preset", "source")
    safe_w = max(1, src_w) if src_w > 0 else 1920
    safe_h = max(1, src_h) if src_h > 0 else 1080

    if preset == "source":
        return None, f"{safe_w}x{safe_h}"
    if preset == "4K":
        return "scale=-2:2160:flags=lanczos", "4K"
    if preset == "2K":
        return "scale=-2:1440:flags=lanczos", "2K"
    if preset == "1080p":
        return "scale=-2:1080:flags=lanczos", "1080p"
    if preset == "720p":
        return "scale=-2:720:flags=lanczos", "720p"
    if preset == "75%":
        w = max(2, round(safe_w * 0.75) // 2 * 2)
        h = max(2, round(safe_h * 0.75) // 2 * 2)
        return f"scale={w}:{h}:flags=lanczos", f"{w}x{h}"
    if preset == "50%":
        w = max(2, round(safe_w * 0.50) // 2 * 2)
        h = max(2, round(safe_h * 0.50) // 2 * 2)
        return f"scale={w}:{h}:flags=lanczos", f"{w}x{h}"
    if preset == "25%":
        w = max(2, round(safe_w * 0.25) // 2 * 2)
        h = max(2, round(safe_h * 0.25) // 2 * 2)
        return f"scale={w}:{h}:flags=lanczos", f"{w}x{h}"
    if preset == "custom":
        cw = max(2, int(cfg.get("custom_width", 1920)) // 2 * 2)
        ch = max(2, int(cfg.get("custom_height", 1080)) // 2 * 2)
        if cfg.get("keep_aspect", True):
            return f"scale={cw}:{ch}:force_original_aspect_ratio=decrease:flags=lanczos", f"{cw}x{ch}"
        return f"scale={cw}:{ch}:flags=lanczos", f"{cw}x{ch}"
    return None, f"{safe_w}x{safe_h}"


def _build_video_codec_args(v_codec: str, v_ext: str, keep_audio: bool) -> list[str]:
    args: list[str] = []
    if v_codec == "libx264":
        args += ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p"]
    elif v_codec == "libx265":
        args += ["-c:v", "libx265", "-crf", "22", "-preset", "medium", "-pix_fmt", "yuv420p"]
    elif v_codec == "prores":
        args += ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuva444p10le"]
    elif v_codec == "mjpeg":
        args += ["-c:v", "mjpeg", "-q:v", "3"]
    else:
        args += ["-c:v", v_codec]

    if keep_audio and v_ext != "gif":
        if v_ext == "mov" and v_codec == "prores":
            args += ["-c:a", "pcm_s16le"]
        else:
            args += ["-c:a", "aac", "-b:a", "192k"]
    else:
        args += ["-an"]
    return args


def inspect_media_source(media_path: str, default_fps: float = 24.0) -> dict:
    """Ritorna metadati leggibili per un file video o una cartella sequenza immagini."""
    info = {
        "valid": False,
        "kind": "none",
        "format": "-",
        "resolution": "-",
        "fps": 0.0,
        "frames": 0,
        "duration_sec": 0.0,
        "summary": "No source defined",
    }
    if not media_path:
        return info

    _, ffprobe_exe = resolve_binaries()
    fps_fallback = default_fps if default_fps > 0 else 24.0

    if os.path.isdir(media_path):
        images = list_sequence_images(media_path)
        count = len(images)
        if count == 0:
            info["kind"] = "folder"
            info["format"] = "Images sequence"
            info["summary"] = "Image sequence not found"
            return info

        first_ext = os.path.splitext(images[0])[1].lstrip(".").upper() or "IMG"
        last_ext = os.path.splitext(images[-1])[1].lstrip(".").upper() or first_ext
        fmt_label = first_ext if first_ext == last_ext else f"{first_ext}/{last_ext}"

        meta = probe_video(images[0], ffprobe_exe)
        w, h = meta.get("width", 0), meta.get("height", 0)
        dur_sec = count / fps_fallback

        info.update({
            "valid": True,
            "kind": "sequence",
            "format": fmt_label,
            "width": f"{w}",
            "height": f"{h}",
            "aspect": f"{w / h}",
            "fps": fps_fallback,
            "frames": count,
            "duration_sec": dur_sec,
            "summary": (
                f"Images sequence ({fmt_label}) | {count} frames | {dur_sec:.2f}s @ {fps_fallback:.0f} fps | {w}x{h}"
            ),
        })
        return info

    if os.path.isfile(media_path):
        ext = os.path.splitext(media_path)[1].lstrip(".").upper() or "VIDEO"
        meta = probe_video(media_path, ffprobe_exe)
        w, h = meta.get("width", 0), meta.get("height", 0)
        fps = float(meta.get("fps") or fps_fallback)
        if fps <= 0:
            fps = fps_fallback
        dur_sec = max(0.0, float(meta.get("duration") or 0.0))
        frames = int(round(dur_sec * fps)) if dur_sec > 0 else 0

        info.update({
            "valid": True,
            "kind": "video",
            "format": ext,
            "width": f"{w}",
            "height": f"{h}",
            "aspect": f"{w / h}",
            "fps": fps,
            "frames": frames,
            "duration_sec": dur_sec,
            "summary": (
                f"Video ({ext}) | {frames} frames | {dur_sec:.2f}s @ {fps:.2f} fps | {w}x{h}"
            ),
        })
        return info

    info["summary"] = "Path not found"
    return info


class FFmpegProcessWorker(QThread):
    """Worker basato su FFmpeg con supporto all'annullamento in corso."""
    extraction_started = Signal(str)
    extraction_progress = Signal(int, int)
    extraction_finished = Signal(str, int)
    extraction_cancelled = Signal(str)
    error = Signal(str)

    def __init__(self, video_path: str, cfg: dict):
        super().__init__()
        self.input_path = video_path
        self.cfg = dict(cfg)
        self._proc: subprocess.Popen | None = None
        self._cancelled = False
        self._temp_files: list[str] = []

    def cancel(self):
        """Interrompe il sottoprocesso FFmpeg in esecuzione."""
        self._cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _cleanup_temp_files(self):
        for path in self._temp_files:
            if path and os.path.isfile(path):
                try:
                    os.remove(path)
                except Exception:
                    pass
        self._temp_files.clear()

    def _process_images_sequence(self, ffmpeg_exe: str, ffprobe_exe: str):
        seq_images = list_sequence_images(self.input_path)
        if not seq_images:
            self.error.emit("The folder does not contain any valid images.")
            return

        first_meta = probe_video(seq_images[0], ffprobe_exe)
        out_fps = int(self.cfg.get("video_fps") or 0)
        fps = float(out_fps) if out_fps > 0 else 24.0

        trim_unit = self.cfg.get("trim_unit", "sec")
        raw_in = max(0.0, float(self.cfg.get("trim_in_val") or 0.0))
        raw_out = max(0.0, float(self.cfg.get("trim_out_val") or 0.0))

        if trim_unit == "frames":
            start_idx = min(len(seq_images) - 1, int(raw_in))
            end_idx = min(len(seq_images), int(raw_out)) if int(raw_out) > 0 else len(seq_images)
            in_label = f"f{int(raw_in)}"
            out_label = f"f{int(raw_out)}" if int(raw_out) > 0 else "end"
        else:
            start_idx = min(len(seq_images) - 1, int(round(raw_in * fps)))
            end_idx = min(len(seq_images), int(round(raw_out * fps))) if raw_out > 0 else len(seq_images)
            in_label = f"{raw_in:.2f}s"
            out_label = f"{raw_out:.2f}s" if raw_out > 0.0 else "end"

        if end_idx > start_idx:
            seq_images = seq_images[start_idx:end_idx]
        else:
            seq_images = seq_images[start_idx:]

        active_duration = len(seq_images) / fps
        duration_us = active_duration * 1_000_000.0
        estimated_total = max(1, len(seq_images))

        scale_vf, res_tag = build_scale_filter(first_meta["width"], first_meta["height"], self.cfg)
        concat_file = _write_concat_list(seq_images, fps)
        self._temp_files.append(concat_file)

        norm_folder = os.path.normpath(self.input_path)
        parent_dir = os.path.dirname(norm_folder)
        seq_name = os.path.basename(norm_folder)
        trim_suffix = f"_{in_label}-{out_label}" if (raw_in > 0.0 or raw_out > 0.0) else ""

        v_ext = self.cfg.get("video_format", constants.OUTPUT_DEFAULT_VIDEO_FORMAT).lower()
        v_codec = self.cfg.get("video_codec", constants.DEFAULT_VIDEO_CODEC)
        out_path = os.path.join(parent_dir, f"{seq_name}{trim_suffix}_{res_tag}.{v_ext}")

        cmd = [
            ffmpeg_exe, "-y", "-v", "error",
            "-f", "concat", "-safe", "0",
            "-i", concat_file,
        ]
        if scale_vf:
            cmd += ["-vf", scale_vf]
        cmd += ["-r", str(fps)]
        cmd += _build_video_codec_args(v_codec, v_ext, keep_audio=False)
        cmd += ["-progress", "pipe:1", "-nostats", out_path]

        self._execute_ffmpeg(cmd, duration_us, estimated_total, out_path, image_ext=None)

    def _process_video(self, ffmpeg_exe: str, ffprobe_exe: str):
        meta = probe_video(self.input_path, ffprobe_exe)
        src_duration = max(0.0, float(meta.get("duration") or 0.0))
        probe_fps = float(meta.get("fps") or 24.0)
        if probe_fps <= 0:
            probe_fps = 24.0

        out_fps = int(self.cfg.get("video_fps") or 0)
        fps = float(out_fps) if out_fps > 0 else probe_fps

        trim_unit = self.cfg.get("trim_unit", "sec")
        raw_in = max(0.0, float(self.cfg.get("trim_in_val") or 0.0))
        raw_out = max(0.0, float(self.cfg.get("trim_out_val") or 0.0))

        if trim_unit == "frames":
            start_sec = int(raw_in) / fps
            end_sec = (int(raw_out) / fps) if int(raw_out) > 0 else 0.0
            in_label = f"f{int(raw_in)}"
            out_label = f"f{int(raw_out)}" if int(raw_out) > 0 else "end"
        else:
            start_sec = raw_in
            end_sec = raw_out
            in_label = f"{start_sec:.2f}s"
            out_label = f"{end_sec:.2f}s" if end_sec > 0.0 else "end"

        if end_sec > start_sec:
            active_duration = end_sec - start_sec
        elif src_duration > start_sec:
            active_duration = src_duration - start_sec
        else:
            active_duration = max(0.0, src_duration - start_sec)

        duration_us = active_duration * 1_000_000.0
        estimated_total = max(1, int(round(active_duration * fps))) if active_duration > 0 else 0

        scale_vf, res_tag = build_scale_filter(meta["width"], meta["height"], self.cfg)
        mode = self.cfg.get("mode", "images")

        base_dir = os.path.dirname(self.input_path)
        video_name = os.path.splitext(os.path.basename(self.input_path))[0]
        trim_suffix = f"_{in_label}-{out_label}" if (raw_in > 0.0 or raw_out > 0.0) else ""

        cmd = [ffmpeg_exe, "-y", "-v", "error"]
        if start_sec > 0.0:
            cmd += ["-ss", f"{start_sec:.6f}"]
        cmd += ["-i", self.input_path]
        if end_sec > start_sec:
            cmd += ["-t", f"{(end_sec - start_sec):.6f}"]

        if mode == constants.OUTPUT_MODE_VIDEO:
            v_ext = self.cfg.get("video_format", constants.OUTPUT_DEFAULT_VIDEO_FORMAT).lower()
            v_codec = self.cfg.get("video_codec", constants.DEFAULT_VIDEO_CODEC)
            keep_audio = bool(self.cfg.get("keep_audio", True))
            out_path = os.path.join(base_dir, f"{video_name}{trim_suffix}_{res_tag}.{v_ext}")

            if scale_vf:
                cmd += ["-vf", scale_vf]
            if out_fps > 0:
                cmd += ["-r", str(out_fps)]
            cmd += _build_video_codec_args(v_codec, v_ext, keep_audio=keep_audio)
            cmd += ["-progress", "pipe:1", "-nostats", out_path]

            self._execute_ffmpeg(cmd, duration_us, estimated_total, out_path, image_ext=None)

        else:
            img_fmt = self.cfg.get("image_format", constants.OUTPUT_DEFAULT_IMAGE_FORMAT).lower()
            prefix = self.cfg.get("image_prefix", constants.OUTPUT_DEFAULT_IMAGE_PREFIX).strip() or constants.OUTPUT_DEFAULT_IMAGE_PREFIX
            output_dir = os.path.join(base_dir, f"{video_name}{trim_suffix}_frames")
            os.makedirs(output_dir, exist_ok=True)

            prefix = prefix.format(
                source_name=os.path.splitext(os.path.basename(self.input_path))[0]
            )

            pattern = os.path.join(output_dir, f"{prefix}_%05d.{img_fmt}")
            if scale_vf:
                cmd += ["-vf", scale_vf]
            if out_fps > 0:
                cmd += ["-r", str(out_fps)]
            if img_fmt in ("jpg", "jpeg"):
                cmd += ["-q:v", "2"]
            cmd += ["-progress", "pipe:1", "-nostats", pattern]

            self._execute_ffmpeg(cmd, duration_us, estimated_total, output_dir, image_ext=img_fmt)

    def _execute_ffmpeg(
        self,
        cmd: list[str],
        duration_us: float,
        estimated_total: int,
        target_out: str,
        image_ext: str | None,
    ):
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )

        last_frame = 0
        last_pct = 0
        log_lines: list[str] = []

        if self._proc.stdout:
            for raw_line in self._proc.stdout:
                if self._cancelled:
                    break
                line = raw_line.strip()
                if not line:
                    continue

                if "=" in line and line.split("=", 1)[0] in {
                    "frame", "fps", "stream_0_0_q", "bitrate", "total_size",
                    "out_time_us", "out_time_ms", "out_time", "dup_frames",
                    "drop_frames", "speed", "progress"
                }:
                    key, val = line.split("=", 1)
                    val = val.strip()
                    if key == "frame" and val.isdigit():
                        last_frame = int(val)
                    elif key in ("out_time_us", "out_time_ms") and val.isdigit() and duration_us > 0:
                        pct = min(99, int((float(val) / duration_us) * 100))
                        if pct != last_pct:
                            last_pct = pct
                            denom = estimated_total if estimated_total > 0 else 100
                            cur = int((pct / 100.0) * denom)
                            self.extraction_progress.emit(cur, denom)
                    elif key == "progress" and val == "end":
                        last_pct = 100
                else:
                    log_lines.append(line)

        rc = self._proc.wait()

        if self._cancelled:
            self.extraction_cancelled.emit(target_out)
            return

        if rc != 0:
            tail = "\n".join(log_lines[-4:])
            self.error.emit(tail or f"FFmpeg exited with code {rc}.")
            return

        if image_ext:
            count = len([
                f for f in os.listdir(target_out)
                if f.lower().endswith(f".{image_ext}")
            ])
        else:
            count = last_frame

        self.extraction_progress.emit(100, 100)
        self.extraction_finished.emit(target_out, count)

    def run(self):
        ffmpeg_exe, ffprobe_exe = resolve_binaries()
        if not shutil.which(ffmpeg_exe) and not os.path.isfile(ffmpeg_exe):
            self.error.emit(f"FFmpeg was not found ({ffmpeg_exe}).")
            return

        try:
            self.extraction_started.emit(self.input_path)
            if os.path.isdir(self.input_path):
                self._process_images_sequence(ffmpeg_exe, ffprobe_exe)
            else:
                self._process_video(ffmpeg_exe, ffprobe_exe)
        except Exception as e:
            if self._cancelled:
                self.extraction_cancelled.emit(self.input_path)
            else:
                self.error.emit(str(e))
        finally:
            self._proc = None
            self._cleanup_temp_files()

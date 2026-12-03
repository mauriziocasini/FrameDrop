#!/usr/bin/env python
# -*- coding:utf-8 -*-
#
# Maurizio Casini
#
import os
from PySide6.QtCore import Signal, Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QPainterPath, QLinearGradient, QColor, QPen
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QFileDialog, QMessageBox, QLayout
)
from PySide6.QtUiTools import QUiLoader

import FrameDrop.constants as constants
from FrameDrop.ffmpeg_worker import inspect_media_source


class MainWindow(QWidget):
    """Main window for configuring image-sequence and video exports."""
    settings_changed = Signal()
    file_submitted = Signal(str)
    cancel_requested = Signal()

    def __init__(self, settings: dict):
        super().__init__()
        self.settings = settings
        self._syncing_aspect = False
        self._syncing_settings = False
        self.setWindowTitle("FrameDrop Studio")
        self.setMinimumSize(580, 650)
        self.info = {}
        self._build_ui()
        self.sync_from_settings()

    def _build_ui(self):
        loader = QUiLoader()
        self.ui = loader.load(os.path.join(os.path.dirname(__file__), "ui", "MainWindow.ui"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)  # Remove margins if it's a tight title bar
        layout.addWidget(self.ui)

        for name in dir(self.ui):
            obj = getattr(self.ui, name)

            if isinstance(obj, (QWidget, QLayout)):
                setattr(self, name, obj)

        self.path_edit.setPlaceholderText("Choose a video or image sequence folder...")
        self.browse_btn.clicked.connect(self._browse_file)
        self.browse_dir_btn.clicked.connect(self._browse_folder)
        self.comboBoxOutputType.currentIndexChanged.connect(self._on_tab_changed)

        self.img_format_combo.addItems(constants.OUTPUT_ALLOWED_IMAGE_FORMATS)
        self.vid_format_combo.addItems(constants.OUTPUT_ALLOWED_VIDEO_FORMATS)
        self.codec_combo.addItems(constants.ALLOWED_VIDEO_CODECS)
        self.keep_audio_chk.setChecked(True)
        self.fps_spin.setRange(0, 120)
        self.fps_spin.setSpecialValueText("Source")
        self.res_preset_combo.addItems(constants.OUTPUT_ALLOWED_RESOLUTIONS)
        self.res_preset_combo.currentTextChanged.connect(self._toggle_custom_res)

        self.width_spin.setRange(16, 8192)
        self.width_spin.setValue(1920)
        self.height_spin.setValue(1080)
        self.keep_aspect_chk.setChecked(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.run_btn.clicked.connect(self._on_run_clicked)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.cancel_requested.emit)
        self.hide_btn.clicked.connect(self.hide)

        self.img_format_combo.currentTextChanged.connect(self._apply_to_settings)
        self.prefix_edit.textChanged.connect(self._apply_to_settings)
        self.vid_format_combo.currentTextChanged.connect(self._apply_to_settings)
        self.codec_combo.currentTextChanged.connect(self._apply_to_settings)
        self.keep_audio_chk.toggled.connect(self._apply_to_settings)
        self.fps_spin.valueChanged.connect(self._apply_to_settings)
        self.res_preset_combo.currentTextChanged.connect(self._apply_to_settings)
        self.width_spin.valueChanged.connect(self._on_width_changed)
        self.height_spin.valueChanged.connect(self._on_height_changed)
        self.keep_aspect_chk.toggled.connect(self._on_keep_aspect_toggled)
        self.open_folder_chk.toggled.connect(self._apply_to_settings)
        self.notify_chk.toggled.connect(self._apply_to_settings)
        self.path_edit.textChanged.connect(self._on_source_path_changed)
        self.fps_spin.valueChanged.connect(lambda _v: self.refresh_source_info())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        top_grad = QLinearGradient(QPointF(rect.topLeft()), QPointF(rect.bottomLeft()))
        top_grad.setColorAt(0.0, QColor(0, 0, 0, 32))
        top_grad.setColorAt(0.22, QColor(0, 0, 0, 12))
        top_grad.setColorAt(1.0, QColor(24, 26, 36, 255))

        path = QPainterPath()
        path.addRect(rect)
        painter.fillPath(path, top_grad)

        painter.setPen(QPen(QColor(137, 180, 250, 70), 1.0))
        painter.drawRect(rect)
        super().paintEvent(event)

    def _current_ratio(self) -> float:
        w = max(1, int(self.settings.get("custom_width", self.width_spin.value())))
        h = max(1, int(self.settings.get("custom_height", self.height_spin.value())))
        return w / h

    def _on_keep_aspect_toggled(self, checked: bool):
        if checked:
            self.settings["aspect_ratio"] = max(0.01, self.width_spin.value() / max(1, self.height_spin.value()))
        self._apply_to_settings()

    def _on_width_changed(self, new_w: int):
        if self._syncing_aspect:
            self._apply_to_settings()
            return
        if self.keep_aspect_chk.isChecked():
            ratio = float(self.settings.get("aspect_ratio") or self._current_ratio())
            new_h = max(16, min(8192, round(new_w / max(0.01, ratio))))
            self._syncing_aspect = True
            self.height_spin.setValue(new_h)
            self._syncing_aspect = False
        self._apply_to_settings()

    def _on_height_changed(self, new_h: int):
        if self._syncing_aspect:
            self._apply_to_settings()
            return
        if self.keep_aspect_chk.isChecked():
            ratio = float(self.settings.get("aspect_ratio") or self._current_ratio())
            new_w = max(16, min(8192, round(new_h * max(0.01, ratio))))
            self._syncing_aspect = True
            self.width_spin.setValue(new_w)
            self._syncing_aspect = False
        self._apply_to_settings()

    def _toggle_custom_res(self, preset: str):
        enabled = preset == "custom"
        self.width_spin.setEnabled(enabled)
        self.height_spin.setEnabled(enabled)
        self.keep_aspect_chk.setEnabled(enabled)

    def _on_tab_changed(self, idx: int):
        self.stackedWidget.setCurrentIndex(idx)
        if self._syncing_settings:
            return
        self.settings["mode"] = "video" if idx == 1 else "images"
        self.settings_changed.emit()

    def _apply_to_settings(self):
        if self._syncing_settings:
            return
        self.settings["mode"] = constants.ALLOWED_MODES[self.comboBoxOutputType.currentIndex()]
        self.settings["image_format"] = self.img_format_combo.currentText()
        self.settings["image_prefix"] = self.prefix_edit.text()
        self.settings["video_format"] = self.vid_format_combo.currentText()
        self.settings["video_codec"] = self.codec_combo.currentText()
        self.settings["keep_audio"] = self.keep_audio_chk.isChecked()
        self.settings["video_fps"] = self.fps_spin.value()
        self.settings["res_preset"] = self.res_preset_combo.currentText()
        self.settings["custom_width"] = self.width_spin.value()
        self.settings["custom_height"] = self.height_spin.value()
        self.settings["keep_aspect"] = self.keep_aspect_chk.isChecked()
        self.settings["open_folder"] = self.open_folder_chk.isChecked()
        self.settings["notify"] = self.notify_chk.isChecked()
        self.settings["source_path"] = self.path_edit.text().strip()
        self.settings_changed.emit()

    def sync_from_settings(self):
        self._syncing_settings = True
        self._syncing_aspect = True
        self.comboBoxOutputType.setCurrentIndex(constants.ALLOWED_MODES.index(self.settings.get("mode")))
        self.stackedWidget.setCurrentIndex(self.comboBoxOutputType.currentIndex())
        self.img_format_combo.setCurrentText(self.settings.get("image_format", constants.OUTPUT_DEFAULT_IMAGE_FORMAT))
        self.prefix_edit.setText(self.settings.get("image_prefix", constants.OUTPUT_DEFAULT_IMAGE_PREFIX))
        self.vid_format_combo.setCurrentText(self.settings.get("video_format", constants.OUTPUT_DEFAULT_VIDEO_FORMAT))
        self.codec_combo.setCurrentText(self.settings.get("video_codec", constants.DEFAULT_VIDEO_CODEC))
        self.keep_audio_chk.setChecked(bool(self.settings.get("keep_audio", True)))
        self.fps_spin.setValue(int(self.settings.get("video_fps", 0)))

        w = int(self.settings.get("custom_width", 1920))
        h = int(self.settings.get("custom_height", 1080))
        if "aspect_ratio" not in self.settings:
            self.settings["aspect_ratio"] = w / max(1, h)

        preset = self.settings.get("res_preset", constants.DEFAULT_RESOLUTION)
        self.res_preset_combo.setCurrentText(preset)
        self.width_spin.setValue(w)
        self.height_spin.setValue(h)
        self.keep_aspect_chk.setChecked(bool(self.settings.get("keep_aspect", True)))
        self.open_folder_chk.setChecked(bool(self.settings.get("open_folder", True)))
        self.notify_chk.setChecked(bool(self.settings.get("notify", True)))
        self.path_edit.setText(self.settings.get("source_path", ""))
        self._toggle_custom_res(preset)
        self._syncing_aspect = False
        self._syncing_settings = False
        self.refresh_source_info()

    def _on_source_path_changed(self, path: str):
        if not self._syncing_settings:
            self.settings["source_path"] = path.strip()
            self.settings_changed.emit()
        self.refresh_source_info()

    def _browse_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select video file",
            "",
            "Video files (*.mp4 *.mov *.avi *.mkv *.webm *.flv *.wmv);;All files (*.*)"
        )
        if path:
            self.path_edit.setText(path)

    def _browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select image sequence folder")
        if folder:
            self.path_edit.setText(folder)

    def _on_run_clicked(self):
        path = self.path_edit.text().strip()
        if not path or (not os.path.isfile(path) and not os.path.isdir(path)):
            QMessageBox.warning(
                self,
                "Source required",
                "Select a valid video file or image sequence folder.",
            )
            return
        self._apply_to_settings()
        self.file_submitted.emit(path)

    def set_busy(self, busy: bool):
        self.run_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)
        self.progress_bar.setFormat("Exporting..." if busy else "Ready")

    def set_progress(self, percent: int):
        self.progress_bar.setValue(percent)
        if percent >= 100:
            self.progress_bar.setFormat("Completed")
        elif percent > 0:
            self.progress_bar.setFormat(f"Exporting: {percent}%")

    def set_source_path(self, path: str):
        self.path_edit.setText(path)
        self.refresh_source_info()

    def refresh_source_info(self):
        path = self.path_edit.text().strip()
        out_fps = float(self.fps_spin.value() or 0)
        self.info = inspect_media_source(path, default_fps=out_fps if out_fps > 0 else 24.0)

        if not self.info["valid"]:
            self.info_type_lbl.setText(self.info["summary"])
            self.info_res_lbl.setText("-")
            self.info_fps_lbl.setText("-")
            self.info_frames_lbl.setText("-")
            self.info_duration_lbl.setText("-")
            return

        kind_label = "Image sequence" if self.info["kind"] == "sequence" else "Video"
        self.info_type_lbl.setText(f"{kind_label} ({self.info['format']})")
        self.info_res_lbl.setText(f"{self.info['width']}x{self.info['height']}")
        self.info_fps_lbl.setText(f"{self.info['fps']:.2f}")
        self.info_frames_lbl.setText(str(self.info["frames"]))
        self.info_duration_lbl.setText(f"{self.info['duration_sec']:.2f} s")
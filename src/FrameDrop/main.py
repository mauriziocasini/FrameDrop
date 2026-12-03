#!/usr/bin/env python
# -*- coding:utf-8 -*-
#
# Maurizio Casini
#
import json
import logging
import math
import sys
from pathlib import Path
from PySide6.QtCore import QByteArray, Qt, QRectF, QPointF, QStandardPaths
from PySide6.QtGui import (
    QIcon,
    QPixmap,
    QPainter,
    QPainterPath,
    QLinearGradient,
    QColor,
    QPen,
    QAction,
    QActionGroup,
    QFont,
)
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QMessageBox
import FrameDrop.constants as constants
from FrameDrop.MainWindow import MainWindow
from FrameDrop.DropWidget import DropWidget


def load_settings(settings_file: Path, defaults: dict) -> dict:
    if not settings_file.exists():
        return defaults.copy()

    try:
        loaded = json.loads(settings_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        QMessageBox.warning(
            None,
            "Settings unavailable",
            f"The settings file could not be read:\n{exc}\n\n"
            "Default settings will be used.",
        )
        return defaults.copy()

    if not isinstance(loaded, dict):
        QMessageBox.warning(
            None,
            "Invalid settings",
            "The settings file does not contain a valid JSON object. "
            "Default settings will be used.",
        )
        return defaults.copy()

    settings = defaults.copy()
    settings.update({key: value for key, value in loaded.items() if key in defaults})

    allowed_values = {
        "mode": constants.ALLOWED_MODES,
        "image_format": constants.OUTPUT_ALLOWED_IMAGE_FORMATS,
        "video_format": constants.OUTPUT_ALLOWED_VIDEO_FORMATS,
        "video_codec": constants.ALLOWED_VIDEO_CODECS,
        "res_preset": constants.OUTPUT_ALLOWED_RESOLUTIONS,
    }
    for key, options in allowed_values.items():
        if settings[key] not in options:
            settings[key] = defaults[key]

    for key in ("image_prefix", "source_path", "window_geometry"):
        if not isinstance(settings[key], str):
            settings[key] = defaults[key]

    position = settings.get("drop_zone_position")
    if position is not None and (
        not isinstance(position, dict)
        or isinstance(position.get("x"), bool)
        or not isinstance(position.get("x"), int)
        or abs(position.get("x", 0)) > 100000
        or isinstance(position.get("y"), bool)
        or not isinstance(position.get("y"), int)
        or abs(position.get("y", 0)) > 100000
    ):
        settings["drop_zone_position"] = defaults["drop_zone_position"]

    for key in ("keep_audio", "keep_aspect", "open_folder", "notify"):
        if not isinstance(settings[key], bool):
            settings[key] = defaults[key]

    def bounded_int(key: str, minimum: int, maximum: int) -> None:
        try:
            value = int(settings[key])
            if isinstance(settings[key], bool):
                raise ValueError
            settings[key] = max(minimum, min(maximum, value))
        except (TypeError, ValueError):
            settings[key] = defaults[key]

    bounded_int("video_fps", 0, 120)
    bounded_int("custom_width", 16, 8192)
    bounded_int("custom_height", 16, 8192)

    try:
        settings["aspect_ratio"] = float(settings["aspect_ratio"])
        if not math.isfinite(settings["aspect_ratio"]) or settings["aspect_ratio"] <= 0:
            raise ValueError
    except (TypeError, ValueError):
        settings["aspect_ratio"] = settings["custom_width"] / settings["custom_height"]

    for key in ("trim_start_sec", "trim_end_sec"):
        try:
            value = float(settings[key])
            if not math.isfinite(value):
                raise ValueError
            settings[key] = max(0.0, value)
        except (TypeError, ValueError):
            settings[key] = defaults[key]

    return settings


class StyledTrayMenu(QMenu):
    """QMenu styled to match the rounded-rect dark surface and inner depth of CircularTrayDropZone."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(title, parent)
        self._corner_radius = 10.0
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def addMenu(self, title: str) -> "StyledTrayMenu":
        submenu = StyledTrayMenu(title, self)
        super().addMenu(submenu)
        return submenu

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        radius = self._corner_radius
        border_w = 1.5
        pad = border_w / 2.0
        rect = QRectF(pad, pad, self.width() - 2.0 * pad, self.height() - 2.0 * pad)

        bg_color = QColor(24, 26, 36, 242)
        border_color = QColor(137, 180, 250, 115)

        fill_path = QPainterPath()
        fill_path.addRoundedRect(rect, radius, radius)

        # Base fill
        painter.fillPath(fill_path, bg_color)

        # Clipped top-down gradient and subtle inner shadow
        painter.save()
        painter.setClipPath(fill_path)

        top_grad = QLinearGradient(QPointF(rect.topLeft()), QPointF(rect.bottomLeft()))
        top_grad.setColorAt(0.0, QColor(0, 0, 0, 42))
        top_grad.setColorAt(0.25, QColor(0, 0, 0, 18))
        top_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillPath(fill_path, top_grad)

        shadow_steps = 3
        for i in range(shadow_steps):
            alpha = int(45 * (1.0 - i / shadow_steps))
            inset = 1.0 + i * 1.1
            sh_rect = rect.adjusted(inset, inset, -inset, -inset)
            r = max(0.0, radius - inset)
            painter.setPen(QPen(QColor(0, 0, 0, alpha), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(sh_rect, r, r)

        # Subtle bottom rim highlight
        rim_rect = rect.adjusted(1.0, 0.5, -1.0, -1.0)
        painter.setPen(QPen(QColor(255, 255, 255, 20), 1.0))
        painter.drawRoundedRect(rim_rect, max(0.0, radius - 1.0), max(0.0, radius - 1.0))

        painter.restore()

        # Outer rounded border
        painter.setPen(QPen(border_color, border_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, radius, radius)

        # Let QMenu paint items, checks, arrows, and separators on top
        super().paintEvent(event)


def create_tray_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#89b4fa"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(0, 0, 64, 64, 16, 16)
    painter.setPen(QColor("#11111b"))
    font = QFont("Segoe UI", 30, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "FD")
    painter.end()
    return QIcon(pixmap)


def main():
    app = QApplication(sys.argv)
    app.setOrganizationName("FrameDrop")
    app.setApplicationName("FrameDrop")
    theme_path = Path(__file__).with_name("theme.qss")
    app.setStyleSheet(theme_path.read_text(encoding="utf-8"))
    app.setQuitOnLastWindowClosed(False)

    settings = load_settings(
        Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation))
        / "settings.json",
        {
            "mode": constants.DEFAULT_MODE,
            "image_format": constants.OUTPUT_DEFAULT_IMAGE_FORMAT,
            "image_prefix": constants.OUTPUT_DEFAULT_IMAGE_PREFIX,
            "video_format": constants.OUTPUT_DEFAULT_VIDEO_FORMAT,
            "video_codec": constants.DEFAULT_VIDEO_CODEC,
            "keep_audio": True,
            "video_fps": 0,
            "res_preset": constants.DEFAULT_RESOLUTION,
            "custom_width": 1920,
            "custom_height": 1080,
            "aspect_ratio": 1920 / 1080,
            "keep_aspect": True,
            "open_folder": True,
            "notify": True,
            "trim_start_sec": 0.0,
            "trim_end_sec": 0.0,
            "source_path": "",
            "window_geometry": "",
            "drop_zone_position": None,
        },
    )

    tray = QSystemTrayIcon(create_tray_icon(), app)
    tray.setToolTip("Drop media onto the target. Drag to move it; click to stop an export.")

    drop_zone = DropWidget(tray, lambda: settings)
    studio_win = MainWindow(settings)
    saved_geometry = settings.get("window_geometry", "")
    if saved_geometry:
        try:
            studio_win.restoreGeometry(QByteArray.fromBase64(saved_geometry.encode("ascii")))
        except UnicodeEncodeError:
            logging.warning("Saved window geometry is invalid; using the default size.")

    def save_settings():
        settings["window_geometry"] = bytes(studio_win.saveGeometry().toBase64()).decode("ascii")
        settings["drop_zone_position"] = {"x": drop_zone.x(), "y": drop_zone.y()}
        settings_file = (
            Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation))
            / "settings.json"
        )
        try:
            settings_file.parent.mkdir(parents=True, exist_ok=True)
            settings_file.write_text(
                json.dumps(settings, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except (OSError, UnicodeError):
            logging.exception("Could not save settings to %s", settings_file)

    def open_studio():
        studio_win.sync_from_settings()
        studio_win.show()
        studio_win.raise_()
        studio_win.activateWindow()

    menu = StyledTrayMenu()

    open_ui_action = QAction("Open UI...", menu)
    open_ui_action.triggered.connect(open_studio)
    menu.addAction(open_ui_action)

    stop_action = QAction("Stop process", menu)
    stop_action.setEnabled(False)
    stop_action.triggered.connect(drop_zone.cancel_extraction)
    menu.addAction(stop_action)

    menu.addSeparator()

    mode_menu = menu.addMenu("Output type")
    mode_group = QActionGroup(menu)
    mode_group.setExclusive(True)
    mode_actions = {}
    for key, label in (("images", "Images sequence"), ("video", "Video")):
        act = QAction(label, mode_group)
        act.setCheckable(True)
        act.triggered.connect(lambda _c, m=key: (settings.update({"mode": m}), sync_all()))
        mode_menu.addAction(act)
        mode_actions[key] = act

    img_fmt_menu = menu.addMenu("Image format")
    img_fmt_menu.setEnabled(settings.get("mode", "images") == "images")
    img_fmt_group = QActionGroup(menu)
    img_fmt_group.setExclusive(True)
    img_fmt_actions = {}
    for fmt in ("png", "jpg", "webp"):
        act = QAction(fmt.upper(), img_fmt_group)
        act.setCheckable(True)
        act.triggered.connect(lambda _c, f=fmt: (settings.update({"image_format": f}), sync_all()))
        img_fmt_menu.addAction(act)
        img_fmt_actions[fmt] = act

    vid_fmt_menu = menu.addMenu("Video format")
    vid_fmt_menu.setEnabled(settings.get("mode", "video") == "video")
    vid_fmt_group = QActionGroup(menu)
    vid_fmt_group.setExclusive(True)
    vid_fmt_actions = {}
    for vfmt in constants.OUTPUT_ALLOWED_VIDEO_FORMATS:
        act = QAction(vfmt.upper(), vid_fmt_group)
        act.setCheckable(True)
        act.triggered.connect(lambda _c, vf=vfmt: (settings.update({"video_format": vf}), sync_all()))
        vid_fmt_menu.addAction(act)
        vid_fmt_actions[vfmt] = act

    res_menu = menu.addMenu("Resolution")
    res_group = QActionGroup(menu)
    res_group.setExclusive(True)
    res_actions = {}
    for preset in constants.OUTPUT_ALLOWED_RESOLUTIONS:
        act = QAction(preset, res_group)
        act.setCheckable(True)
        act.triggered.connect(lambda _c, p=preset: (settings.update({"res_preset": p}), sync_all()))
        res_menu.addAction(act)
        res_actions[preset] = act

    menu.addSeparator()

    open_folder_act = QAction("Open folder at the end of the process", menu)
    open_folder_act.setCheckable(True)
    open_folder_act.triggered.connect(lambda c: (settings.update({"open_folder": c}), sync_all()))
    menu.addAction(open_folder_act)

    notify_act = QAction("Tray notification", menu)
    notify_act.setCheckable(True)
    notify_act.triggered.connect(lambda c: (settings.update({"notify": c}), sync_all()))
    menu.addAction(notify_act)

    menu.addSeparator()

    toggle_action = QAction("Show/Hide drop circle", menu)
    toggle_action.triggered.connect(lambda: drop_zone.setVisible(not drop_zone.isVisible()))
    menu.addAction(toggle_action)

    reanchor_action = QAction("Update position", menu)
    reanchor_action.triggered.connect(drop_zone.anchor_above_tray)
    menu.addAction(reanchor_action)

    menu.addSeparator()

    quit_action = QAction("Exit", menu)
    quit_action.triggered.connect(app.quit)
    menu.addAction(quit_action)

    def on_busy_changed(busy: bool):
        studio_win.set_busy(busy)
        stop_action.setEnabled(busy)

    drop_zone.processing_state_changed.connect(on_busy_changed)
    drop_zone.progress_updated.connect(studio_win.set_progress)
    drop_zone.extraction_started.connect(studio_win.set_source_path)
    studio_win.file_submitted.connect(drop_zone.start_extraction)
    studio_win.cancel_requested.connect(drop_zone.cancel_extraction)

    def sync_menu_from_settings():
        mode_actions[settings["mode"]].setChecked(True)
        img_fmt_actions[settings["image_format"]].setChecked(True)
        img_fmt_menu.setEnabled(settings.get("mode", "images") == "images")

        vid_fmt_actions[settings["video_format"]].setChecked(True)
        vid_fmt_menu.setEnabled(settings.get("mode", "video") == "video")

        cw = int(settings.get("custom_width", 1920))
        ch = int(settings.get("custom_height", 1080))
        res_actions["custom"].setText(f"custom ({cw}x{ch})")
        res_actions[settings["res_preset"]].setChecked(True)

        open_folder_act.setChecked(bool(settings["open_folder"]))
        notify_act.setChecked(bool(settings["notify"]))

    def sync_all():
        studio_win.sync_from_settings()
        sync_menu_from_settings()
        save_settings()

    def on_studio_settings_changed():
        sync_menu_from_settings()
        save_settings()

    def on_drop_zone_position_changed(x: int, y: int):
        settings["drop_zone_position"] = {"x": x, "y": y}
        save_settings()

    studio_win.settings_changed.connect(on_studio_settings_changed)
    drop_zone.position_changed.connect(on_drop_zone_position_changed)
    app.aboutToQuit.connect(save_settings)
    sync_menu_from_settings()

    tray.setContextMenu(menu)

    def on_tray_activated(reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            drop_zone.setVisible(not drop_zone.isVisible())
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            open_studio()

    tray.activated.connect(on_tray_activated)
    tray.show()
    drop_zone.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
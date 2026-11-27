#!/usr/bin/env python
# -*- coding:utf-8 -*-
#
# Maurizio Casini
#
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QPointF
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
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
from .ffmpeg_worker import RES_PRESETS
from .studio_window import MainStudioWindow
from .tray_drop_zone import CircularTrayDropZone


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
    painter.drawRoundedRect(6, 6, 52, 52, 14, 14)
    painter.setPen(QColor("#11111b"))
    font = QFont("Segoe UI", 16, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "SEQ")
    painter.end()
    return QIcon(pixmap)


def main():
    app = QApplication(sys.argv)
    theme_path = Path(__file__).with_name("theme.qss")
    app.setStyleSheet(theme_path.read_text(encoding="utf-8"))
    app.setQuitOnLastWindowClosed(False)

    settings = {
        "mode": "images",
        "image_format": "png",
        "image_prefix": "frame",
        "video_format": "mp4",
        "video_codec": "libx264",
        "keep_audio": True,
        "video_fps": 0,
        "res_preset": "source",
        "custom_width": 1920,
        "custom_height": 1080,
        "aspect_ratio": 1920 / 1080,
        "keep_aspect": True,
        "open_folder": True,
        "notify": True,
        "trim_start_sec": 0.0,
        "trim_end_sec": 0.0,
    }

    tray = QSystemTrayIcon(create_tray_icon(), app)
    tray.setToolTip("Trascina un video sul cerchio (clicca sul cerchio per stoppare)")

    drop_zone = CircularTrayDropZone(tray, lambda: settings)
    studio_win = MainStudioWindow(settings)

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
    for vfmt in ("mp4", "mov", "mkv", "avi"):
        act = QAction(vfmt.upper(), vid_fmt_group)
        act.setCheckable(True)
        act.triggered.connect(lambda _c, vf=vfmt: (settings.update({"video_format": vf}), sync_all()))
        vid_fmt_menu.addAction(act)
        vid_fmt_actions[vfmt] = act

    res_menu = menu.addMenu("Resolution")
    res_group = QActionGroup(menu)
    res_group.setExclusive(True)
    res_actions = {}
    for preset in RES_PRESETS:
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

    studio_win.settings_changed.connect(sync_menu_from_settings)
    sync_menu_from_settings()

    tray.setContextMenu(menu)

    def on_tray_activated(reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            drop_zone.setVisible(not drop_zone.isVisible())
            if drop_zone.isVisible():
                drop_zone.anchor_above_tray()
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            open_studio()

    tray.activated.connect(on_tray_activated)
    tray.show()
    drop_zone.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
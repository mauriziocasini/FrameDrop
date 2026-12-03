#!/usr/bin/env python
# -*- coding:utf-8 -*-
#
# Maurizio Casini
#
import os
from PySide6.QtCore import Qt, Signal, QRectF, QTimer, QPoint, QPointF
from PySide6.QtGui import QPainter, QPainterPath, QColor, QPen, QFont, QLinearGradient
from PySide6.QtWidgets import QWidget, QSystemTrayIcon

import FrameDrop.constants as constants
from FrameDrop.ffmpeg_worker import FFmpegProcessWorker, list_sequence_images
from FrameDrop.win_bars import get_sysbar_rect, get_systray_rect


class DropWidget(QWidget):
    """Widget circolare fissato sopra/sulla barra con anello di progresso e stop via click."""
    extraction_started = Signal(str)
    processing_state_changed = Signal(bool)
    progress_updated = Signal(int)
    position_changed = Signal(int, int)

    def __init__(self, tray_icon: QSystemTrayIcon, settings_getter):
        super().__init__()
        self.tray_icon = tray_icon
        self.get_settings = settings_getter
        self.worker: FFmpegProcessWorker | None = None

        rect = get_systray_rect()
        if not rect:
            self.diameter = 64
        else:
            _, top, _, bottom = rect
            self.diameter = max(40, bottom - top)

        self.setFixedSize(self.diameter, self.diameter)
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)

        self._hover = False
        self._is_exporting = False
        self._progress_value = 0
        self._status_text = "DROP"
        self._feedback_mode = None  # None | "cancelled" | "done" | "error"
        self._drag_offset: QPoint | None = None
        self._has_saved_position = False

        saved_position = self.get_settings().get("drop_zone_position")
        if (
            isinstance(saved_position, dict)
            and isinstance(saved_position.get("x"), int)
            and not isinstance(saved_position.get("x"), bool)
            and isinstance(saved_position.get("y"), int)
            and not isinstance(saved_position.get("y"), bool)
        ):
            self.move(saved_position["x"], saved_position["y"])
            self._has_saved_position = True
        else:
            self.anchor_above_tray()

        self.setToolTip("Drop media here. Drag to reposition.")

        self._anchor_timer = QTimer(self)
        self._anchor_timer.setInterval(500)
        self._anchor_timer.timeout.connect(self._keep_on_top)
        self._anchor_timer.start()

    def is_exporting(self) -> bool:
        return self._is_exporting

    def anchor_above_tray(self):
        rect = get_sysbar_rect()
        if not rect:
            return
        left, top, right, bottom = rect
        height = bottom - top
        center_x = left + (right - left) // 2
        x = center_x - self.width() // 2
        y = bottom - height - (self.height() - height) // 2
        self.move(x, y)
        self.raise_()
        self._has_saved_position = True
        self.position_changed.emit(x, y)

    def _keep_on_top(self):
        if self.isVisible():
            self.raise_()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._has_saved_position:
            self.anchor_above_tray()
        self.raise_()

    def _is_valid_drop_path(self, path: str) -> bool:
        if not path:
            return False
        if os.path.isdir(path):
            return len(list_sequence_images(path)) > 0
        return os.path.isfile(path) and path.lower().endswith(tuple(constants.INPUT_ALLOWED_VIDEO_FORMATS))

    def dragEnterEvent(self, event):
        if self._is_exporting:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls and self._is_valid_drop_path(urls[0].toLocalFile()):
                self._hover = True
                self.update()
                event.acceptProposedAction()
                return
        event.ignore()

    def dragLeaveEvent(self, event):
        self._hover = False
        self.update()

    def dropEvent(self, event):
        self._hover = False
        if self._is_exporting:
            self.update()
            return
        urls = event.mimeData().urls()
        if not urls:
            self.update()
            return
        dropped_path = urls[0].toLocalFile()
        if self._is_valid_drop_path(dropped_path):
            self.start_extraction(dropped_path)
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._is_exporting:
                self.cancel_extraction()
            else:
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        elif event.button() == Qt.MouseButton.RightButton and self.tray_icon.contextMenu():
            self.tray_icon.contextMenu().popup(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            self.raise_()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self._has_saved_position = True
            self.position_changed.emit(self.x(), self.y())

    def start_extraction(self, video_path: str):
        if self.worker and self.worker.isRunning():
            return

        cfg = self.get_settings()
        self.worker = FFmpegProcessWorker(video_path, cfg)
        self.worker.extraction_started.connect(self._on_started)
        self.worker.extraction_progress.connect(self._on_progress)
        self.worker.extraction_finished.connect(self._on_finished)
        self.worker.extraction_cancelled.connect(self._on_cancelled)
        self.worker.error.connect(self._on_error)
        self.worker.start()

    def cancel_extraction(self):
        if self.worker and self.worker.isRunning():
            self._status_text = "STOP"
            self._feedback_mode = "cancelled"
            self.update()
            self.worker.cancel()

    def _on_started(self, path: str):
        self._is_exporting = True
        self._feedback_mode = None
        self._progress_value = 0
        self._status_text = "0%"
        self.extraction_started.emit(path)
        self.processing_state_changed.emit(True)
        self.progress_updated.emit(0)
        self.update()
        self.update()

    def _on_progress(self, frame: int, frame_count: int):
        if not self._is_exporting:
            return
        if frame_count > 0:
            percent = min(100, round((frame / frame_count) * 100))
        else:
            percent = min(99, frame % 100)
        self._progress_value = percent
        self._status_text = f"{percent}%"
        self.progress_updated.emit(percent)
        self.update()

    def _on_cancelled(self, _target_out: str):
        self._is_exporting = False
        self._feedback_mode = "cancelled"
        self._status_text = "STOP"
        self.processing_state_changed.emit(False)
        self.update()

        cfg = self.get_settings()
        if cfg.get("notify", True):
            self.tray_icon.showMessage(
                "Process stopped",
                "Video processing was cancelled.",
                QSystemTrayIcon.MessageIcon.Warning,
                2500,
            )
        QTimer.singleShot(1800, self._reset_idle)

    def _on_finished(self, output_path: str, count: int):
        self._is_exporting = False
        self._feedback_mode = "done"
        self._progress_value = 100
        self._status_text = "OK"
        self.processing_state_changed.emit(False)
        self.progress_updated.emit(100)
        self.update()

        cfg = self.get_settings()
        if cfg.get("notify", True):
            self.tray_icon.showMessage(
                "Export complete",
                f"Exported {count} items to:\n{output_path}",
                QSystemTrayIcon.MessageIcon.Information,
                3500,
            )
        if cfg.get("open_folder", True):
            target_dir = output_path if os.path.isdir(output_path) else os.path.dirname(output_path)
            if target_dir and os.path.isdir(target_dir):
                os.startfile(target_dir)

        QTimer.singleShot(1800, self._reset_idle)

    def _on_error(self, msg: str):
        self._is_exporting = False
        self._feedback_mode = "error"
        self._progress_value = 0
        self._status_text = "ERR"
        self.processing_state_changed.emit(False)
        self.update()
        self.tray_icon.showMessage(
            "Export error",
            msg,
            QSystemTrayIcon.MessageIcon.Critical,
            4000,
        )
        QTimer.singleShot(2500, self._reset_idle)

    def _reset_idle(self):
        if not self._is_exporting:
            self._feedback_mode = None
            self._progress_value = 0
            self._status_text = "DROP"
            self.progress_updated.emit(0)
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Valori possibili: "circle" | "rounded_rect"
        shape_mode = getattr(self, "_shape_mode", "rounded_rect")
        corner_radius = float(getattr(self, "_corner_radius", 10.0))

        ring_width = 3.5
        pad = ring_width / 2.0
        rect = QRectF(pad, pad, self.width() - 2 * pad, self.height() - 2 * pad)

        if self._feedback_mode == "cancelled":
            bg_color = QColor(68, 28, 34, 240)
            track_color = QColor(120, 48, 58, 200)
            arc_color = QColor(243, 139, 168)
            text_color = QColor("#f38ba8")
        elif self._hover:
            bg_color = QColor(36, 52, 46, 235)
            track_color = QColor(65, 95, 78, 180)
            arc_color = QColor(166, 227, 161)
            text_color = QColor("#a6e3a1")
        elif self._is_exporting:
            bg_color = QColor(24, 26, 36, 235)
            track_color = QColor(55, 62, 82, 180)
            arc_color = QColor(137, 180, 250)
            text_color = QColor("#cdd6f4")
        else:
            bg_color = QColor(22, 24, 32, 165)
            track_color = QColor(70, 78, 102, 160)
            arc_color = QColor(137, 180, 250)
            text_color = QColor("#cdd6f4")

        # 1. Costruisci il path della forma per riempimento e inner shadow
        fill_path = QPainterPath()
        if shape_mode == "rounded_rect":
            fill_path.addRoundedRect(rect, corner_radius, corner_radius)
        else:
            fill_path.addEllipse(rect)

        # Sfondo base
        painter.fillPath(fill_path, bg_color)

        # 2. Inner shadow (clippata dentro la forma)
        painter.save()
        painter.setClipPath(fill_path)

        # Sfumatura verticale dall'alto verso il basso per profondita incassata
        top_grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        top_grad.setColorAt(0.0, QColor(0, 0, 0, 40))
        top_grad.setColorAt(0.28, QColor(0, 0, 0, 20))
        top_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillPath(fill_path, top_grad)

        # Anello/bordo d'ombra interno decentrato verso l'alto-sinistra
        shadow_steps = 4
        for i in range(shadow_steps):
            alpha = int(55 * (1.0 - i / shadow_steps))
            inset = i * 1.1
            # sh_rect = rect.adjusted(inset, inset + 1.2, -inset, -inset + 1.2)
            sh_rect = rect.adjusted(inset, inset, -inset, -inset)
            sh_pen = QPen(QColor(0, 0, 0, alpha), 1.6)
            painter.setPen(sh_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if shape_mode == "rounded_rect":
                r = max(0.0, corner_radius - inset)
                painter.drawRoundedRect(sh_rect, r, r)
            else:
                painter.drawEllipse(sh_rect)

        # Leggero highlight sul bordo inferiore interno per contrasto tattile
        rim_rect = rect.adjusted(1.0, 0.5, -1.0, -1.0)
        painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        if shape_mode == "rounded_rect":
            painter.drawRoundedRect(rim_rect, max(0.0, corner_radius - 1.0), max(0.0, corner_radius - 1.0))
        else:
            painter.drawEllipse(rim_rect)

        painter.restore()

        # 3. Traccia esterna e anello/perimetro di progresso
        track_pen = QPen(track_color, ring_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        prog_pen = QPen(arc_color, ring_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)

        if shape_mode == "rounded_rect":
            painter.setPen(track_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, corner_radius, corner_radius)

            if self._is_exporting and self._progress_value > 0:
                ratio = max(0.0, min(1.0, self._progress_value / 100.0))
                full_path = QPainterPath()
                full_path.addRoundedRect(rect, corner_radius, corner_radius)
                total_len = full_path.length()
                if total_len > 0:
                    prog_path = QPainterPath()
                    step = max(1.0, total_len / 360.0)
                    target_len = total_len * ratio
                    top_mid = QPointF(rect.center().x(), rect.top())

                    start_pct = 0.0
                    best_dist = float("inf")
                    for i in range(361):
                        pct = i / 360.0
                        pt = full_path.pointAtPercent(pct)
                        d = (pt.x() - top_mid.x()) ** 2 + (pt.y() - top_mid.y()) ** 2
                        if d < best_dist:
                            best_dist = d
                            start_pct = pct

                    samples = max(2, int(target_len / step))
                    for s in range(samples + 1):
                        frac = (s / samples) * ratio
                        cur_pct = (start_pct + frac) % 1.0
                        pt = full_path.pointAtPercent(cur_pct)
                        if s == 0:
                            prog_path.moveTo(pt)
                        else:
                            prog_path.lineTo(pt)

                    painter.setPen(prog_pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawPath(prog_path)
        else:
            painter.setPen(track_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(rect)

            if self._is_exporting and self._progress_value > 0:
                span_angle = -int((self._progress_value / 100.0) * 360 * 16)
                painter.setPen(prog_pen)
                painter.drawArc(rect, 90 * 16, span_angle)

        # 4. Testo centrale
        painter.setPen(text_color)
        font = QFont("Segoe UI", 7, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._status_text)
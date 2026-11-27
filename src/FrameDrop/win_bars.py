#!/usr/bin/env python
# -*- coding:utf-8 -*-
#
# Maurizio Casini
#
import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32


def _get_hwnd_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    if not hwnd:
        return None
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def get_sysbar_rect() -> tuple[int, int, int, int] | None:
    """Ritorna (left, top, right, bottom) della taskbar principale oppure None."""
    taskbar = user32.FindWindowW("Shell_TrayWnd", None)
    return _get_hwnd_rect(taskbar)


def get_sysbar_size() -> tuple[int, int] | None:
    """Ritorna (larghezza, altezza) della taskbar principale oppure None."""
    r = get_sysbar_rect()
    if not r:
        return None
    left, top, right, bottom = r
    return right - left, bottom - top


def get_systray_rect() -> tuple[int, int, int, int] | None:
    """Ritorna (left, top, right, bottom) della system tray oppure None."""
    taskbar = user32.FindWindowW("Shell_TrayWnd", None)
    if not taskbar:
        return None
    tray = user32.FindWindowExW(taskbar, None, "TrayNotifyWnd", None)
    return _get_hwnd_rect(tray)


def get_systray_size() -> tuple[int, int] | None:
    """Ritorna (larghezza, altezza) della system tray oppure None."""
    r = get_systray_rect()
    if not r:
        return None
    left, top, right, bottom = r
    return right - left, bottom - top
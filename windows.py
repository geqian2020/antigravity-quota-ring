"""The indicator only reads the host window's geometry and moves its own windows."""

import ctypes as C
from ctypes import wintypes as W
from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path


user32 = C.WinDLL("user32", use_last_error=True)
kernel32 = C.WinDLL("kernel32", use_last_error=True)
dwmapi = C.WinDLL("dwmapi", use_last_error=True)
POINTER_INT = C.c_ssize_t


class MonitorInfo(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


foreground = bind(user32, "GetForegroundWindow", W.HWND)
pid_of = bind(user32, "GetWindowThreadProcessId", W.DWORD, W.HWND, C.POINTER(W.DWORD))
is_minimized = bind(user32, "IsIconic", W.BOOL, W.HWND)
get_root = bind(user32, "GetAncestor", W.HWND, W.HWND, W.UINT)
get_rect = bind(user32, "GetWindowRect", W.BOOL, W.HWND, C.POINTER(W.RECT))
dwm_rect = bind(dwmapi, "DwmGetWindowAttribute", C.c_long, W.HWND, W.DWORD, C.c_void_p, W.DWORD)
dpi_for = bind(user32, "GetDpiForWindow", W.UINT, W.HWND)
monitor_for = bind(user32, "MonitorFromWindow", W.HANDLE, W.HWND, W.DWORD)
monitor_info = bind(user32, "GetMonitorInfoW", W.BOOL, W.HANDLE, C.POINTER(MonitorInfo))
get_style = bind(user32, "GetWindowLongPtrW" if C.sizeof(C.c_void_p) == 8 else "GetWindowLongW",
                 POINTER_INT, W.HWND, C.c_int)
set_style = bind(user32, "SetWindowLongPtrW" if C.sizeof(C.c_void_p) == 8 else "SetWindowLongW",
                 POINTER_INT, W.HWND, C.c_int, POINTER_INT)
position = bind(user32, "SetWindowPos", W.BOOL, W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT)
show_window = bind(user32, "ShowWindow", W.BOOL, W.HWND, C.c_int)
set_dpi_awareness = bind(user32, "SetProcessDpiAwarenessContext", W.BOOL, W.HANDLE)
key_state = bind(user32, "GetAsyncKeyState", C.c_short, C.c_int)
get_pointer = bind(user32, "GetCursorPos", W.BOOL, C.POINTER(W.POINT))
open_process = bind(kernel32, "OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
process_path = bind(kernel32, "QueryFullProcessImageNameW", W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD))
close_handle = bind(kernel32, "CloseHandle", W.BOOL, W.HANDLE)
create_mutex = bind(kernel32, "CreateMutexW", W.HANDLE, C.c_void_p, W.BOOL, W.LPCWSTR)

HOST_EXECUTABLE = Path(os.environ["LOCALAPPDATA"]) / "Programs/Antigravity/Antigravity.exe"
STYLE_EXTENDED = -20
STYLE_NO_ACTIVATE = 0x08000000
STYLE_TOOL_WINDOW = 0x80
STYLE_APP_WINDOW = 0x40000
TOPMOST = W.HWND(-1)
PLACE_WITHOUT_ACTIVATING = 0x0010 | 0x0040 | 0x0200


@dataclass(frozen=True)
class HostWindow:
    handle: int
    bounds: tuple[int, int, int, int]
    work_area: tuple[int, int, int, int]
    dpi: int

    def px(self, value):
        return round(value * self.dpi / 96)


def acquire_indicator():
    handle = create_mutex(None, False, "Local\\AntigravityQuotaIndicator")
    if not handle:
        raise C.WinError(C.get_last_error())
    if C.get_last_error() == 183:
        close_handle(handle)
        return None
    return handle


@lru_cache(maxsize=128)
def is_antigravity(pid):
    process = open_process(0x1000, False, pid)
    if not process:
        return False
    try:
        buffer = C.create_unicode_buffer(32768)
        length = W.DWORD(len(buffer))
        if not process_path(process, 0, buffer, C.byref(length)):
            return False
        return os.path.normcase(buffer.value) == os.path.normcase(str(HOST_EXECUTABLE))
    finally:
        close_handle(process)


def rect_values(rect):
    return rect.left, rect.top, rect.right, rect.bottom


def active_host(previous):
    active = foreground()
    if not active:
        return None
    pid = W.DWORD()
    pid_of(active, C.byref(pid))
    if pid.value == os.getpid():
        active = previous.handle if previous else None
    elif not is_antigravity(pid.value):
        return None
    if not active or is_minimized(active):
        return None
    bounds = W.RECT()
    if dwm_rect(active, 9, C.byref(bounds), C.sizeof(bounds)) != 0:
        if not get_rect(active, C.byref(bounds)):
            return None
    info = MonitorInfo(cbSize=C.sizeof(MonitorInfo))
    if not monitor_info(monitor_for(active, 2), C.byref(info)):
        return None
    left, top, right, bottom = rect_values(bounds)
    dpi = dpi_for(active) or 96
    if right - left < 240 or bottom - top < 90:
        return None
    return HostWindow(active, (left, top, right, bottom), rect_values(info.rcWork), dpi)


def prepare_window(widget):
    widget.update_idletasks()
    handle = get_root(widget.winfo_id(), 2)
    old = get_style(handle, STYLE_EXTENDED)
    set_style(handle, STYLE_EXTENDED, (old | STYLE_NO_ACTIVATE | STYLE_TOOL_WINDOW) & ~STYLE_APP_WINDOW)
    return handle


def place(handle, box):
    x, y, width, height = box
    position(handle, TOPMOST, x, y, width, height, PLACE_WITHOUT_ACTIVATING)


def pointer_over(*boxes):
    pointer = W.POINT()
    if not get_pointer(C.byref(pointer)):
        return True
    return any(x <= pointer.x < x + w and y <= pointer.y < y + h for x, y, w, h in boxes if w and h)

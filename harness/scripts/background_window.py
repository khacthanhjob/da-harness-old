"""Open Power BI Desktop behind the other windows, so that it never takes the screen from the person at work.

Desktop comes to the front while it starts, even when it is opened minimized: once with its start screen and once with
the report. Windows only allows that to a program that the person's own work started. So `start` lets a Windows service
(WMI) start it. `Guard` puts the new windows at the bottom, and returns the focus if one gets it after all, unless the
person chose that window. The window is not minimized, because a minimized window cannot be captured.
Used by desktop_bridge.py open.
"""
from __future__ import annotations

import base64
import csv
import ctypes
import io
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

PROGRAM = "PBIDesktop.exe"
SHOW_WITHOUT_FOCUS = 4
# The last flag: do not wait for a program that is busy starting.
BOTTOM, KEEP_PLACE_SIZE_AND_FOCUS = 1, 0x0001 | 0x0002 | 0x0010 | 0x4000
LEFT_BUTTON = 1
EXECUTABLE = 2  # what to ask about a file type
# After this many times a window may stay in front: then it is the person who wants to see it.
MOST_RETURNS = 2


class Windows:
    """The few Windows functions the guard needs."""

    def __init__(self) -> None:
        from ctypes import wintypes
        self.user, self.kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        self.dword = wintypes.DWORD
        handle = wintypes.HWND
        self.user.GetForegroundWindow.restype = self.user.GetShellWindow.restype = handle
        self.user.GetWindowThreadProcessId.argtypes = [handle, ctypes.POINTER(wintypes.DWORD)]
        self.user.SetWindowPos.argtypes = [handle, handle] + [ctypes.c_int] * 4 + [wintypes.UINT]
        self.user.SetForegroundWindow.argtypes = self.user.IsWindowVisible.argtypes = [handle]
        self.callback = ctypes.WINFUNCTYPE(wintypes.BOOL, handle, wintypes.LPARAM)
        self.user.EnumWindows.argtypes = [self.callback, wintypes.LPARAM]

    def owner(self, window: Optional[int]) -> int:
        pid = self.dword()
        self.user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return pid.value

    def foreground(self) -> Optional[int]:
        return self.user.GetForegroundWindow()

    def clicking(self) -> bool:
        return bool(self.user.GetAsyncKeyState(LEFT_BUTTON) & 0x8000)

    def shell(self) -> int:
        """Process id of the taskbar and the Alt+Tab view."""
        return self.owner(self.user.GetShellWindow())

    def visible(self) -> List[Tuple[int, int]]:
        """(window, process id) of every visible window."""
        found: List[Tuple[int, int]] = []

        def add(window: int, _: int) -> bool:
            if self.user.IsWindowVisible(window):
                found.append((window, self.owner(window)))
            return True

        self.user.EnumWindows(self.callback(add), 0)
        return found

    def programs(self) -> Set[int]:
        """Process ids of every running Power BI Desktop."""
        listed = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {PROGRAM}", "/FO", "CSV", "/NH"],
                                capture_output=True, text=True, errors="replace").stdout
        return {int(row[1]) for row in csv.reader(io.StringIO(listed)) if len(row) > 1 and row[1].isdigit()}

    def to_bottom(self, window: int) -> None:
        self.user.SetWindowPos(window, BOTTOM, 0, 0, 0, 0, KEEP_PLACE_SIZE_AND_FOCUS)

    def focus(self, window: int, instead_of: int) -> None:
        if self.user.SetForegroundWindow(window) and self.foreground() == window:
            return
        # Aside, because it waits for Desktop, which is busy starting.
        threading.Thread(target=self._focus_as_front, args=(window, instead_of), daemon=True).start()

    def _focus_as_front(self, window: int, instead_of: int) -> None:
        # Windows only lets the program in front pass the focus on, so act as part of it for a moment.
        own, other = self.kernel.GetCurrentThreadId(), self.user.GetWindowThreadProcessId(instead_of, None)
        self.user.AttachThreadInput(own, other, True)
        try:
            self.user.SetForegroundWindow(window)
        finally:
            self.user.AttachThreadInput(own, other, False)


class Guard:
    """Keeps windows of a Power BI Desktop that starts now behind the others. Call `tick()` often."""

    def __init__(self, windows: Any) -> None:
        self.windows = windows
        self.before = windows.programs()
        self.started: Set[int] = set()
        self.in_use: Optional[int] = None
        self.last: Optional[int] = None  # the window in front at the last look
        self.chosen: Set[int] = set()
        self.shell = windows.shell()
        self.returns: Dict[int, int] = {}
        self.placed: Set[int] = set()
        self.remember()

    def remember(self) -> None:
        front = self.windows.foreground()
        if front and self.windows.owner(front) not in self.started:
            self.last = front
            if self.windows.owner(front) != self.shell:
                self.in_use = front

    def look_for_programs(self) -> Set[int]:
        self.started = self.windows.programs() - self.before
        return self.started

    def tick(self) -> None:
        if not self.started:
            return self.remember()
        for window, pid in self.windows.visible():
            if pid in self.started and window not in self.placed:
                self.placed.add(window)
                self.windows.to_bottom(window)
        front = self.windows.foreground()
        if not front or self.windows.owner(front) not in self.started:
            return self.remember()
        new = front != self.last
        if new and (self.windows.clicking() or (self.last and self.windows.owner(self.last) == self.shell)):
            self.chosen.add(front)  # with the mouse, Alt+Tab or the taskbar
        self.last = front
        if front in self.chosen or self.returns.get(front, 0) >= MOST_RETURNS:
            return
        self.returns[front] = self.returns.get(front, 0) + 1
        if self.in_use:
            self.windows.focus(self.in_use, front)
        self.windows.to_bottom(front)


def program_for(suffix: str) -> Optional[str]:
    """The program that opens this kind of file; None if Windows has no path for it, as for a Store app."""
    size = ctypes.c_uint32(1024)
    path = ctypes.create_unicode_buffer(size.value)
    failed = ctypes.WinDLL("shlwapi").AssocQueryStringW(0, EXECUTABLE, suffix, None, path, ctypes.byref(size))
    return path.value if not failed and path.value.lower().endswith(PROGRAM.lower()) else None


def start_by_service(program: str, project: Path) -> bool:
    command = f'"{program}" "{project}"'.replace("'", "''")
    script = ("$ProgressPreference = 'SilentlyContinue'; "
              "$how = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly "
              f"-Property @{{ShowWindow = [uint16]{SHOW_WITHOUT_FOCUS}}}; "
              "(Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
              f"@{{CommandLine = '{command}'; ProcessStartupInformation = $how}}).ReturnValue")
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                                capture_output=True, text=True, errors="replace", timeout=60,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return False
    return result.stdout.strip() == "0"


def start(project: Path) -> None:
    """Open a .pbip file in Power BI Desktop."""
    if sys.platform != "win32":
        raise OSError("Power BI Desktop can only be opened on Windows")
    program = program_for(project.suffix)
    if program and start_by_service(program, project.resolve()):
        return
    # Can come to the front for a moment; the guard sends it back.
    os.startfile(project, "open", "", None, SHOW_WITHOUT_FOCUS)

"""Measure the X6's real report rate (= its polling rate while it moves).

The mouse cannot be asked for its settings, so the only way to know the
polling rate it really uses is to count its reports. Raw Input hands us a
copy of each one. Windows 11 throttles mouse input to background processes at
125 per second, so only reports that arrive while one of this process's
windows has the focus are counted - the settings window, while the user moves
the mouse over it. Windows only.
"""

from __future__ import annotations

import ctypes
import os
import threading
import time
from ctypes import wintypes as w

RATES = (125, 250, 500, 1000)


class RateMeter:
    def __init__(self, vid: int = 0x1D57) -> None:
        self.tag = f"VID_{vid:04X}"
        self.times: list[float] = []
        self.lock = threading.Lock()
        self.thread_id = None
        self.counting = False
        ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(ready,), name="ratemeter", daemon=True)
        self.thread.start()
        ready.wait(5)

    def _run(self, ready: threading.Event) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)

        class RID(ctypes.Structure):
            _fields_ = [("a", w.USHORT), ("b", w.USHORT), ("f", w.DWORD), ("h", w.HWND)]

        class HDR(ctypes.Structure):
            _fields_ = [("t", w.DWORD), ("s", w.DWORD), ("d", w.HANDLE), ("p", w.WPARAM)]

        class RAW(ctypes.Structure):
            _fields_ = [("h", HDR), ("x", ctypes.c_ubyte * 40)]

        user32.CreateWindowExW.restype = w.HWND
        user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + \
            [w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
        user32.GetRawInputData.argtypes = [w.HANDLE, w.UINT, w.LPVOID, ctypes.POINTER(w.UINT), w.UINT]
        user32.GetRawInputDeviceInfoW.argtypes = [w.HANDLE, w.UINT, w.LPVOID, ctypes.POINTER(w.UINT)]
        user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        hwnd = user32.CreateWindowExW(0, "STATIC", "shark-ratemeter", 0, 0, 0, 0, 0, None, None, None, None)
        rid = RID(0x01, 0x02, 0x100, hwnd)            # mouse, RIDEV_INPUTSINK
        user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RID))
        ready.set()
        mine, names = os.getpid(), {}
        buf, size, msg, pid = RAW(), w.UINT(), w.MSG(), w.DWORD()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x00FF and self.counting:
                size.value = ctypes.sizeof(buf)
                if user32.GetRawInputData(msg.lParam, 0x10000003, ctypes.byref(buf), ctypes.byref(size),
                                          ctypes.sizeof(HDR)) not in (0, 0xFFFFFFFF):
                    dev = buf.h.d or 0
                    if dev not in names:
                        n, nb = w.UINT(512), ctypes.create_unicode_buffer(512)
                        user32.GetRawInputDeviceInfoW(dev, 0x20000007, nb, ctypes.byref(n))
                        names[dev] = self.tag in nb.value.upper()
                    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
                    if names[dev] and pid.value == mine:
                        with self.lock:
                            self.times.append(time.perf_counter())
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.DestroyWindow(hwnd)

    def start(self) -> None:
        with self.lock:
            self.times = []
        self.counting = True

    def result(self) -> dict:
        """{"rate": reports/s in the busiest second, "hz": nearest setting or None, "reports": n}"""
        self.counting = False
        with self.lock:
            ts = list(self.times)
        best, j = 0, 0
        for i in range(len(ts)):
            while ts[i] - ts[j] > 1.0:
                j += 1
            best = max(best, i - j + 1)
        hz = min(RATES, key=lambda r: abs(r - best)) if len(ts) >= 60 else None
        return {"rate": best, "hz": hz, "reports": len(ts)}

    def close(self) -> None:
        if self.thread_id:
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)

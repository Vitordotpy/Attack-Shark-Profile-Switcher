"""Run the installed app as administrator without a UAC prompt every time (Windows).

Games started as administrator hide the keyboard and mouse from programs that
are not, so the profile shortcuts would not work inside them. The app
therefore runs elevated - through a Scheduled Task with "run with highest
privileges": creating the task asks UAC once, starting it afterwards does not.

Start-up, whether at login (HKCU Run key) or from a shortcut, goes:
    normal start -> task exists? -> start the task -> exit
    task start (--elevated-start) -> the elevated copy that keeps running
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import tempfile
from ctypes import wintypes as w
from xml.sax.saxutils import escape

import app_paths

log = logging.getLogger("switcher")

TASK_NAME = "Attack Shark (administrador)"
ELEVATED_FLAG = "--elevated-start"
SETUP_FLAG = "--setup-admin"
ERROR_CANCELLED = 1223


def supported() -> bool:
    return app_paths.IS_WINDOWS and app_paths.FROZEN


def is_admin() -> bool:
    if not app_paths.IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _schtasks(*args: str, timeout: float = 20) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, timeout=timeout,
                          creationflags=app_paths.CREATE_NO_WINDOW)


def task_exists() -> bool:
    try:
        return _schtasks("/Query", "/TN", TASK_NAME).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def create_task(exe: str) -> None:
    """Register the task (needs administrator). Raises OSError on failure."""
    user = os.environ.get("USERNAME", "")
    domain = os.environ.get("USERDOMAIN", "")
    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Starts Attack Shark as administrator, so its profile shortcuts also work in games run as administrator.</Description>
  </RegistrationInfo>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(domain + chr(92) + user if domain else user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>4</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(exe)}</Command>
      <Arguments>{ELEVATED_FLAG}</Arguments>
      <WorkingDirectory>{escape(os.path.dirname(exe))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""
    fd, path = tempfile.mkstemp(suffix=".xml")
    try:
        with os.fdopen(fd, "w", encoding="utf-16") as handle:
            handle.write(xml)
        result = _schtasks("/Create", "/TN", TASK_NAME, "/XML", path, "/F")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    if result.returncode != 0:
        raise OSError((result.stderr or result.stdout).strip() or "schtasks /Create failed")


def task_points_to(exe: str) -> bool:
    """Whether the task starts this very exe (a reinstall elsewhere would leave
    it pointing at a file that no longer exists)."""
    try:
        result = _schtasks("/Query", "/TN", TASK_NAME, "/XML")
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and escape(exe).lower() in result.stdout.lower()


def delete_task() -> None:
    try:
        _schtasks("/Delete", "/TN", TASK_NAME, "/F")
    except (OSError, subprocess.SubprocessError):
        pass


def run_task() -> bool:
    try:
        return _schtasks("/Run", "/TN", TASK_NAME).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", w.HWND),
                ("lpVerb", w.LPCWSTR), ("lpFile", w.LPCWSTR), ("lpParameters", w.LPCWSTR),
                ("lpDirectory", w.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", w.LPCWSTR), ("hkeyClass", w.HKEY),
                ("dwHotKey", w.DWORD), ("hIcon", w.HANDLE), ("hProcess", w.HANDLE)]


def run_as_admin(exe: str, params: str, wait: bool = True) -> int | None:
    """Start `exe params` through UAC. Exit code when waited for, 0 when not,
    None when the user said no (or it could not start)."""
    info = _SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040 | 0x00000400        # NOCLOSEPROCESS | FLAG_NO_UI
    info.lpVerb = "runas"
    info.lpFile = exe
    info.lpParameters = params
    info.lpDirectory = os.path.dirname(exe)
    info.nShow = 1
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        err = ctypes.get_last_error()
        if err != ERROR_CANCELLED:
            log.warning("could not start as administrator: error %d", err)
        return None
    if not info.hProcess:
        return 0
    kernel32 = ctypes.windll.kernel32
    try:
        if not wait:
            return 0
        kernel32.WaitForSingleObject(info.hProcess, 60_000)
        code = w.DWORD()
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return code.value
    finally:
        kernel32.CloseHandle(info.hProcess)


def relaunch_elevated() -> str:
    """Hand over to the elevated copy: "started", "declined" or "failed"."""
    exe = sys.executable
    if not task_points_to(exe):
        log.info("asking Windows for administrator rights (once) to create the start-up task")
        code = run_as_admin(exe, SETUP_FLAG)
        if code is None:
            return "declined"
        if code != 0 or not task_points_to(exe):
            log.warning("creating the administrator task failed (exit %s)", code)
            return "failed"
    if not run_task():
        log.warning("could not start the administrator task")
        return "failed"
    return "started"


def setup_task_main() -> int:
    """`Attack Shark.exe --setup-admin`, run through UAC."""
    if not is_admin():
        return 2
    try:
        create_task(sys.executable)
    except OSError as exc:
        log.warning("could not create the administrator task: %s", exc)
        return 1
    return 0


def self_elevate_or_none(args: list[str]) -> bool:
    """Re-run this program elevated with the same arguments (installer,
    uninstaller). True if the elevated copy took over."""
    params = subprocess.list2cmdline(args)
    return run_as_admin(sys.executable, params, wait=False) is not None

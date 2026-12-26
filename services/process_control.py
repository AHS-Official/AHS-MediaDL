"""Cross-platform helpers for starting and controlling external process trees."""

import ctypes
import os
import signal
import subprocess
import time
from ctypes import wintypes
from typing import Any, cast


def get_platform_popen_kwargs() -> dict[str, Any]:
    """Return subprocess options that isolate and hide external tools per platform."""
    if os.name == "nt":
        windows_subprocess = cast(Any, subprocess)
        startupinfo = windows_subprocess.STARTUPINFO()
        startupinfo.dwFlags |= windows_subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = windows_subprocess.SW_HIDE
        return {
            "startupinfo": startupinfo,
            "creationflags": windows_subprocess.CREATE_NO_WINDOW,
        }
    if os.name == "posix":
        return {"start_new_session": True}
    return {}


def _apply_windows_process_action(process: subprocess.Popen, action: str) -> None:
    """Apply an NT process action while always releasing its process handle."""
    windows_ctypes = cast(Any, ctypes)
    kernel32 = windows_ctypes.windll.kernel32
    ntdll = windows_ctypes.windll.ntdll

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    native_action = getattr(ntdll, action)
    native_action.argtypes = [wintypes.HANDLE]
    native_action.restype = ctypes.c_ulong

    handle = kernel32.OpenProcess(0x1F0FFF, False, process.pid)
    if not handle:
        return
    try:
        native_action(handle)
    finally:
        kernel32.CloseHandle(handle)


def suspend_process_tree(process: subprocess.Popen) -> None:
    """Suspend an external process on Windows or its isolated group on POSIX."""
    if os.name == "posix":
        os.killpg(process.pid, signal.SIGSTOP)
    elif os.name == "nt":
        _apply_windows_process_action(process, "NtSuspendProcess")
    else:
        raise NotImplementedError("Process suspension is not supported on this platform")


def resume_process_tree(process: subprocess.Popen) -> None:
    """Resume an external process on Windows or its isolated group on POSIX."""
    if os.name == "posix":
        os.killpg(process.pid, signal.SIGCONT)
    elif os.name == "nt":
        _apply_windows_process_action(process, "NtResumeProcess")
    else:
        raise NotImplementedError("Process resumption is not supported on this platform")


def terminate_process_tree(
    process: subprocess.Popen,
    *,
    force: bool = False,
    timeout: float = 2.0,
) -> None:
    """Signal an isolated POSIX process group or terminate a Windows process tree."""
    if os.name == "posix":
        os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
    elif os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
            timeout=timeout,
        )
    elif force:
        process.kill()
    else:
        process.terminate()


def process_group_exists(process_group_id: int) -> bool:
    """Return whether a POSIX process group still has members."""
    if os.name != "posix":
        return False
    try:
        os.killpg(process_group_id, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def wait_for_process_group_exit(
    process_group_id: int,
    timeout: float,
    process: subprocess.Popen | None = None,
) -> bool:
    """Wait until every member of a POSIX process group has exited."""
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        if process is not None:
            process.poll()  # Reap the group leader when it exits.
        if not process_group_exists(process_group_id):
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(0.05, remaining))


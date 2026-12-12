"""Per-user Windows Task Scheduler integration. No service or password needed."""

import ntpath
import os
import re
import subprocess
from datetime import datetime, timedelta


# PowerShell handles only the Windows COM interface. Program paths and arguments
# are passed as data, never interpolated into PowerShell or cmd.exe source.
_CONNECT = r"""
$ErrorActionPreference = 'Stop'
$user = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = 'MiyousheDaily-' + $user.User.Value
$service = New-Object -ComObject Schedule.Service
$service.Connect()
$folder = $service.GetFolder('\')
"""

_LOOKUP = r"""
$existing = $null
try { $existing = $folder.GetTask($name) }
catch {
    # HRESULT_FROM_WIN32(ERROR_FILE_NOT_FOUND)
    if ($_.Exception.GetBaseException().HResult -ne -2147024894) { throw }
}
if ($existing -and $existing.Definition.RegistrationInfo.Source -ne 'MiyousheDaily') {
    exit 11
}
"""

_DEFINITION = r"""
$task = $service.NewTask(0)
$task.RegistrationInfo.Source = 'MiyousheDaily'
$task.RegistrationInfo.Description = $env:MYS_DESCRIPTION
$task.Principal.UserId = $user.Name
$task.Principal.LogonType = 3  # InteractiveToken
$task.Principal.RunLevel = 0   # LeastPrivilege
$task.Settings.StartWhenAvailable = $true
$task.Settings.DisallowStartIfOnBatteries = $false
$task.Settings.StopIfGoingOnBatteries = $false
$task.Settings.MultipleInstances = 2  # IgnoreNew
$task.Settings.ExecutionTimeLimit = 'PT15M'

$daily = $task.Triggers.Create(2)
$daily.StartBoundary = $env:MYS_START
$daily.DaysInterval = 1
$login = $task.Triggers.Create(9)
$login.UserId = $user.Name
$login.Delay = 'PT30S'

$action = $task.Actions.Create(0)
$action.Path = $env:MYS_PROGRAM
$action.Arguments = [string]$env:MYS_ARGS
$action.WorkingDirectory = $env:MYS_CWD
"""

_REGISTER = r"""
# TASK_CREATE_OR_UPDATE, TASK_LOGON_INTERACTIVE_TOKEN
$null = $folder.RegisterTaskDefinition($name, $task, 6, $user.Name, $null, 3, $null)
"""


def _run(script: str, **settings: str) -> bool:
    executable = ntpath.join(
        os.environ.get("SystemRoot", r"C:\Windows"),
        r"System32\WindowsPowerShell\v1.0\powershell.exe",
    )
    try:
        result = subprocess.run(
            [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            env={**os.environ, **settings},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=20,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Windows 任务计划程序响应超时，请稍后重试。") from exc
    except OSError as exc:
        raise RuntimeError("无法启动 Windows PowerShell，请检查系统环境。") from exc
    if result.returncode == 11:
        raise RuntimeError("存在同名的其他任务，已保留原任务。")
    if result.returncode not in (0, 10):
        raise RuntimeError("无法访问 Windows 任务计划程序，请检查服务状态和当前账户权限。")
    return result.returncode == 0


def install(command: list[str], time_hm: str = "09:00") -> None:
    """Register a daily local-time trigger and a trigger for this user's logon."""
    if not isinstance(time_hm, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", time_hm):
        raise RuntimeError("请使用 24 小时制时间，例如 09:00。")
    if (
        not isinstance(command, list)
        or not command
        or not all(isinstance(arg, str) and "\0" not in arg for arg in command)
        or not ntpath.isabs(command[0])
    ):
        raise RuntimeError("请提供完整的程序路径和有效的启动参数。")
    now = datetime.now()
    hour, minute = map(int, time_hm.split(":"))
    start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if start <= now:
        start += timedelta(days=1)

    work_dir = ntpath.dirname(command[0])
    if len(command) > 1 and ntpath.isabs(command[1]) and command[1].lower().endswith((".py", ".pyw")):
        work_dir = ntpath.dirname(command[1])
    _run(
        _CONNECT + _LOOKUP + _DEFINITION + _REGISTER,
        MYS_DESCRIPTION="米游社每日签到，登录 Windows 后自动检查当天进度。",
        MYS_PROGRAM=command[0],
        MYS_ARGS=subprocess.list2cmdline(command[1:]),
        MYS_CWD=work_dir,
        MYS_START=start.isoformat(timespec="seconds"),
    )


def uninstall() -> None:
    """Remove only this user's task, tolerating an already absent task."""
    _run(_CONNECT + _LOOKUP + "if ($existing) { $folder.DeleteTask($name, 0) }")


def is_installed() -> bool:
    """Return whether the current user's task exists and is enabled."""
    return _run(_CONNECT + _LOOKUP + "if (-not $existing -or -not $existing.Enabled) { exit 10 }")

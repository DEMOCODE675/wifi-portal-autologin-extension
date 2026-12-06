"""Built-in Windows Task Scheduler registration for both Python and frozen EXE runs."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

TASK_FOLDER = "\\WifiAutoLogin"
TRAY_TASK_NAME = f"{TASK_FOLDER}\\WifiAutoLogin-Tray"
NET_TASK_NAME = f"{TASK_FOLDER}\\WifiAutoLogin-OnNetworkConnect"
WAKE_TASK_NAME = f"{TASK_FOLDER}\\WifiAutoLogin-OnWake"

_NET_SUBSCRIPTION = (
    '<QueryList><Query Id="0" Path="Microsoft-Windows-NetworkProfile/Operational">'
    '<Select Path="Microsoft-Windows-NetworkProfile/Operational">'
    "*[System[(EventID=10000)]]</Select></Query></QueryList>"
)

_WAKE_SUBSCRIPTION = (
    '<QueryList><Query Id="0" Path="System"><Select Path="System">'
    "*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and (EventID=1)]]"
    "</Select></Query></QueryList>"
)


def current_windows_user() -> str:
    """Return DOMAIN\\USERNAME (or USERNAME) for Task Scheduler Principal/LogonTrigger."""
    username = os.environ.get("USERNAME", "")
    domain = os.environ.get("USERDOMAIN", "")
    if domain and username:
        return f"{domain}\\{username}"
    return username


def resolve_launch_command(flag: str) -> tuple[str, str, str]:
    """Return (executable, arguments, working_dir) for source or frozen EXE mode."""
    if getattr(sys, "frozen", False):
        exe_path = Path(sys.executable).resolve()
        return str(exe_path), flag, str(exe_path.parent)

    py_path = Path(sys.executable).resolve()
    pyw_path = py_path.with_name("pythonw.exe")
    executable = str(pyw_path if pyw_path.exists() else py_path)
    repo_root = str(Path(__file__).resolve().parent.parent)
    return executable, f"-m agent.main {flag}", repo_root


def build_task_xml(
    *,
    description: str,
    trigger_xml: str,
    executable: str,
    arguments: str,
    working_dir: str,
    execution_time_limit: str,
    multiple_instances: str,
    user_id: str | None = None,
) -> str:
    """Build a Windows Task Scheduler 1.2 XML definition safely."""
    principal_user = escape(user_id if user_id is not None else current_windows_user())
    return (
        '<?xml version="1.0" encoding="UTF-16"?>\n'
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
        "  <RegistrationInfo>\n"
        f"    <Description>{escape(description)}</Description>\n"
        "  </RegistrationInfo>\n"
        "  <Triggers>\n"
        f"    {trigger_xml}\n"
        "  </Triggers>\n"
        "  <Principals>\n"
        '    <Principal id="Author">\n'
        f"      <UserId>{principal_user}</UserId>\n"
        "      <LogonType>InteractiveToken</LogonType>\n"
        "      <RunLevel>LeastPrivilege</RunLevel>\n"
        "    </Principal>\n"
        "  </Principals>\n"
        "  <Settings>\n"
        f"    <MultipleInstancesPolicy>{escape(multiple_instances)}</MultipleInstancesPolicy>\n"
        "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\n"
        "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\n"
        "    <AllowHardTerminate>true</AllowHardTerminate>\n"
        "    <StartWhenAvailable>true</StartWhenAvailable>\n"
        "    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\n"
        "    <AllowStartOnDemand>true</AllowStartOnDemand>\n"
        "    <Enabled>true</Enabled>\n"
        "    <Hidden>false</Hidden>\n"
        f"    <ExecutionTimeLimit>{escape(execution_time_limit)}</ExecutionTimeLimit>\n"
        "  </Settings>\n"
        "  <Actions Context=\"Author\">\n"
        "    <Exec>\n"
        f"      <Command>{escape(executable)}</Command>\n"
        f"      <Arguments>{escape(arguments)}</Arguments>\n"
        f"      <WorkingDirectory>{escape(working_dir)}</WorkingDirectory>\n"
        "    </Exec>\n"
        "  </Actions>\n"
        "</Task>\n"
    )


def _run_schtasks(args: list[str]) -> subprocess.CompletedProcess[str]:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        ["schtasks.exe", *args],
        capture_output=True,
        text=True,
        timeout=15.0,
        creationflags=creationflags,
        check=False,
    )


def is_autostart_enabled() -> bool:
    """Return True if the WifiAutoLogin tray scheduled task exists."""
    proc = _run_schtasks(["/Query", "/TN", TRAY_TASK_NAME])
    return proc.returncode == 0


def install_autostart() -> None:
    """Register logon, network-connect, and wake scheduled tasks."""
    user_id = current_windows_user()
    tray_exe, tray_args, tray_cwd = resolve_launch_command("--tray")
    once_exe, once_args, once_cwd = resolve_launch_command("--once")

    logon_trigger = (
        "<LogonTrigger>"
        "<Enabled>true</Enabled>"
        f"<UserId>{escape(user_id)}</UserId>"
        "</LogonTrigger>"
    )
    net_trigger = (
        "<EventTrigger>"
        "<Enabled>true</Enabled>"
        f"<Subscription>{escape(_NET_SUBSCRIPTION)}</Subscription>"
        "</EventTrigger>"
    )
    wake_trigger = (
        "<EventTrigger>"
        "<Enabled>true</Enabled>"
        f"<Subscription>{escape(_WAKE_SUBSCRIPTION)}</Subscription>"
        "</EventTrigger>"
    )

    specs = [
        (
            TRAY_TASK_NAME,
            build_task_xml(
                description="Starts the WifiAutoLogin tray agent on Windows logon.",
                trigger_xml=logon_trigger,
                executable=tray_exe,
                arguments=tray_args,
                working_dir=tray_cwd,
                execution_time_limit="PT0S",
                multiple_instances="IgnoreNew",
                user_id=user_id,
            ),
        ),
        (
            NET_TASK_NAME,
            build_task_xml(
                description="Triggers captive portal login check on network connect.",
                trigger_xml=net_trigger,
                executable=once_exe,
                arguments=once_args,
                working_dir=once_cwd,
                execution_time_limit="PT2M",
                multiple_instances="Queue",
                user_id=user_id,
            ),
        ),
        (
            WAKE_TASK_NAME,
            build_task_xml(
                description="Triggers captive portal login check when waking from sleep.",
                trigger_xml=wake_trigger,
                executable=once_exe,
                arguments=once_args,
                working_dir=once_cwd,
                execution_time_limit="PT2M",
                multiple_instances="Queue",
                user_id=user_id,
            ),
        ),
    ]

    for task_name, xml_content in specs:
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-16",
                suffix=".xml",
                delete=False,
            ) as tmp:
                tmp.write(xml_content)
                tmp_path = Path(tmp.name)

            proc = _run_schtasks(["/Create", "/TN", task_name, "/XML", str(tmp_path), "/F"])
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout).strip()
                raise RuntimeError(f"Failed to register {task_name}: {detail}")
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)


def uninstall_autostart() -> None:
    """Remove all WifiAutoLogin Task Scheduler entries if present."""
    for task_name in (TRAY_TASK_NAME, NET_TASK_NAME, WAKE_TASK_NAME):
        _run_schtasks(["/Delete", "/TN", task_name, "/F"])

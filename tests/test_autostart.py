"""Unit tests for built-in Windows Task Scheduler XML generation and launch resolution."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from agent.autostart import build_task_xml, resolve_launch_command


def test_resolve_launch_command_frozen_vs_source() -> None:
    expected_root = str(Path(__file__).resolve().parent.parent)
    with (
        patch.object(sys, "frozen", True, create=True),
        patch.object(sys, "executable", r"C:\Apps\WifiAutoLogin.exe"),
    ):
        exe, args, cwd = resolve_launch_command("--tray")
        assert exe.lower().endswith("wifiautologin.exe")
        assert args == "--tray"
        assert cwd.lower() == r"c:\apps"

    with patch.object(sys, "frozen", False, create=True):
        exe, args, cwd = resolve_launch_command("--once")
        assert exe.lower().endswith(("python.exe", "pythonw.exe"))
        assert args == "-m agent.main --once"
        assert cwd == expected_root


def test_build_task_xml_escapes_and_parses() -> None:
    xml_str = build_task_xml(
        description="Test & Escape <Task>",
        trigger_xml="<LogonTrigger><Enabled>true</Enabled></LogonTrigger>",
        executable=r"C:\My & Folder\WifiAutoLogin.exe",
        arguments="--tray",
        working_dir=r"C:\My & Folder",
        execution_time_limit="PT0S",
        multiple_instances="IgnoreNew",
        user_id="PC\\Alice",
    )
    root = ET.fromstring(xml_str.split("\n", 1)[1])
    assert root.tag.endswith("Task")
    assert "Test &amp; Escape &lt;Task&gt;" in xml_str
    assert "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>" in xml_str

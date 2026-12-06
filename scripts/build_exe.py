"""Build a standalone Windows executable (dist/WifiAutoLogin.exe) via PyInstaller."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.generate_icons import render_wifi_badge  # noqa: E402

BUILD_DIR = ROOT_DIR / "build"
DIST_DIR = ROOT_DIR / "dist"


def build_ico(ico_path: Path) -> Path:
    """Create a multi-resolution Windows .ico icon from the badge renderer."""
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    base = render_wifi_badge(256)
    base.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return ico_path


def build_exe() -> Path:
    """Invoke PyInstaller to produce dist/WifiAutoLogin.exe."""
    ico_path = build_ico(BUILD_DIR / "app.ico")
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "WifiAutoLogin",
        "--icon",
        str(ico_path),
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR / "pyinstaller"),
        "--specpath",
        str(BUILD_DIR),
        "--hidden-import",
        "pystray._win32",
        "--collect-submodules",
        "pystray",
        str(ROOT_DIR / "agent" / "main.py"),
    ]
    subprocess.run(cmd, check=True)
    exe_path = DIST_DIR / "WifiAutoLogin.exe"
    if not exe_path.exists():
        raise FileNotFoundError(f"Expected EXE was not created: {exe_path}")
    return exe_path


if __name__ == "__main__":
    out = build_exe()
    print(f"Built standalone executable: {out}")

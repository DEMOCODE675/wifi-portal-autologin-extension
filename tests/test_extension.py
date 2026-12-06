"""Validation checks for the Chrome/Edge Manifest V3 extension and packaging."""

from __future__ import annotations

import json
import re
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

from scripts.package_extension import package_extension

EXT_DIR = Path(__file__).resolve().parent.parent / "extension"


def test_manifest_v3_and_icons_valid() -> None:
    manifest_path = EXT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    for perm in ("tabs", "storage", "alarms", "notifications", "scripting"):
        assert perm in manifest["permissions"]
    assert "<all_urls>" not in manifest.get("host_permissions", [])
    assert "optional_host_permissions" in manifest

    for size_str, rel_path in manifest["icons"].items():
        icon_file = EXT_DIR / rel_path
        assert icon_file.exists(), f"Missing icon: {icon_file}"
        with Image.open(icon_file) as im:
            assert im.size == (int(size_str), int(size_str))

    for _size_str, rel_path in manifest["action"]["default_icon"].items():
        assert (EXT_DIR / rel_path).exists()


def test_popup_html_csp_compliant() -> None:
    html = (EXT_DIR / "popup" / "popup.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html, re.IGNORECASE)
    assert not re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE)
    assert '<meta name="color-scheme" content="light dark">' in html
    assert 'id="clear-btn"' in html


def test_package_extension_creates_clean_zip(tmp_path: Path) -> None:
    zip_out = package_extension(tmp_path / "ext.zip")
    assert zip_out.exists()
    with ZipFile(zip_out, "r") as zf:
        names = set(zf.namelist())
    assert "manifest.json" in names
    assert "background/service-worker.js" in names
    assert "content/portal-autofill.js" in names
    assert "popup/popup.html" in names
    assert "icons/icon-128.png" in names
    assert all(not name.startswith("agent/") for name in names)

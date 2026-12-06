"""Package the Chrome/Edge extension directory into a clean distributable ZIP."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT_DIR = Path(__file__).resolve().parent.parent
EXT_DIR = ROOT_DIR / "extension"
DEFAULT_ZIP_PATH = ROOT_DIR / "dist" / "wifi-portal-autologin-extension.zip"


def package_extension(output_zip: Path = DEFAULT_ZIP_PATH) -> Path:
    """Create a ZIP containing only the extension bundle files."""
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output_zip, "w", compression=ZIP_DEFLATED) as zf:
        for file_path in sorted(EXT_DIR.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(EXT_DIR)
            if rel.name.startswith("."):
                continue
            zf.write(file_path, arcname=rel.as_posix())
    return output_zip


if __name__ == "__main__":
    zip_path = package_extension()
    print(f"Created extension archive: {zip_path}")

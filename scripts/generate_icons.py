"""Generate PNG icons for the Chrome/Edge extension and Windows tray."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

EXTENSION_ICONS_DIR = Path(__file__).resolve().parent.parent / "extension" / "icons"


def render_wifi_badge(
    size: int,
    bg_color: str = "#2563EB",
    fg_color: str = "#FFFFFF",
) -> Image.Image:
    """Render a clean rounded-square Wi-Fi signal icon at the requested pixel size."""
    scale = 4
    hi = size * scale
    img = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    margin = max(2, hi // 16)
    draw.rounded_rectangle(
        [margin, margin, hi - margin, hi - margin],
        radius=hi // 4,
        fill=bg_color,
    )

    cx = hi // 2
    cy = int(hi * 0.72)
    stroke = max(4, hi // 11)

    for radius_ratio in (0.48, 0.31):
        r = int(hi * radius_ratio)
        draw.arc(
            [cx - r, cy - r, cx + r, cy + r],
            start=225,
            end=315,
            fill=fg_color,
            width=stroke,
        )

    dot_r = max(3, hi // 13)
    draw.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=fg_color)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def generate_extension_icons(output_dir: Path = EXTENSION_ICONS_DIR) -> list[Path]:
    """Generate 16x16, 48x48, and 128x128 extension icons."""
    output_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    for size in (16, 48, 128):
        out_path = output_dir / f"icon-{size}.png"
        render_wifi_badge(size).save(out_path, format="PNG")
        generated.append(out_path)
    return generated


if __name__ == "__main__":
    paths = generate_extension_icons()
    for path in paths:
        print(f"Generated {path}")

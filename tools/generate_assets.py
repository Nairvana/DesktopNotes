"""Generate SVG icons, app PNGs and the Windows .ico.

Run from the project root:  python tools/generate_assets.py
Requires PySide6 and Pillow (development dependencies).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "desktop_notes" / "resources"
ICONS = RES / "icons"

SVG_HEAD = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
    'stroke-linejoin="round">'
)

ICON_BODIES = {
    "pen": '<path d="M4 20l4.5-1 10-10a2.1 2.1 0 0 0-3-3l-10 10L4 20z"/><path d="M13.5 6.5l4 4"/>',
    "highlighter": '<path d="M5 15l4 4 9-9-4-4-9 9z"/><path d="M4 20h6"/><path d="M14 5l5 5"/>',
    "eraser": (
        '<path d="M6 16l7-7a2 2 0 0 1 3 0l3 3a2 2 0 0 1 0 3l-5 5H8l-2-2a1.4 1.4 0 0 1 0-2z"/>'
        '<path d="M10 20h10"/>'
    ),
    "line": (
        '<path d="M5 19L19 5"/><circle cx="5" cy="19" r="1.4" fill="currentColor" stroke="none"/>'
        '<circle cx="19" cy="5" r="1.4" fill="currentColor" stroke="none"/>'
    ),
    "rect": '<rect x="4" y="6" width="16" height="12" rx="2"/>',
    "ellipse": '<ellipse cx="12" cy="12" rx="8.5" ry="6.5"/>',
    "arrow": '<path d="M5 19L19 5"/><path d="M11 5h8v8"/>',
    "text": '<path d="M5 6h14M12 6v13M9 19h6"/>',
    "laser": '<path d="M13 3L5 14h6l-1 7 9-12h-6V3z"/>',
    "undo": (
        '<path d="M9 7H5V3"/><path d="M5 7c3-3 7-4 10-2 4 2 5 7 2 10-2 2-5 3-8 2"/>'
    ),
    "redo": (
        '<path d="M15 7h4V3"/><path d="M19 7c-3-3-7-4-10-2-4 2-5 7-2 10 2 2 5 3 8 2"/>'
    ),
    "trash": (
        '<path d="M4 7h16M9 7V4h6v3M7 7l1 13h8l1-13M10 11v6M14 11v6"/>'
    ),
    "copy": (
        '<rect x="8" y="8" width="11" height="11" rx="2"/>'
        '<path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>'
    ),
    "save": '<path d="M5 4h11l3 3v13H5V4z"/><path d="M8 4v6h8V4M8 20v-6h8v6"/>',
    "camera": (
        '<path d="M4 8h3l2-3h6l2 3h3v11H4V8z"/><circle cx="12" cy="13" r="3.5"/>'
    ),
    "click_through": (
        '<path d="M9 11V6a2 2 0 0 1 4 0v5"/><path d="M13 11V9a2 2 0 0 1 4 0v3"/>'
        '<path d="M17 12a2 2 0 0 1 3 1.7V16c0 4-3 5-6 5h-1c-2 0-3-1-4-3l-2-3a1.6 1.6 0 0 1 2.5-2L11 15"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>'
    ),
    "hide": (
        '<path d="M3 12s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6z"/><path d="M4 4l16 16"/>'
    ),
    "notebook": (
        '<path d="M6 4h12a2 2 0 0 1 2 2v14H8a2 2 0 0 1-2-2V4z"/>'
        '<path d="M6 4v16M10 8h6M10 12h6"/>'
    ),
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="M16 16l4 4"/>',
    "zoom_in": '<circle cx="11" cy="11" r="6"/><path d="M16 16l4 4M8 11h6M11 8v6"/>',
    "zoom_out": '<circle cx="11" cy="11" r="6"/><path d="M16 16l4 4M8 11h6"/>',
    "fit": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "grip": (
        '<circle cx="9" cy="7" r="1.3" fill="currentColor" stroke="none"/>'
        '<circle cx="15" cy="7" r="1.3" fill="currentColor" stroke="none"/>'
        '<circle cx="9" cy="12" r="1.3" fill="currentColor" stroke="none"/>'
        '<circle cx="15" cy="12" r="1.3" fill="currentColor" stroke="none"/>'
        '<circle cx="9" cy="17" r="1.3" fill="currentColor" stroke="none"/>'
        '<circle cx="15" cy="17" r="1.3" fill="currentColor" stroke="none"/>'
    ),
    "export": (
        '<path d="M12 15V4M8 8l4-4 4 4"/><path d="M4 14v5h16v-5"/>'
    ),
    "chevron_down": '<path d="M6 9l6 6 6-6"/>',
    "check": '<path d="M5 12l5 5L20 7"/>',
    "image": (
        '<rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9" cy="10" r="1.5"/>'
        '<path d="M4 17l5-5 4 4 3-3 4 4"/>'
    ),
}

APP_ICON = """<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="bg" x1="20" y1="16" x2="236" y2="244" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#A855F7"/>
      <stop offset="0.52" stop-color="#7719AA"/>
      <stop offset="1" stop-color="#3C0F58"/>
    </linearGradient>
    <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="8" stdDeviation="8" flood-color="#2A0845" flood-opacity="0.32"/>
    </filter>
  </defs>
  <rect x="16" y="16" width="224" height="224" rx="54" fill="url(#bg)" filter="url(#shadow)"/>
  <rect x="60" y="58" width="136" height="140" rx="18" fill="#FFFFFF" fill-opacity="0.18"/>
  <path d="M82 92h92M82 124h68M82 156h48" stroke="#FFFFFF" stroke-opacity="0.92"
        stroke-width="13" stroke-linecap="round"/>
  <path d="M94 194c26-36 54-38 82-4" fill="none" stroke="#F3E8FF" stroke-width="12"
        stroke-linecap="round"/>
  <circle cx="176" cy="190" r="7" fill="#F0ABFC"/>
</svg>
"""


def write_svgs() -> None:
    ICONS.mkdir(parents=True, exist_ok=True)
    for name, body in ICON_BODIES.items():
        (ICONS / f"{name}.svg").write_text(SVG_HEAD + body + "</svg>\n", encoding="utf-8")
    (RES / "app_icon.svg").write_text(APP_ICON, encoding="utf-8")


def render_icons() -> None:
    from PySide6.QtCore import QByteArray, QRectF
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    _app = QGuiApplication.instance() or QGuiApplication([])
    svg = APP_ICON.encode("utf-8")
    renderer = QSvgRenderer(QByteArray(svg))
    png_paths = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        path = RES / f"app_{size}.png"
        image.save(str(path), "PNG")
        png_paths.append(path)
    try:
        from PIL import Image

        ico_source = RES / "app_256.png"
        image = Image.open(ico_source)
        image.save(
            RES / "app.ico",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
    except Exception as exc:
        print(f"ICO generation skipped: {exc}", file=sys.stderr)


def main() -> int:
    write_svgs()
    render_icons()
    print(f"Assets written to {RES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Drawings of the home page: inline SVG, decorative (aria-hidden), animated by
`style.css`. Every figure they show comes from the caller (computed or committed);
nothing here holds data."""

from __future__ import annotations

from html import escape

AUDIENCE_COLOURS = {
    "people": "#d7141a",
    "business": "#3f7fc4",
    "sciences": "#e8a317",
    "tools": "#7a8699",
}


def _svg(view: str, body: str, cls: str) -> str:
    return (
        f'<svg class="{cls}" viewBox="{view}" aria-hidden="true" focusable="false" '
        f'xmlns="http://www.w3.org/2000/svg">{body}</svg>'
    )


# --------------------------------------------------------------------------- icons

ICONS = {
    # 24x24 line icons, drawn with currentColor
    "people": '<circle cx="9" cy="8" r="3.2"/><path d="M3 19c.6-3.3 3-5 6-5s5.4 1.7 6 5"/><circle cx="17" cy="9" r="2.4"/><path d="M15.5 14.2c2.6-.2 4.8 1.2 5.5 4.3"/>',
    "business": '<rect x="4" y="3" width="10" height="18" rx="1.5"/><path d="M14 9h5.5a1 1 0 0 1 1 1v11H14"/><path d="M7 7h1M10 7h1M7 11h1M10 11h1M7 15h1M10 15h1M17 13h1M17 17h1"/>',
    "sciences": '<path d="M9 3h6M10 3v6l-5.2 9A2 2 0 0 0 6.5 21h11a2 2 0 0 0 1.7-3L14 9V3"/><path d="M7.5 15h9"/>',
    "tools": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M9 9v11M15 9v11"/>',
    "payroll": '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.6"/><path d="M6 9.5v5M18 9.5v5"/>',
    "send": '<path d="M4 12 20 4l-4 16-4-7z"/><path d="M12 13l8-9"/>',
    "vat": '<path d="M5 3h14v18l-3-2-2 2-2-2-2 2-2-2-3 2z"/><path d="M9 9l6 6M9.5 15h0M14.5 9h0"/><circle cx="9.5" cy="9.5" r="1"/><circle cx="14.5" cy="14.5" r="1"/>',
    "notice": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/><path d="M9 15l2 2 4-4"/>',
    "days": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4M7 14h2M11 14h2M15 14h2M7 17.5h2M11 17.5h2"/>',
    "lab": '<path d="M9 3h6M10 3v6l-5.2 9A2 2 0 0 0 6.5 21h11a2 2 0 0 0 1.7-3L14 9V3"/><circle cx="10" cy="16" r="1"/><circle cx="14" cy="17.5" r="1.2"/>',
    "iban": '<rect x="2.5" y="6" width="19" height="13" rx="2"/><path d="M2.5 10h19M6 15h4"/>',
    "sovereign": '<path d="M3 20l6-10 3.5 5 2.5-3.5L21 20z"/><path d="M14 6V2.5h4.5L17 4.2l1.5 1.8z"/>',
    "privacy": '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/><circle cx="12" cy="15.5" r="1.3"/>',
    "open": '<path d="M8.5 7L3.5 12l5 5M15.5 7l5 5-5 5M13.5 5l-3 14"/>',
    "reliable": '<path d="M12 3l7.5 3v5.5c0 4.4-3.1 8-7.5 9.5-4.4-1.5-7.5-5.1-7.5-9.5V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    "inclusive": '<circle cx="12" cy="5.5" r="2.2"/><path d="M4.5 9.5l7.5 1.5 7.5-1.5M12 11v4l-3.5 6M12 15l3.5 6"/>',
    "swiss": '<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M10 7h4v3h3v4h-3v3h-4v-3H7v-4h3z"/>',
    "creator": '<path d="M12 3a6 6 0 0 0-3.5 10.9V17h7v-3.1A6 6 0 0 0 12 3z"/><path d="M9.5 20.5h5"/>',
    "code": '<circle cx="6" cy="6" r="2.2"/><circle cx="6" cy="18" r="2.2"/><circle cx="18" cy="8" r="2.2"/><path d="M6 8.2v7.6M18 10.2c0 4-6 3-11 6"/>',
    "pension": '<circle cx="12" cy="7" r="3"/><path d="M6 21v-3a6 6 0 0 1 12 0v3"/><path d="M19.5 13.5v7.5M17.5 21h4"/>',
    "rent": '<path d="M3 11l9-7 9 7"/><path d="M5 9.5V20h14V9.5"/><circle cx="10" cy="14.5" r="2"/><path d="M12 14.5h4M14.5 14.5v2"/>',
    "health": '<rect x="3.5" y="3.5" width="17" height="17" rx="4"/><path d="M10 7.5h4v3h3v4h-3v3h-4v-3H7v-4h3z"/>',
    "family": '<circle cx="8" cy="6.5" r="2.4"/><circle cx="16" cy="6.5" r="2.4"/><circle cx="12" cy="13" r="1.8"/><path d="M4 20v-5a4 4 0 0 1 6-3.4M20 20v-5a4 4 0 0 0-6-3.4M9.5 20v-1.5a2.5 2.5 0 0 1 5 0V20"/>',
    "interest": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2.5M9.5 2.5h5"/>',
    "house": '<path d="M3 12l9-8 9 8"/><path d="M5.5 10v10h13V10"/><path d="M10 20v-5h4v5"/>',
    "savings": '<path d="M4 12a7 6 0 0 1 13.4-2.4H19l1.5 2.4-1.5 1V16l-2 1v3h-3v-2h-4v2H7v-3.2A6 6 0 0 1 4 12z"/><circle cx="15" cy="11" r=".6"/><path d="M10 6.5h4"/>',
    "company": '<path d="M3 21h18M5 21V8l7-4 7 4v13"/><path d="M9 21v-5h6v5M9 11h.01M15 11h.01M12 11h.01"/>',
    "support": '<path d="M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.6 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"/>',
}


def icon(name: str, cls: str = "ico") -> str:
    return _svg(
        "0 0 24 24",
        f'<g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round">{ICONS[name]}</g>',
        cls,
    )


# --------------------------------------------------------------------------- shapes


def _iso_block(x: float, y: float, w: float, h: float, top: str, left: str, right: str) -> str:
    """An isometric block whose top face is a rhombus centred on (x, y)."""
    hw, hh = w / 2, w / 4
    return (
        f'<path d="M{x - hw} {y} L{x} {y + hh} L{x} {y + hh + h} L{x - hw} {y + h} Z" fill="{left}"/>'
        f'<path d="M{x} {y + hh} L{x + hw} {y} L{x + hw} {y + h} L{x} {y + hh + h} Z" fill="{right}"/>'
        f'<path d="M{x} {y - hh} L{x + hw} {y} L{x} {y + hh} L{x - hw} {y} Z" fill="{top}"/>'
    )


def pipeline() -> str:
    """Four platforms (question, model, Python, source) joined by a flowing line."""
    xs = (90, 290, 490, 690)
    body = [
        '<defs><linearGradient id="pl-g" x1="0" x2="1"><stop offset="0" stop-color="#d7141a"/>'
        '<stop offset="1" stop-color="#3f7fc4"/></linearGradient></defs>',
        '<path class="pl-line" d="M90 92 H690" stroke="url(#pl-g)" stroke-width="4" '
        'stroke-linecap="round" stroke-dasharray="10 12" fill="none"/>',
    ]
    shades = (
        ("#ffffff", "#dfe7f2", "#c8d5e6"),
        ("#e9f1fb", "#b9d0ec", "#93b6e0"),
        ("#fde3e4", "#f29a9d", "#e0565b"),
        ("#e9f1fb", "#b9d0ec", "#93b6e0"),
    )
    glyphs = (
        # speech bubble, chip, gear, document
        '<path d="M-16 -30h32a6 6 0 0 1 6 6v14a6 6 0 0 1-6 6h-18l-9 8v-8h-5a6 6 0 0 1-6-6v-14a6 6 0 0 1 6-6z" fill="#fff" stroke="#1d2330" stroke-width="2.5"/><path d="M-10 -20h20M-10 -13h13" stroke="#1d2330" stroke-width="2.5" stroke-linecap="round"/>',
        '<rect x="-17" y="-34" width="34" height="30" rx="7" fill="#1d2330"/><rect x="-9" y="-26" width="18" height="14" rx="3" fill="#3f7fc4"/><path d="M-10 -38v4M0 -38v4M10 -38v4M-10 -4v4M0 -4v4M10 -4v4" stroke="#1d2330" stroke-width="2.5" stroke-linecap="round"/>',
        '<g class="pl-gear"><circle r="13" fill="#fff" stroke="#b30f14" stroke-width="5" stroke-dasharray="5 4.2"/><circle r="5" fill="#b30f14"/></g>',
        '<path d="M-13 -36h18l9 9v27h-27z" fill="#fff" stroke="#1d2330" stroke-width="2.5" stroke-linejoin="round"/><path d="M-7 -24h12M-7 -17h14M-7 -10h9" stroke="#3f7fc4" stroke-width="2.5" stroke-linecap="round"/><circle cx="10" cy="-4" r="7" fill="#16703f"/><path d="M6.5 -4l2.5 2.5 4-4.5" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round"/>',
    )
    for i, (x, (t, left, r), glyph) in enumerate(zip(xs, shades, glyphs, strict=True)):
        y = 92
        body.append(f'<g class="pl-node pl-n{i + 1}">{_iso_block(x, y, 120, 22, t, left, r)}')
        gy = y - 12 if i != 2 else y - 30
        body.append(f'<g transform="translate({x} {gy})">{glyph}</g></g>')
    for i in range(3):
        body.append(f'<circle class="pl-dot pl-dot{i + 1}" cx="90" cy="92" r="6" fill="#d7141a"/>')
    return _svg("0 0 780 140", "".join(body), "viz-pipeline")


def bars(rows: list[tuple[str, float, str]]) -> str:
    """Horizontal bars: (label, share 0..1, colour). Labels are drawn in the SVG."""
    body = []
    for i, (label, share, colour) in enumerate(rows):
        y = 18 + i * 62
        w = max(4.0, 560 * share)
        body.append(
            f'<text x="0" y="{y}" class="bar-label">{escape(label)}</text>'
            f'<rect x="0" y="{y + 10}" width="560" height="26" rx="13" class="bar-track"/>'
            f'<rect class="bar-fill bar{i + 1}" x="0" y="{y + 10}" width="{w:.1f}" height="26" rx="13" fill="{colour}"/>'
            f'<text x="{min(w + 12, 600):.1f}" y="{y + 29}" class="bar-value">{round(share * 100)} %</text>'
        )
    return _svg(f"0 0 660 {24 + 62 * len(rows)}", "".join(body), "viz-bars")


def donut(parts: list[tuple[int, str]], total: int, caption: str) -> str:
    """A ring cut in parts (count, colour), the total in the middle."""
    r, c = 80, 2 * 3.14159265 * 80
    body = ['<circle cx="110" cy="110" r="80" fill="none" class="donut-track" stroke-width="30"/>']
    offset = 0.0
    for i, (n, colour) in enumerate(parts):
        length = c * n / total if total else 0
        body.append(
            f'<circle class="donut-seg seg{i + 1}" cx="110" cy="110" r="{r}" fill="none" stroke="{colour}" '
            f'stroke-width="30" stroke-dasharray="{max(length - 3, 0):.1f} {c:.1f}" '
            f'stroke-dashoffset="{-offset:.1f}" transform="rotate(-90 110 110)"/>'
        )
        offset += length
    body.append(
        f'<text x="110" y="112" class="donut-total" text-anchor="middle">{total}</text>'
        f'<text x="110" y="138" class="donut-caption" text-anchor="middle">{escape(caption)}</text>'
    )
    return _svg("0 0 220 220", "".join(body), "viz-donut")


def network() -> str:
    """Alps under a constellation of linked points: a platform shared across the country."""
    pts = [
        (70, 120),
        (150, 70),
        (240, 105),
        (320, 55),
        (400, 95),
        (470, 60),
        (210, 40),
        (360, 140),
        (120, 160),
    ]
    links = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (1, 6), (6, 3), (2, 7), (7, 4), (0, 8), (8, 2)]
    body = [
        '<defs><linearGradient id="nw-m" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9fc2ea"/>'
        '<stop offset="1" stop-color="#1b3556"/></linearGradient>'
        '<radialGradient id="nw-glow"><stop offset="0" stop-color="#ff6b70" stop-opacity=".9"/>'
        '<stop offset="1" stop-color="#ff6b70" stop-opacity="0"/></radialGradient></defs>',
        '<path d="M0 300V230l70-60 50 30 80-90 60 55 50-35 90 95 70-60 60 40 30-20V300z" fill="url(#nw-m)" opacity=".55"/>',
        '<path d="M200 110l-22 25 14-4 8 10 9-12 13 6z" fill="#fff" opacity=".85"/>'
        '<path d="M380 150l-18 20 12-3 7 8 7-9 10 4z" fill="#fff" opacity=".8"/>',
        '<path d="M0 300V255l90-35 80 30 100-50 90 40 80-30 80 25V300z" fill="#1b3556"/>',
    ]
    for a, b in links:
        (x1, y1), (x2, y2) = pts[a], pts[b]
        body.append(f'<line class="nw-link" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>')
    for i, (x, y) in enumerate(pts):
        body.append(
            f'<g class="nw-node nw{i % 4}"><circle cx="{x}" cy="{y}" r="16" fill="url(#nw-glow)"/>'
            f'<circle cx="{x}" cy="{y}" r="5" fill="#fff"/></g>'
        )
    body.append(
        '<g class="nw-core" transform="translate(240 105)"><rect x="-26" y="-26" width="52" height="52" rx="12" fill="#d7141a"/>'
        '<path d="M-6 -16h12v10h10v12h-10v10h-12v-10h-10v-12h10z" fill="#fff"/></g>'
    )
    return _svg("0 0 540 300", "".join(body), "viz-network")


def swiss_cube() -> str:
    """A red isometric cube with the Swiss cross on its top face."""
    body = (
        '<defs><linearGradient id="cb-l" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e3262c"/>'
        '<stop offset="1" stop-color="#9d0d12"/></linearGradient>'
        '<linearGradient id="cb-r" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#c41218"/>'
        '<stop offset="1" stop-color="#7d0a0e"/></linearGradient></defs>'
        '<ellipse cx="100" cy="190" rx="70" ry="14" class="cube-shadow"/>'
        '<path d="M100 60 L170 95 L170 165 L100 200 Z" fill="url(#cb-r)"/>'
        '<path d="M100 60 L30 95 L30 165 L100 200 Z" fill="url(#cb-l)"/>'
        '<path d="M100 25 L170 60 L100 95 L30 60 Z" fill="#ef3a40"/>'
        '<path d="M92 41 L108 41 L108 49 L124 57 L108 65 L108 73 L92 73 L92 65 L76 57 L92 49 Z" '
        'fill="#fff" transform="translate(0 3)"/>'
    )
    return _svg("0 0 200 215", body, "viz-cube")


def scene(kind: str) -> str:
    """An isometric scene for an audience card: a building, a lab bench or code windows."""
    if kind == "business":
        body = (
            _iso_block(80, 70, 70, 70, "#dce8f6", "#a9c4e6", "#7fa6d6")
            + _iso_block(140, 95, 60, 40, "#fde3e4", "#f29a9d", "#e0565b")
            + "".join(
                f'<path d="M{50 + i * 11} {92 + i * 5.5 + j * 14}l7 3.5v7l-7-3.5z" fill="#fff" opacity=".85"/>'
                for i in range(3)
                for j in range(3)
            )
            + '<path d="M80 45v-22l18 6-18 6" fill="#d7141a"/>'
        )
    elif kind == "research":
        body = (
            _iso_block(110, 120, 150, 12, "#e9f1fb", "#b9d0ec", "#93b6e0")
            + '<path d="M98 50h24M102 50v28l-22 38a8 8 0 0 0 7 12h46a8 8 0 0 0 7-12l-22-38V50" fill="#fff" stroke="#1d2330" stroke-width="3"/>'
            + '<path d="M86 104h68l9 16a8 8 0 0 1-7 8H84a8 8 0 0 1-7-8z" fill="#3f7fc4" opacity=".85"/>'
            + '<circle class="bubble b1" cx="104" cy="108" r="4" fill="#fff"/>'
            + '<circle class="bubble b2" cx="118" cy="114" r="3" fill="#fff"/>'
            + '<circle class="bubble b3" cx="128" cy="106" r="3.5" fill="#fff"/>'
            + '<circle cx="168" cy="70" r="10" fill="#e8a317"/><path d="M60 86l-6 22h12z" fill="#d7141a"/>'
        )
    else:
        body = (
            '<g class="win w1"><rect x="40" y="30" width="130" height="90" rx="10" fill="#1d2330"/>'
            '<circle cx="54" cy="42" r="3.5" fill="#ff5f57"/><circle cx="65" cy="42" r="3.5" fill="#febc2e"/><circle cx="76" cy="42" r="3.5" fill="#28c840"/>'
            '<path d="M54 62h40M64 76h56M64 90h34M54 104h22" stroke="#7fb0ea" stroke-width="5" stroke-linecap="round"/></g>'
            '<g class="win w2"><rect x="110" y="70" width="100" height="70" rx="10" fill="#fff" stroke="#dfe5ee" stroke-width="2"/>'
            '<path d="M124 92h44M124 106h60M124 120h30" stroke="#d7141a" stroke-width="5" stroke-linecap="round"/></g>'
        )
    return _svg("0 0 230 160", body, f"viz-scene scene-{kind}")


def steps_stairs() -> str:
    """Three rising platforms for the three ways to join."""
    body = (
        _iso_block(60, 120, 90, 20, "#fde3e4", "#f29a9d", "#e0565b")
        + _iso_block(150, 90, 90, 50, "#e9f1fb", "#b9d0ec", "#93b6e0")
        + _iso_block(240, 60, 90, 80, "#dce8f6", "#a9c4e6", "#7fa6d6")
        + '<path class="stair-flag" d="M240 37v-28l22 8-22 8" fill="#d7141a" stroke="#1d2330" stroke-width="2"/>'
    )
    return _svg("0 0 300 165", body, "viz-stairs")

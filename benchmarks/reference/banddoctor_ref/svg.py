"""Single-file SVG overlay: valid support, bad-band gaps and target SRFs."""

from __future__ import annotations

from xml.sax.saxutils import escape

from .model import Report, TargetBand

PALETTE = {
    "PASS": "#3C5488",
    "WARN": "#E1A031",
    "FAIL": "#DC4A35",
    "support": "#8FB9A8",
    "gap": "#F2E3DF",
    "ink": "#222222",
    "muted": "#6B6B6B",
    "grid": "#E6E6E6",
}
FONT = "Arial, Helvetica, 'DejaVu Sans', sans-serif"


def _ticks(lo: float, hi: float) -> list[float]:
    span = hi - lo
    step = next(s for s in (10, 20, 50, 100, 200, 250, 500, 1000, 2000) if span / s <= 9)
    t = (lo // step + 1) * step
    out = []
    while t < hi:
        out.append(t)
        t += step
    return out


def render_svg(rep: Report, bands: list[TargetBand], width: int = 960, height: int = 400) -> str:
    left, right, top, bottom = 64, 24, 64, 56
    pw, ph = width - left - right, height - top - bottom
    xs = [x for b in bands for x in (b.wavelength[0], b.wavelength[-1])]
    xs += [x for iv in rep.support for x in iv]
    lo, hi = min(xs), max(xs)
    pad = (hi - lo) * 0.02 or 10
    lo, hi = lo - pad, hi + pad

    def X(x: float) -> float:
        return left + (min(max(x, lo), hi) - lo) / (hi - lo) * pw

    def Y(y: float) -> float:
        return top + ph * (1 - y)

    o: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'font-family="{FONT}" font-size="11" fill="{PALETTE["ink"]}">',
        f'<rect width="{width}" height="{height}" fill="#FFFFFF"/>',
        f'<text x="{left}" y="22" font-size="14" font-weight="bold">{escape(rep.sensor)} SRF vs. valid source support</text>',
        f'<text x="{left}" y="40" fill="{PALETTE["muted"]}">{escape(rep.origin)} - overall {rep.verdict}</text>',
    ]
    # gaps (no valid input) and support track
    cursor = lo
    for a, b in rep.support + [(hi, hi)]:
        if a > cursor:
            o.append(f'<rect x="{X(cursor):.1f}" y="{top}" width="{X(a) - X(cursor):.1f}" height="{ph}" fill="{PALETTE["gap"]}"/>')
        cursor = max(cursor, b)
    for t in _ticks(lo, hi):
        o.append(f'<line x1="{X(t):.1f}" x2="{X(t):.1f}" y1="{top}" y2="{top + ph}" stroke="{PALETTE["grid"]}" stroke-width="0.6"/>')
        o.append(f'<text x="{X(t):.1f}" y="{top + ph + 16}" text-anchor="middle">{t:g}</text>')
    for a, b in rep.support:
        o.append(f'<rect x="{X(a):.1f}" y="{top + ph + 3}" width="{max(X(b) - X(a), 0.8):.1f}" height="4" fill="{PALETTE["support"]}"/>')
    # target SRFs
    verdict = {r.name: r.verdict for r in rep.bands}
    for b in bands:
        c = PALETTE[verdict.get(b.name, "PASS")]
        pts = " ".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in zip(b.wavelength, b.response))
        o.append(f'<polygon points="{X(b.wavelength[0]):.1f},{Y(0):.1f} {pts} {X(b.wavelength[-1]):.1f},{Y(0):.1f}" '
                 f'fill="{c}" fill-opacity="0.16" stroke="none"/>')
        o.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="1.2" stroke-linejoin="round"/>')
    if len(bands) <= 40:
        for b in bands:
            k = max(range(len(b.response)), key=b.response.__getitem__)
            o.append(f'<text x="{X(b.wavelength[k]):.1f}" y="{Y(1) - 5:.1f}" text-anchor="middle" font-size="9" '
                     f'fill="{PALETTE[verdict.get(b.name, "PASS")]}">{escape(b.name)}</text>')
    o.append(f'<line x1="{left}" x2="{left + pw}" y1="{top + ph}" y2="{top + ph}" stroke="{PALETTE["ink"]}" stroke-width="0.8"/>')
    o.append(f'<line x1="{left}" x2="{left}" y1="{top}" y2="{top + ph}" stroke="{PALETTE["ink"]}" stroke-width="0.8"/>')
    for y in (0, 0.5, 1):
        o.append(f'<text x="{left - 6}" y="{Y(y) + 4:.1f}" text-anchor="end">{y:g}</text>')
    o.append(f'<text x="{left + pw / 2}" y="{height - 12}" text-anchor="middle">Wavelength (nm)</text>')
    o.append(f'<text transform="translate(18 {top + ph / 2}) rotate(-90)" text-anchor="middle">Relative response</text>')
    # legend
    lx = left + pw - 360
    items = [("PASS", PALETTE["PASS"]), ("WARN", PALETTE["WARN"]), ("FAIL", PALETTE["FAIL"]),
             ("valid support", PALETTE["support"]), ("no valid input", PALETTE["gap"])]
    for i, (label, col) in enumerate(items):
        x = lx + i * 74
        o.append(f'<rect x="{x}" y="47" width="10" height="10" fill="{col}"/>'
                 f'<text x="{x + 14}" y="56">{label}</text>')
    o.append("</svg>")
    return "\n".join(o) + "\n"

"""Renderers: aligned terminal table, JSON and a single-file SVG overlay diagnostic."""

from __future__ import annotations

import json
from xml.sax.saxutils import escape

from .core import FAIL, PASS, WARN, Report, TargetBand

# One palette for CLI SVG, publication figures (scripts/figstyle.py) and space/ (style.css).
PALETTE = {
    "PASS": "#3C5488",
    "WARN": "#E39B2D",
    "FAIL": "#D6402B",
    "support": "#00A087",
    "gap": "#F6E4DD",
    "ink": "#1F1F1F",
    "muted": "#6E6E6E",
    "grid": "#E6E6E6",
    "valid": "#7A7A7A",
}
FONT = "Arial, Helvetica, 'DejaVu Sans', sans-serif"


def _pct(x: float) -> str:
    return "<1%" if 0 < x < 0.005 else f"{x:.0%}"


def render_text(rep: Report) -> str:
    src = f"source: {rep.n_bands} bands ({rep.n_valid} valid), units {rep.units or '?'}, "
    src += "audit blocked" if rep.mode == "blocked" else f"support from {rep.mode}, {len(rep.support)} interval(s)"
    out = [f"banddoctor  {rep.origin}  ->  {rep.sensor}", src]
    if rep.support:
        more = f" (+{len(rep.support) - 6})" if len(rep.support) > 6 else ""
        out.append("support: " + ", ".join(f"{a:.1f}-{b:.1f}" for a, b in rep.support[:6]) + more + " nm")
    shown = [i for i in rep.issues if i.severity in (WARN, FAIL)]
    out += ["header:"] * bool(shown) + [f"  {i.severity:<4} {i.code:<22} {i.message}" for i in shown]
    rows = [["band", "center_nm", "width_nm", "coverage", "shift_nm", "gaps_nm (lost)", "verdict"]]
    for b in rep.bands:
        gaps = "; ".join(f"{g.lo:.0f}-{g.hi:.0f} ({_pct(g.lost)})" for g in b.gaps[:2])
        gaps += f" +{len(b.gaps) - 2}" if len(b.gaps) > 2 else ""
        rows.append(
            [
                b.name,
                f"{b.center:.1f}",
                f"{b.width:.1f}",
                "-" if b.coverage is None else f"{b.coverage:.1%}",
                "-" if b.shift is None else f"{b.shift:+.2f}",
                gaps or "-",
                b.verdict,
            ]
        )
    w = [max(len(r[j]) for r in rows) for j in range(7)]
    fmt = lambda r: "  ".join(c.rjust(w[j]) if 0 < j < 5 else c.ljust(w[j]) for j, c in enumerate(r)).rstrip()  # noqa: E731
    out += [fmt(rows[0]), "  ".join("-" * x for x in w)] + [fmt(r) for r in rows[1:]]
    n = {v: sum(b.verdict == v for b in rep.bands) for v in (PASS, WARN, FAIL)}
    out.append(f"summary: {n[PASS]} PASS, {n[WARN]} WARN, {n[FAIL]} FAIL -> {rep.verdict}")
    return "\n".join(out)


def render_json(rep: Report) -> str:
    return json.dumps(rep.to_dict(), indent=2, ensure_ascii=False)


def render_svg(rep: Report, bands: list[TargetBand], width: int = 960, height: int = 420) -> str:
    left, right, top, bottom = 64, 24, 92, 58
    pw, ph = width - left - right, height - top - bottom
    xs = [x for b in bands for x in (b.wavelength[0], b.wavelength[-1])] + [x for iv in rep.support for x in iv]
    lo, hi = min(xs), max(xs)
    lo, hi = lo - 0.02 * (hi - lo or 500), hi + 0.02 * (hi - lo or 500)
    X = lambda x: left + (min(max(x, lo), hi) - lo) / (hi - lo) * pw  # noqa: E731
    Y = lambda y: top + ph * (1 - y)  # noqa: E731
    P = PALETTE
    o = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" font-family="{FONT}" font-size="11" fill="{P["ink"]}">',
        f'<rect width="{width}" height="{height}" fill="#FFFFFF"/>',
        f'<text x="{left}" y="24" font-size="14" font-weight="bold">{escape(rep.sensor)} SRF over valid source support'
        f'</text><text x="{left}" y="42" fill="{P["muted"]}">{escape(rep.origin)} \u00b7 overall {rep.verdict}</text>',
    ]
    cursor = lo
    for a, b in rep.support + [(hi, hi)]:  # no-valid-input regions
        if a > cursor:
            o.append(
                f'<rect x="{X(cursor):.1f}" y="{top}" width="{X(a) - X(cursor):.1f}" height="{ph}" fill="{P["gap"]}"/>'
            )
        cursor = max(cursor, b)
    step = next(s for s in (10, 20, 50, 100, 200, 250, 500, 1000, 2000) if (hi - lo) / s <= 9)
    for t in range(int(lo // step + 1) * step, int(hi), step):
        o.append(
            f'<line x1="{X(t):.1f}" x2="{X(t):.1f}" y1="{top}" y2="{top + ph}" stroke="{P["grid"]}" '
            f'stroke-width="0.6"/><text x="{X(t):.1f}" y="{top + ph + 18}" text-anchor="middle">{t}</text>'
        )
    for c, ok in rep.source:  # source band strip: valid grey, flagged bad red
        o.append(
            f'<line x1="{X(c):.1f}" x2="{X(c):.1f}" y1="{top - 14}" y2="{top - 4}" '
            f'stroke="{P["valid"] if ok else P["FAIL"]}" stroke-width="{0.7 if ok else 1.2}"/>'
        )
    for a, b in rep.support:
        o.append(
            f'<rect x="{X(a):.1f}" y="{top + ph + 3}" width="{max(X(b) - X(a), 0.8):.1f}" height="4" '
            f'fill="{P["support"]}"/>'
        )
    verdict = {r.name: r.verdict for r in rep.bands}
    for b in bands:
        c = P[verdict.get(b.name, PASS)]
        pts = " ".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in zip(b.wavelength, b.response))
        o.append(
            f'<polygon points="{X(b.wavelength[0]):.1f},{Y(0):.1f} {pts} {X(b.wavelength[-1]):.1f},{Y(0):.1f}" '
            f'fill="{c}" fill-opacity="0.14"/><polyline points="{pts}" fill="none" stroke="{c}" '
            f'stroke-width="1.2" stroke-linejoin="round"/>'
        )
        if len(bands) <= 40:
            k = b.response.index(max(b.response))
            o.append(
                f'<text x="{X(b.wavelength[k]):.1f}" y="{Y(1) - 5:.1f}" text-anchor="middle" font-size="9" '
                f'fill="{c}">{escape(b.name)}</text>'
            )
    o.append(f'<path d="M{left} {top} V{top + ph} H{left + pw}" fill="none" stroke="{P["ink"]}" stroke-width="0.8"/>')
    o += [f'<text x="{left - 6}" y="{Y(y) + 4:.1f}" text-anchor="end">{y:g}</text>' for y in (0, 0.5, 1)]
    o.append(f'<text x="{left + pw / 2}" y="{height - 12}" text-anchor="middle">Wavelength (nm)</text>')
    o.append(
        f'<text transform="translate(20 {top + ph / 2}) rotate(-90)" text-anchor="middle">Relative response</text>'
    )
    o.append(f'<text x="{left - 6}" y="{top - 5}" text-anchor="end" font-size="9" fill="{P["muted"]}">source</text>')
    legend = [
        ("PASS", P["PASS"]),
        ("WARN", P["WARN"]),
        ("FAIL", P["FAIL"]),
        ("valid support", P["support"]),
        ("no valid input", P["gap"]),
    ]
    x = width - right - sum(24 + 6.2 * len(t) for t, _ in legend)
    for label, col in legend:
        o.append(
            f'<rect x="{x:.1f}" y="33" width="10" height="10" fill="{col}"/>'
            f'<text x="{x + 14:.1f}" y="42">{label}</text>'
        )
        x += 24 + 6.2 * len(label)
    return "\n".join(o + ["</svg>"]) + "\n"

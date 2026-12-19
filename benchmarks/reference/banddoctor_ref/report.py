"""Terminal table and JSON renderers."""

from __future__ import annotations

import json

from .model import FAIL, PASS, WARN, Report


def _fmt(v: float | None, spec: str, none: str = "-") -> str:
    return none if v is None else format(v, spec)


def render_text(rep: Report) -> str:
    lines = [f"banddoctor  {rep.origin}  ->  {rep.sensor}"]
    n_iv = len(rep.support)
    src = f"source: {rep.n_bands} bands ({rep.n_valid} valid), units {rep.units or '?'}, "
    src += "audit blocked" if rep.mode == "blocked" else f"support from {rep.mode}, {n_iv} interval(s)"
    lines.append(src)
    if rep.support:
        lines.append("support: " + ", ".join(f"{a:.1f}-{b:.1f}" for a, b in rep.support[:6])
                     + (f" (+{n_iv - 6})" if n_iv > 6 else "") + " nm")
    shown = [i for i in rep.issues if i.severity in (WARN, FAIL)]
    if shown:
        lines.append("header:")
        lines += [f"  {i.severity:<4} {i.code:<22} {i.message}" for i in shown]
    head = ["band", "center_nm", "width_nm", "coverage", "shift_nm", "gaps_nm (lost)", "verdict"]
    rows = []
    for b in rep.bands:
        gaps = "; ".join(f"{g.lo:.0f}-{g.hi:.0f} ({g.lost:.0%})" for g in b.gaps[:2])
        if len(b.gaps) > 2:
            gaps += f" +{len(b.gaps) - 2}"
        rows.append([b.name, f"{b.center:.1f}", f"{b.width:.1f}",
                     _fmt(None if b.coverage is None else b.coverage * 100, ".1f") + ("%" if b.coverage is not None else ""),
                     _fmt(b.shift, "+.2f"), gaps or "-", b.verdict])
    w = [max(len(h), *(len(r[j]) for r in rows)) if rows else len(h) for j, h in enumerate(head)]
    right = {1, 2, 3, 4}
    def fmt_row(r: list[str]) -> str:
        return "  ".join(c.rjust(w[j]) if j in right else c.ljust(w[j]) for j, c in enumerate(r)).rstrip()
    lines.append(fmt_row(head))
    lines.append("  ".join("-" * x for x in w))
    lines += [fmt_row(r) for r in rows]
    counts = {v: sum(b.verdict == v for b in rep.bands) for v in (PASS, WARN, FAIL)}
    lines.append(f"summary: {counts[PASS]} PASS, {counts[WARN]} WARN, {counts[FAIL]} FAIL -> {rep.verdict}")
    return "\n".join(lines)


def render_json(rep: Report) -> str:
    return json.dumps(rep.to_dict(), indent=2, ensure_ascii=False)

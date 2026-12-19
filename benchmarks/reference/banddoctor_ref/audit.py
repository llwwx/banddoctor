"""Overlay target SRFs on the valid support and grade every target band (module M3)."""

from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass

from .checks import blocking, check_header
from .model import FAIL, PASS, WARN, BandResult, Gap, Issue, Report, SourceMeta, TargetBand, worst
from .support import Interval, build_support
from .units import normalize_units, to_nm_factor


@dataclass(frozen=True)
class AuditConfig:
    """Grading thresholds, calibrated on benchmark seeds 0-2 and validated on seeds 3-4.

    PASS iff coverage >= pass_coverage. Below that, FAIL iff coverage < fail_coverage or
    |center shift| > fail_shift x equivalent width; otherwise WARN.
    """

    pass_coverage: float = 0.98
    fail_coverage: float = 0.60
    fail_shift: float = 0.20
    quad_step: float = 0.05  # nm


def _inside(x: float, support: list[Interval], los: list[float]) -> bool:
    k = bisect_right(los, x) - 1
    return k >= 0 and x <= support[k][1]


def integrate_band(band: TargetBand, support: list[Interval], h: float) -> tuple[float, float, float, float, float]:
    """Midpoint quadrature: (total, covered, first moment total, first moment covered, peak)."""
    wl, r = band.wavelength, band.response
    los = [a for a, _ in support]
    n = max(1, math.ceil((wl[-1] - wl[0]) / h))
    step = (wl[-1] - wl[0]) / n
    tot = cov = m_tot = m_cov = 0.0
    j = 0
    for k in range(n):
        x = wl[0] + (k + 0.5) * step
        while j < len(wl) - 2 and x > wl[j + 1]:
            j += 1
        t = (x - wl[j]) / (wl[j + 1] - wl[j])
        y = r[j] + t * (r[j + 1] - r[j])
        tot += y
        m_tot += x * y
        if _inside(x, support, los):
            cov += y
            m_cov += x * y
    return tot * step, cov * step, m_tot * step, m_cov * step, max(r)


def _clip(band: TargetBand, a: float, b: float) -> tuple[list[float], list[float]]:
    wl, r = band.wavelength, band.response

    def at(x: float) -> float:
        k = min(max(bisect_right(wl, x) - 1, 0), len(wl) - 2)
        t = (x - wl[k]) / (wl[k + 1] - wl[k])
        return r[k] + t * (r[k + 1] - r[k])

    xs = [a] + [x for x in wl if a < x < b] + [b]
    return xs, [at(x) for x in xs]


def band_gaps(band: TargetBand, support: list[Interval], h: float, total: float) -> list[Gap]:
    wl, r = band.wavelength, band.response
    nz = [i for i, v in enumerate(r) if v > 0]
    lo_r, hi_r = wl[max(0, nz[0] - 1)], wl[min(len(wl) - 1, nz[-1] + 1)]
    holes: list[Interval] = []
    cursor = lo_r
    for a, b in support:
        if b <= cursor:
            continue
        if a >= hi_r:
            break
        if a > cursor:
            holes.append((cursor, a))
        cursor = max(cursor, b)
    if cursor < hi_r:
        holes.append((cursor, hi_r))
    gaps = []
    for a, b in holes:
        sub = TargetBand(band.name, *_clip(band, a, b))
        lost = integrate_band(sub, [], h)[0] / total if total > 0 else 0.0
        if lost > 0:
            gaps.append(Gap(round(a, 4), round(b, 4), lost))
    return gaps


def measure_band(band: TargetBand, support: list[Interval], h: float) -> tuple[float, float, float, float | None]:
    """(equivalent center, equivalent width, coverage, center shift) of one target band."""
    tot, cov, m_tot, m_cov, peak = integrate_band(band, support, h)
    center = m_tot / tot
    return center, tot / peak, cov / tot, (m_cov / cov - center) if cov > 0 else None


def decide(coverage: float | None, shift: float | None, width: float, cfg: AuditConfig) -> tuple[str, list[str]]:
    if coverage is None or coverage <= 0 or shift is None:
        return FAIL, ["no valid input under the response"]
    if coverage >= cfg.pass_coverage:
        return PASS, []
    rel = abs(shift) / width
    reasons = [f"coverage {coverage:.1%}", f"center shift {shift:+.2f} nm ({rel:.1%} of width)"]
    return (FAIL if coverage < cfg.fail_coverage or rel > cfg.fail_shift else WARN), reasons


def grade(support: list[Interval], bands: list[TargetBand], cfg: AuditConfig) -> list[BandResult]:
    out = []
    for b in bands:
        center, width, coverage, shift = measure_band(b, support, cfg.quad_step)
        verdict, reasons = decide(coverage, shift, width, cfg)
        gaps = band_gaps(b, support, cfg.quad_step, width * max(b.response)) if coverage < 1 else []
        out.append(BandResult(b.name, center, width, coverage, shift, gaps, verdict, reasons))
    return out


def audit(
    meta: SourceMeta,
    sensor: str,
    bands: list[TargetBand],
    cfg: AuditConfig = AuditConfig(),
    parse_issues: list[Issue] | None = None,
) -> Report:
    issues = list(parse_issues or []) + check_header(meta)
    units = normalize_units(meta.units)
    wl = list(meta.wavelength or [])
    support: list[Interval] = []
    n_valid = 0
    if blocking(issues):
        codes = ", ".join(sorted({i.code for i in issues if i.blocking}))
        results = []
        for b in bands:
            center, width, _, _ = measure_band(b, [], cfg.quad_step)
            results.append(BandResult(b.name, center, width, None, None, [], FAIL, ["blocked by header: " + codes]))
        mode = "blocked"
    else:
        f = to_nm_factor(units or "nm")
        centers = [x * f for x in wl]
        widths = [x * f for x in meta.fwhm] if meta.fwhm is not None else None
        bad = set(meta.bad_bands)
        valid = [(meta.bbl is None or meta.bbl[i] != 0) and i not in bad for i in range(len(centers))]
        n_valid = sum(valid)
        support = build_support(centers, widths, valid)
        results = grade(support, bands, cfg)
        mode = "fwhm" if widths is not None else "sampling"
    verdict = worst(*(i.severity for i in issues if i.severity in (WARN, FAIL)), *(r.verdict for r in results))
    return Report(meta.origin, sensor, units, meta.bands if meta.bands is not None else len(wl), n_valid,
                  issues, support, results, verdict, mode)

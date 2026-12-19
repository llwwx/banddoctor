"""Exact rational reference for SRF coverage and equivalent center (fractions.Fraction).

Every float input is converted exactly, so the result is the mathematically exact
coverage of the piecewise-linear SRF by the interval support; used as the ground truth
for integration accuracy.
"""

from __future__ import annotations

from fractions import Fraction as Q


def _moments(wl: list[float], r: list[float], a: Q, b: Q) -> tuple[Q, Q]:
    m0 = m1 = Q(0)
    for k in range(len(wl) - 1):
        x0, x1 = Q(wl[k]), Q(wl[k + 1])
        y0, y1 = Q(r[k]), Q(r[k + 1])
        u0, u1 = max(x0, a), min(x1, b)
        if u1 <= u0:
            continue
        beta = (y1 - y0) / (x1 - x0)
        alpha = y0 - beta * x0
        m0 += alpha * (u1 - u0) + beta * (u1 * u1 - u0 * u0) / 2
        m1 += alpha * (u1 * u1 - u0 * u0) / 2 + beta * (u1 ** 3 - u0 ** 3) / 3
    return m0, m1


def exact_coverage(wl: list[float], r: list[float], support: list[tuple[float, float]]) -> tuple[float, float | None]:
    """Return (coverage, shift) exactly rounded to float."""
    lo, hi = Q(wl[0]), Q(wl[-1])
    t0, t1 = _moments(wl, r, lo, hi)
    c0 = c1 = Q(0)
    for a, b in support:
        m0, m1 = _moments(wl, r, max(Q(a), lo), min(Q(b), hi))
        c0 += m0
        c1 += m1
    cov = float(c0 / t0)
    shift = float(c1 / c0 - t1 / t0) if c0 > 0 else None
    return cov, shift

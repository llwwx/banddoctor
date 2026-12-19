"""Valid spectral support construction (innovation module M2).

Support is a sorted list of disjoint closed intervals in nm. A target band can only be
computed from input inside this support; anything outside is extrapolated or bridged.
"""

from __future__ import annotations

from statistics import median

Interval = tuple[float, float]


def local_steps(centers: list[float], window: int = 2) -> list[float | None]:
    """Robust local sampling step for each declared center (median of nearby spacings)."""
    order = sorted(range(len(centers)), key=centers.__getitem__)
    s = [centers[i] for i in order]
    gaps = [s[i + 1] - s[i] for i in range(len(s) - 1)]
    out: list[float | None] = [None] * len(centers)
    for rank, idx in enumerate(order):
        near = [g for g in gaps[max(0, rank - window): rank + window] if g > 0]
        out[idx] = median(near) if near else None
    return out


def merge_intervals(items: list[tuple[float, float, float]], tol: float = 0.5) -> list[Interval]:
    """Union of ``(lo, hi, width)`` intervals; gaps up to ``tol * min(adjacent widths)`` are closed."""
    out: list[Interval] = []
    cur_lo = cur_hi = cur_w = None
    for lo, hi, w in sorted(items):
        if cur_lo is None:
            cur_lo, cur_hi, cur_w = lo, hi, w
            continue
        if lo <= cur_hi or lo - cur_hi <= tol * min(cur_w, w):
            if hi >= cur_hi:
                cur_hi, cur_w = hi, w
        else:
            out.append((cur_lo, cur_hi))
            cur_lo, cur_hi, cur_w = lo, hi, w
    if cur_lo is not None:
        out.append((cur_lo, cur_hi))
    return out


def build_support(
    centers: list[float],
    fwhm: list[float] | None,
    valid: list[bool],
    tol: float = 0.5,
) -> list[Interval]:
    """Union of per-band half-maximum intervals of the valid bands.

    Band width is ``fwhm`` when declared, otherwise the robust local sampling step. Gaps
    narrower than ``tol`` x the smaller adjacent width are closed (Gaussian tails cover
    them); wider gaps (deleted bands, absorption windows, range ends) stay open.
    """
    widths: list[float | None] = list(fwhm) if fwhm is not None else local_steps(centers)
    items = [(c - w / 2, c + w / 2, w) for c, w, ok in zip(centers, widths, valid) if ok and w]
    return merge_intervals(items, tol)

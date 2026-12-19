"""Engine: header checks (M1), gap-aware valid support (M2), exact SRF overlay + graded decision (M3).

All wavelengths inside the engine are nm. Target SRFs are piecewise linear; every
integral is evaluated in closed form from cached prefix moments, so results are exact up
to floating-point rounding.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from itertools import compress, islice
from operator import le, lt, sub
from dataclasses import asdict, dataclass, field

PASS, WARN, FAIL, INFO = "PASS", "WARN", "FAIL", "INFO"
PLAUSIBLE_NM = (100.0, 20000.0)  # UV to thermal IR
_BBL_OK = frozenset((0.0, 1.0))
UNITS = {"nm": "nm", "nanometer": "nm", "nanometers": "nm", "nanometre": "nm", "nanometres": "nm",
         "um": "um", "\u00b5m": "um", "\u03bcm": "um", "mum": "um", "micron": "um", "microns": "um",
         "micrometer": "um", "micrometers": "um", "micrometre": "um", "micrometres": "um"}
Interval = tuple[float, float]


def normalize_units(raw: str | None) -> str | None:
    """``"nm"``, ``"um"`` or ``None``. Units are never guessed from the values."""
    return None if raw is None else UNITS.get(str(raw).strip().strip("\"'{}").lower().replace(" ", ""))


def nm_factor(units: str) -> float:
    return 1.0 if units == "nm" else 1000.0


@dataclass
class SourceMeta:
    """Source spectral metadata exactly as declared (no conversion, no repair)."""

    wavelength: list[float] | None
    fwhm: list[float] | None = None
    bbl: list[float] | None = None
    units: str | None = None
    bands: int | None = None
    origin: str = "<memory>"
    bad_bands: list[int] = field(default_factory=list)  # extra 0-based bad band indices


@dataclass(slots=True)
class Issue:
    code: str
    severity: str
    message: str
    blocking: bool = False


@dataclass
class TargetBand:
    """Piecewise-linear target SRF (nm, strictly increasing).

    Prefix moments are cached at construction; first moments are taken about the first
    sample so that center shifts do not suffer cancellation at long wavelengths."""

    name: str
    wavelength: list[float]
    response: list[float]

    def __post_init__(self) -> None:
        wl, y = self.wavelength, self.response
        x0 = wl[0]
        x = [v - x0 for v in wl]
        p0, p1 = [0.0], [0.0]
        a0 = a1 = 0.0
        for k in range(len(x) - 1):
            m0, m1 = _seg(x[k], y[k], x[k + 1], y[k + 1], x[k + 1])
            a0 += m0
            a1 += m1
            p0.append(a0)
            p1.append(a1)
        self._x, self._p0, self._p1 = x, p0, p1
        self._x0, self._x1, self._end = x0, wl[-1], x[-1]
        self.total, self._rel_c = a0, a1 / a0
        self.center, self.width = x0 + self._rel_c, a0 / max(y)

    def cum(self, u: float) -> tuple[float, float]:
        """(integral of r, integral of (x - x0) * r) from the first sample to ``u`` (nm)."""
        d = u - self._x0
        if d <= 0.0:
            return 0.0, 0.0
        if d >= self._end:
            return self._p0[-1], self._p1[-1]
        x, y = self._x, self.response
        k = bisect_right(x, d) - 1
        m0, m1 = _seg(x[k], y[k], x[k + 1], y[k + 1], d)
        return self._p0[k] + m0, self._p1[k] + m1


def _seg(x0: float, y0: float, x1: float, y1: float, u: float) -> tuple[float, float]:
    """Exact zeroth/first moments of the linear segment (x0,y0)-(x1,y1) over [x0, u]."""
    yu = y0 + (y1 - y0) * (u - x0) / (x1 - x0)
    h = u - x0
    return h * (y0 + yu) / 2, h * (x0 * (2 * y0 + yu) + u * (y0 + 2 * yu)) / 6


@dataclass(slots=True)
class Gap:
    lo: float
    hi: float
    lost: float  # fraction of the band's response integral inside the gap


@dataclass(slots=True)
class BandResult:
    name: str
    center: float  # equivalent (response-weighted) center, nm
    width: float  # equivalent width = integral / peak, nm
    coverage: float | None  # response fraction inside the valid support
    shift: float | None  # center of the covered part minus full center, nm
    gaps: list[Gap]
    verdict: str
    reasons: list[str]


@dataclass
class Report:
    origin: str
    sensor: str
    units: str | None
    n_bands: int | None
    n_valid: int
    issues: list[Issue]
    support: list[Interval]
    bands: list[BandResult]
    verdict: str
    mode: str  # fwhm | sampling | blocked
    source: list[tuple[float, bool]] = field(default_factory=list)  # (center nm, valid) per source band

    def to_dict(self) -> dict:
        d = asdict(self)
        d["support"] = [list(iv) for iv in self.support]
        d["counts"] = {v: sum(b.verdict == v for b in self.bands) for v in (PASS, WARN, FAIL)}
        return d


@dataclass(frozen=True)
class AuditConfig:
    """PASS iff coverage >= pass_coverage; else FAIL iff coverage < fail_coverage or
    |shift| > fail_shift x width; else WARN. Calibrated on benchmark seeds 0-2, held out on 3-4."""

    pass_coverage: float = 0.98
    fail_coverage: float = 0.60
    fail_shift: float = 0.20


# ----------------------------------------------------------------------------- M1
def _finite(a: list[float] | None, name: str, out: list[Issue]) -> list[float] | None:
    if not a or math.isfinite(sum(a)):
        return a
    fin = [x for x in a if math.isfinite(x)]
    if len(fin) != len(a):
        out.append(Issue("NONFINITE", FAIL, f"{name} contains NaN/Inf", True))
    return fin


def check_header(meta: SourceMeta) -> list[Issue]:
    wl = meta.wavelength or []
    if not wl:
        return [Issue("NO_WAVELENGTH", FAIL, "no wavelength values declared", True)]
    out: list[Issue] = []
    add = out.append
    wl_f, fw_f, bbl_f = _finite(wl, "wavelength", out), _finite(meta.fwhm, "fwhm", out), _finite(meta.bbl, "bbl", out)
    n = len(wl) if meta.bands is None else meta.bands
    if meta.bands is None and meta.origin.lower().endswith(".hdr"):
        add(Issue("BANDS_MISSING", WARN, "header has no 'bands' field; lengths checked against wavelength"))
    for name, a in (("wavelength", wl), ("fwhm", meta.fwhm), ("bbl", meta.bbl)):
        if a is not None and len(a) != n:
            add(Issue(f"LEN_{name.upper()}", FAIL, f"bands = {n} but {name} has {len(a)} values", True))
    ordered = all(map(lt, wl, islice(wl, 1, None)))
    units = normalize_units(meta.units)
    if meta.units is None or not str(meta.units).strip():
        add(Issue("UNITS_MISSING", FAIL, "wavelength units not declared; refusing to guess", True))
    elif units is None:
        add(Issue("UNITS_UNKNOWN", FAIL, f"wavelength units {meta.units!r} not recognised (nm or um)", True))
    elif wl_f:
        lo_r, hi_r = (wl[0], wl[-1]) if ordered and wl_f is wl else (min(wl_f), max(wl_f))
        f = nm_factor(units)
        lo, hi = lo_r * f, hi_r * f
        if lo < PLAUSIBLE_NM[0] or hi > PLAUSIBLE_NM[1]:
            alt = "um" if units == "nm" else "nm"
            af = nm_factor(alt)
            fits = PLAUSIBLE_NM[0] <= lo_r * af and hi_r * af <= PLAUSIBLE_NM[1]
            hint = f"; consistent with '{alt}'" if fits else ""
            add(Issue("UNITS_MAGNITUDE", FAIL,
                      f"declared '{meta.units}' but values span {lo_r:g}-{hi_r:g} ({lo:g}-{hi:g} nm), "
                      f"outside {PLAUSIBLE_NM[0]:g}-{PLAUSIBLE_NM[1]:g} nm{hint}", True))
    if not ordered:
        dups = [i for i in range(len(wl) - 1) if wl[i] == wl[i + 1]]
        invs = [i for i in range(len(wl) - 1) if wl[i] > wl[i + 1]]
        for code, idx, what in (("DUPLICATE_WAVELENGTH", dups, "repeated wavelength"),
                                ("ORDER_INVERSION", invs, "wavelength decreases (detector junction or unsorted)")):
            if idx:
                at = "; ".join(f"band {i + 1}->{i + 2}: {wl[i]:g} -> {wl[i + 1]:g}" for i in idx[:4])
                add(Issue(code, FAIL, f"{what} at {at}" + (f" (+{len(idx) - 4} more)" if len(idx) > 4 else "")))
    if fw_f and min(fw_f) <= 0:
        add(Issue("FWHM_NONPOSITIVE", FAIL, "fwhm contains values <= 0", True))
    if bbl_f and not _BBL_OK.issuperset(bbl_f):
        add(Issue("BBL_VALUE", FAIL, "bbl must contain only 0 or 1", True))
    if meta.bad_bands and any(not 0 <= i < len(wl) for i in meta.bad_bands):
        add(Issue("BAD_BAND_INDEX", FAIL, f"--bad-bands refers to bands outside 1-{len(wl)}", True))
    if meta.fwhm is None:
        add(Issue("NO_FWHM", INFO, "no fwhm: support built from the local sampling step"))
    return out


# ----------------------------------------------------------------------------- M2
def _median_pos(vals: list[float]) -> float | None:
    near = sorted(g for g in vals if g > 0)
    n = len(near)
    return None if not n else near[n // 2] if n % 2 else (near[n // 2 - 1] + near[n // 2]) / 2


def local_steps(centers: list[float], window: int = 2) -> list[float | None]:
    """Robust local sampling step of every declared center (median of nearby positive spacings)."""
    n = len(centers)
    if n < 2:
        return [None] * n
    sorted_ok = all(map(le, centers, islice(centers, 1, None)))
    order = None if sorted_ok else sorted(range(n), key=centers.__getitem__)
    s = centers if sorted_ok else [centers[i] for i in order]
    gaps = list(map(sub, islice(s, 1, None), s))
    res: list[float | None] = [None] * n
    if window == 2 and n >= 5 and min(gaps) > 0.0:
        for r in (0, 1, n - 2, n - 1):
            res[r] = _median_pos(gaps[max(0, r - 2): r + 2])
        for r in range(2, n - 2):
            a, b, c, d = gaps[r - 2], gaps[r - 1], gaps[r], gaps[r + 1]
            if a > b:
                a, b = b, a
            if c > d:
                c, d = d, c
            res[r] = ((a if a > c else c) + (b if b < d else d)) * 0.5
    else:
        for r in range(n):
            res[r] = _median_pos(gaps[max(0, r - window): r + window])
    if sorted_ok:
        return res
    out: list[float | None] = [None] * n
    for r, idx in enumerate(order):
        out[idx] = res[r]
    return out


def build_support(centers: list[float], fwhm: list[float] | None, valid: list[bool],
                  tol: float = 0.5) -> list[Interval]:
    """Union of half-maximum intervals of valid bands (width = fwhm, else local step), plus
    every gap between two valid bands A < C with C_lo - A_hi <= tol x min(width_A, width_C).

    The pairwise rule makes the support monotone in the set of valid bands. Pass 1 merges
    overlap and sound adjacent pairs; Pass 2 checks any remaining gaps against all pairs."""
    if not centers:
        return []
    widths = fwhm if fwhm is not None else local_steps(centers)
    if all(valid) and (fwhm is not None and min(widths) > 0):
        cs, ws = centers, widths
    else:
        cs, ws = list(compress(centers, valid)), list(compress(widths, valid))
        if not all(ws):
            cs, ws = [c for c, w in zip(cs, ws) if w], [w for w in ws if w]
    if not cs:
        return []
    for _ in (0, 1):  # pass 0 assumes ascending left edges; pass 1 runs only if unsorted
        w0 = ws[0]
        cur_lo, cur_hi, cur_w = cs[0] - w0 * 0.5, cs[0] + w0 * 0.5, w0
        prev_lo, out, unsorted = cur_lo, [], False
        for c, w in islice(zip(cs, ws), 1, None):
            hw = w * 0.5
            lo, hi = c - hw, c + hw
            if lo < prev_lo:
                unsorted = True
                break
            prev_lo = lo
            if lo <= cur_hi:
                if hi > cur_hi or (hi == cur_hi and w > cur_w):
                    cur_hi, cur_w = hi, w
            elif lo - cur_hi <= tol * (cur_w if cur_w < w else w):
                cur_hi, cur_w = hi, w
            else:
                out.append((cur_lo, cur_hi))
                cur_lo, cur_hi, cur_w = lo, hi, w
        if not unsorted:
            out.append((cur_lo, cur_hi))
            break
        order = sorted(range(len(cs)), key=lambda i: (cs[i] - ws[i] * 0.5, cs[i] + ws[i] * 0.5, ws[i]))
        cs, ws = [cs[i] for i in order], [ws[i] for i in order]
    if len(out) < 2 or tol <= 0.0:
        return out
    los = [c - w * 0.5 for c, w in zip(cs, ws)]
    his = [c + w * 0.5 for c, w in zip(cs, ws)]
    max_w = max(ws)
    reach = tol * max_w
    back = reach + max_w
    merged = [out[0]]
    for nxt in out[1:]:  # a qualifying pair (A, C) straddles the gap with both edges within reach of it
        left, right = merged[-1][1], nxt[0]
        a0, c0, c1 = bisect_left(los, right - back), bisect_left(los, right), bisect_right(los, left + reach)
        lefts = list(zip(his[a0:c0], ws[a0:c0]))
        if any(c_lo - a_hi <= tol * (a_w if a_w < c_w else c_w)
               for c_lo, c_w in zip(los[c0:c1], ws[c0:c1]) for a_hi, a_w in lefts):
            merged[-1] = (merged[-1][0], nxt[1])
        else:
            merged.append(nxt)
    return merged


# ----------------------------------------------------------------------------- M3
def measure(band: TargetBand, support: list[Interval], his: list[float] | None = None):
    """Exact (center, width, coverage, shift, gaps) of one target band against the support."""
    x0, x1, t0 = band._x0, band._x1, band.total
    his = his if his is not None else [b for _, b in support]
    k = bisect_left(his, x0)
    if k < len(support) and support[k][0] <= x0 and support[k][1] >= x1:
        return band.center, band.width, 1.0, 0.0, []
    c0 = c1 = prev0 = 0.0
    gaps: list[Gap] = []
    cursor = x0
    while k < len(support) and support[k][0] < x1:
        a, b = max(support[k][0], x0), min(support[k][1], x1)
        p0, p1 = band.cum(a)
        if a > cursor and p0 > prev0:
            gaps.append(Gap(cursor, a, (p0 - prev0) / t0))
        q0, q1 = band.cum(b)
        c0, c1, prev0, cursor, k = c0 + q0 - p0, c1 + q1 - p1, q0, b, k + 1
    if cursor < x1 and t0 > prev0:
        gaps.append(Gap(cursor, x1, (t0 - prev0) / t0))
    return band.center, band.width, c0 / t0, (c1 / c0 - band._rel_c) if c0 > 0 else None, gaps


def decide(coverage: float | None, shift: float | None, width: float,
           cfg: AuditConfig = AuditConfig()) -> tuple[str, list[str]]:
    if not coverage or shift is None:
        return FAIL, ["no valid input under the response"]
    if coverage >= cfg.pass_coverage:
        return PASS, []
    rel = abs(shift) / width
    reasons = [f"coverage {coverage:.1%}", f"center shift {shift:+.2f} nm ({rel:.1%} of width)"]
    return (FAIL if coverage < cfg.fail_coverage or rel > cfg.fail_shift else WARN), reasons


def audit(meta: SourceMeta, sensor: str, bands: list[TargetBand], cfg: AuditConfig = AuditConfig(),
          parse_issues: list[Issue] | None = None) -> Report:
    issues = list(parse_issues or []) + check_header(meta)
    units, wl = normalize_units(meta.units), list(meta.wavelength or [])
    support: list[Interval] = []
    valid: list[bool] = []
    results: list[BandResult] = []
    if any(i.blocking for i in issues):
        why = "blocked by header: " + ", ".join(sorted({i.code for i in issues if i.blocking}))
        results = [BandResult(b.name, b.center, b.width, None, None, [], FAIL, [why]) for b in bands]
        mode, n_valid = "blocked", 0
    else:
        f = nm_factor(units)
        valid = [True] * len(wl) if meta.bbl is None else list(map(bool, meta.bbl))
        for i in meta.bad_bands:
            valid[i] = False
        n_valid = len(wl) if (meta.bbl is None and not meta.bad_bands) else sum(valid)
        wl = wl if f == 1.0 else [x * f for x in wl]
        fw = None if not meta.fwhm else (meta.fwhm if f == 1.0 else [x * f for x in meta.fwhm])
        support = build_support(wl, fw, valid)
        n, his, append, br = len(support), [b for _, b in support], results.append, BandResult
        s0, s1 = support[0] if n else (1.0, 0.0)
        for b in bands:
            x0, x1 = b._x0, b._x1
            if s0 <= x0 and x1 <= s1:
                append(br(b.name, b.center, b.width, 1.0, 0.0, [], PASS, []))
                continue
            if n > 1:
                k = bisect_left(his, x0)
                if k < n:
                    s0, s1 = support[k]
                    if s0 <= x0 and x1 <= s1:
                        append(br(b.name, b.center, b.width, 1.0, 0.0, [], PASS, []))
                        continue
            center, width, cov, shift, gaps = measure(b, support, his)
            append(br(b.name, center, width, cov, shift, gaps, *decide(cov, shift, width, cfg)))
        mode = "fwhm" if meta.fwhm else "sampling"
    verdict = PASS
    for i in issues:
        if i.severity == FAIL:
            verdict = FAIL
            break
        if i.severity == WARN:
            verdict = WARN
    if verdict != FAIL:
        for r in results:
            if r.verdict == FAIL:
                verdict = FAIL
                break
            if r.verdict == WARN:
                verdict = WARN
    return Report(meta.origin, sensor, units, len(wl) if meta.bands is None else meta.bands, n_valid, issues,
                  support, results, verdict, mode, list(zip(wl, valid)))

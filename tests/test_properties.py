"""Hypothesis property-based tests for banddoctor mathematical invariants."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
sys.path.insert(0, str(ROOT / "benchmarks" / "reference"))

import banddoctor_ref as ref  # noqa: E402
import banddoctor_ref.support as ref_support  # noqa: E402
from exact import exact_coverage  # noqa: E402

from banddoctor import AuditConfig, SourceMeta, TargetBand, audit, build_support, check_header, decide, measure  # noqa: E402
from banddoctor.core import FAIL, PASS, WARN, local_steps  # noqa: E402


# ----------------------------------------------------------------------------- strategies
@st.composite
def srf_band(draw) -> TargetBand:
    """Arbitrary piecewise-linear SRF with >= 3 strictly increasing wavelengths and positive peak."""
    n = draw(st.integers(min_value=3, max_value=25))
    lo = draw(st.floats(min_value=400.0, max_value=2200.0, allow_nan=False, allow_infinity=False))
    steps = draw(
        st.lists(
            st.floats(min_value=0.5, max_value=15.0, allow_nan=False, allow_infinity=False),
            min_size=n - 1,
            max_size=n - 1,
        )
    )
    wl = [lo]
    for s in steps:
        wl.append(wl[-1] + s)
    raw = draw(
        st.lists(st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False), min_size=n, max_size=n)
    )
    peak_idx = draw(st.integers(min_value=0, max_value=n - 1))
    raw[peak_idx] = 1.0
    return TargetBand("T", wl, raw)


@st.composite
def disjoint_support(draw, lo: float = 350.0, hi: float = 2600.0) -> list[tuple[float, float]]:
    """Sorted disjoint closed intervals."""
    k = draw(st.integers(min_value=0, max_value=8))
    if k == 0:
        return []
    pts = sorted(
        draw(
            st.lists(
                st.floats(min_value=lo, max_value=hi, allow_nan=False, allow_infinity=False),
                min_size=2 * k,
                max_size=2 * k,
                unique=True,
            )
        )
    )
    return [(pts[2 * i], pts[2 * i + 1]) for i in range(k)]


@st.composite
def band_cloud(draw, min_n: int = 1, max_n: int = 14):
    """Random (centers, fwhm, valid, tol) tuple."""
    n = draw(st.integers(min_value=min_n, max_value=max_n))
    centers = draw(
        st.lists(
            st.floats(min_value=400.0, max_value=600.0, allow_nan=False, allow_infinity=False), min_size=n, max_size=n
        )
    )
    widths = draw(
        st.lists(
            st.floats(min_value=0.5, max_value=30.0, allow_nan=False, allow_infinity=False), min_size=n, max_size=n
        )
    )
    valid = draw(st.lists(st.booleans(), min_size=n, max_size=n))
    tol = draw(st.sampled_from([0.0, 0.25, 0.5, 1.0]))
    return centers, widths, valid, tol


def _brute_support(centers: list[float], fwhm: list[float], valid: list[bool], tol: float) -> list[tuple[float, float]]:
    """O(n^2) declarative specification of pairwise gap-filled valid support."""
    items = [(c - w * 0.5, c + w * 0.5, w) for c, w, ok in zip(centers, fwhm, valid) if ok and w]
    if not items:
        return []
    segs = [(lo, hi) for lo, hi, _ in items]
    for i, (_, ha, wa) in enumerate(items):
        for j, (lb, _, wb) in enumerate(items):
            if i != j and ha < lb and lb - ha <= tol * min(wa, wb):
                segs.append((ha, lb))
    segs.sort()
    out = [segs[0]]
    for lo, hi in segs[1:]:
        if lo <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def _is_subset(small: list[tuple[float, float]], big: list[tuple[float, float]], eps: float = 1e-12) -> bool:
    return all(any(A - eps <= a and b <= B + eps for A, B in big) for a, b in small)


# ----------------------------------------------------------------------------- exact integration & conservation
@settings(max_examples=120, deadline=None)
@given(band=srf_band(), sup=disjoint_support())
def test_measure_matches_exact_rational(band: TargetBand, sup: list[tuple[float, float]]):
    _, _, cov, shift, gaps = measure(band, sup)
    ex_cov, ex_shift = exact_coverage(band.wavelength, band.response, sup)
    assert 0.0 <= cov <= 1.0 + 1e-15
    assert cov == pytest.approx(ex_cov, abs=1e-12)
    if ex_shift is None:
        assert shift is None
    else:
        assert shift is not None and shift == pytest.approx(ex_shift, abs=1e-9)
    # Gap-loss conservation: coverage + sum(lost) == 1.0
    assert cov + sum(g.lost for g in gaps) == pytest.approx(1.0, abs=1e-12)
    for g in gaps:
        assert band.wavelength[0] - 1e-12 <= g.lo < g.hi <= band.wavelength[-1] + 1e-12
        assert g.lost > 0.0
    for g1, g2 in zip(gaps, gaps[1:]):
        assert g1.hi <= g2.lo


# ----------------------------------------------------------------------------- support & monotonicity
@settings(max_examples=200, deadline=None)
@given(cloud=band_cloud())
def test_build_support_matches_brute_force_spec(cloud):
    centers, widths, valid, tol = cloud
    got = build_support(centers, widths, valid, tol=tol)
    exp = _brute_support(centers, widths, valid, tol=tol)
    assert got == exp


@settings(max_examples=150, deadline=None)
@given(cloud=band_cloud(min_n=2, max_n=12), drop=st.data())
def test_support_and_coverage_monotone_in_valid_mask(cloud, drop):
    centers, widths, valid, tol = cloud
    # Build a subset mask valid_sub <= valid
    valid_sub = [ok and drop.draw(st.booleans()) for ok in valid]
    s_full = build_support(centers, widths, valid, tol=tol)
    s_sub = build_support(centers, widths, valid_sub, tol=tol)
    assert _is_subset(s_sub, s_full)
    # Coverage on a band spanning the cloud can never increase when bands are dropped
    lo, hi = min(centers) - 5.0, max(centers) + 5.0
    mid = (lo + hi) * 0.5
    if lo < mid < hi:
        band = TargetBand("B", [lo, mid, hi], [0.0, 1.0, 0.0])
        assert measure(band, s_sub)[2] <= measure(band, s_full)[2] + 1e-12


def test_minimal_counterexample_breaks_reference_monotonicity():
    """Minimal 3-band case where marking the middle band bad *raises* coverage in the reference engine."""
    centers = [100.0, 107.0, 114.0]
    fwhm = [10.0, 1.0, 10.0]
    band_new = TargetBand("M", [95.0, 107.0, 119.0], [0.0, 1.0, 0.0])
    band_ref = ref.TargetBand("M", [95.0, 107.0, 119.0], [0.0, 1.0, 0.0])

    # Reference engine (adjacent-only gap merge): removing band B raises support and coverage!
    r_all = ref.audit(ref.SourceMeta(centers, fwhm, [1.0, 1.0, 1.0], "nm", 3), "T", [band_ref])
    r_drop = ref.audit(ref.SourceMeta(centers, fwhm, [1.0, 0.0, 1.0], "nm", 3), "T", [band_ref])
    assert not _is_subset(r_drop.support, r_all.support), "expected reference engine to violate subset monotonicity"
    assert r_drop.bands[0].coverage > r_all.bands[0].coverage + 0.05

    # Refactored engine (pairwise gap-fill): monotone!
    n_all = audit(SourceMeta(centers, fwhm, [1.0, 1.0, 1.0], "nm", 3), "T", [band_new])
    n_drop = audit(SourceMeta(centers, fwhm, [1.0, 0.0, 1.0], "nm", 3), "T", [band_new])
    assert _is_subset(n_drop.support, n_all.support)
    assert n_drop.bands[0].coverage <= n_all.bands[0].coverage + 1e-12


# ----------------------------------------------------------------------------- permutation, translation, scaling
@settings(max_examples=120, deadline=None)
@given(cloud=band_cloud(min_n=2, max_n=12), data=st.data())
def test_build_support_permutation_invariant(cloud, data):
    centers, widths, valid, tol = cloud
    perm = data.draw(st.permutations(range(len(centers))))
    s1 = build_support(centers, widths, valid, tol=tol)
    s2 = build_support([centers[i] for i in perm], [widths[i] for i in perm], [valid[i] for i in perm], tol=tol)
    assert s1 == s2
    # Also permutation-invariant in sampling-step mode (fwhm=None) whenever centers are distinct
    if len(set(centers)) == len(centers):
        s3 = build_support(centers, None, valid, tol=tol)
        s4 = build_support([centers[i] for i in perm], None, [valid[i] for i in perm], tol=tol)
        assert s3 == s4


@settings(max_examples=80, deadline=None)
@given(
    n=st.integers(min_value=5, max_value=30),
    step=st.floats(min_value=5.0, max_value=20.0, allow_nan=False, allow_infinity=False),
    fwhm_ratio=st.floats(min_value=0.7, max_value=1.4, allow_nan=False, allow_infinity=False),
    delta=st.floats(min_value=-200.0, max_value=500.0, allow_nan=False, allow_infinity=False),
)
def test_translation_equivariance(n: int, step: float, fwhm_ratio: float, delta: float):
    centers = [500.0 + i * step for i in range(n)]
    widths = [step * fwhm_ratio] * n
    valid = [i != n // 2 for i in range(n)]
    sup = build_support(centers, widths, valid)
    sup_t = build_support([c + delta for c in centers], widths, valid)
    assert len(sup) == len(sup_t)
    for (a, b), (at, bt) in zip(sup, sup_t):
        assert at == pytest.approx(a + delta, abs=1e-10)
        assert bt == pytest.approx(b + delta, abs=1e-10)
    b0 = TargetBand("B", [centers[1], centers[n // 2], centers[-2]], [0.0, 1.0, 0.0])
    bt = TargetBand("B", [x + delta for x in b0.wavelength], b0.response)
    c0, w0, cov0, sh0, _ = measure(b0, sup)
    ct, wt, covt, sht, _ = measure(bt, sup_t)
    assert ct == pytest.approx(c0 + delta, abs=1e-10)
    assert wt == pytest.approx(w0, abs=1e-10)
    assert covt == pytest.approx(cov0, abs=1e-12)
    if sh0 is None:
        assert sht is None
    else:
        assert sht == pytest.approx(sh0, abs=1e-10)


@settings(max_examples=80, deadline=None)
@given(
    n=st.integers(min_value=8, max_value=40),
    step=st.floats(min_value=5.0, max_value=15.0, allow_nan=False, allow_infinity=False),
    fwhm_ratio=st.floats(min_value=0.8, max_value=1.3, allow_nan=False, allow_infinity=False),
    um_alias=st.sampled_from(["um", "\u00b5m", "\u03bcm", "Micrometers", "microns"]),
)
def test_unit_scaling_invariance_nm_vs_um(n: int, step: float, fwhm_ratio: float, um_alias: str):
    wl = [400.0 + i * step for i in range(n)]
    fw = [step * fwhm_ratio] * n
    bbl = [0.0 if i == n // 2 else 1.0 for i in range(n)]
    band = TargetBand("B", [wl[1], wl[n // 2], wl[-2]], [0.0, 1.0, 0.0])
    rep_nm = audit(SourceMeta(wl, fw, bbl, "nm", n), "T", [band])
    rep_um = audit(SourceMeta([x / 1000.0 for x in wl], [x / 1000.0 for x in fw], bbl, um_alias, n), "T", [band])
    assert rep_nm.verdict == rep_um.verdict
    assert rep_nm.mode == rep_um.mode == "fwhm"
    assert rep_nm.bands[0].coverage == pytest.approx(rep_um.bands[0].coverage, abs=1e-12)
    if rep_nm.bands[0].shift is not None:
        assert rep_nm.bands[0].shift == pytest.approx(rep_um.bands[0].shift, abs=1e-9)


# ----------------------------------------------------------------------------- decision & header invariants
@settings(max_examples=150, deadline=None)
@given(
    cov=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    shift=st.floats(min_value=-100.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    width=st.floats(min_value=1.0, max_value=200.0, allow_nan=False, allow_infinity=False),
)
def test_decide_partition_and_pass_gating(cov: float, shift: float, width: float):
    cfg = AuditConfig()
    v, reasons = decide(cov, shift, width, cfg)
    assert v in (PASS, WARN, FAIL)
    if cov == 0.0:
        assert v == FAIL
    elif cov >= cfg.pass_coverage:
        assert v == PASS and reasons == []
    elif cov < cfg.fail_coverage or abs(shift) / width > cfg.fail_shift:
        assert v == FAIL and reasons
    else:
        assert v == WARN and reasons


@settings(max_examples=80, deadline=None)
@given(
    n=st.integers(min_value=2, max_value=30),
    bad_val=st.sampled_from([float("nan"), float("inf"), float("-inf")]),
    field_name=st.sampled_from(["wavelength", "fwhm", "bbl"]),
)
def test_nonfinite_always_blocks(n: int, bad_val: float, field_name: str):
    wl = [400.0 + 10.0 * i for i in range(n)]
    fw = [10.0] * n
    bbl = [1.0] * n
    arr = {"wavelength": wl, "fwhm": fw, "bbl": bbl}[field_name]
    arr[n // 2] = bad_val
    issues = check_header(SourceMeta(wl, fw, bbl, "nm", n))
    assert any(i.code == "NONFINITE" and i.blocking for i in issues)


@settings(max_examples=80, deadline=None)
@given(
    xs=st.lists(
        st.floats(min_value=100.0, max_value=3000.0, allow_nan=False, allow_infinity=False), min_size=2, max_size=40
    )
)
def test_local_steps_fast_path_matches_reference(xs: list[float]):
    got = local_steps(xs)
    exp = ref_support.local_steps(xs)
    assert len(got) == len(exp)
    for a, b in zip(got, exp):
        if b is None:
            assert a is None
        else:
            assert a is not None and math.isclose(a, b, rel_tol=1e-15, abs_tol=1e-15)

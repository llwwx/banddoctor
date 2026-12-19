"""Ablation variants of the three mechanisms, assembled from core building blocks.

The shipped engine contains only the winning configuration; the degraded/replacement
variants used by the ablation live here so that the core stays free of experiment switches.
"""

from __future__ import annotations

from banddoctor.core import (
    FAIL,
    PASS,
    WARN,
    AuditConfig,
    SourceMeta,
    build_support,
    check_header,
    decide,
    nm_factor,
    normalize_units,
)

SUPPORTS = ["gap_aware", "no_tol", "step_only", "bridge", "envelope"]
V1 = dict(pass_coverage=0.99, fail_coverage=0.90, warn_shift=0.02, fail_shift=0.10)


def prepare(meta: SourceMeta, m1: bool):
    """Return (blocked, header_fail, codes, centers_nm, fwhm_nm, valid)."""
    if m1:
        issues = check_header(meta)
        codes = frozenset(i.code for i in issues)
        hdr_fail = any(i.severity == FAIL for i in issues)
        if any(i.blocking for i in issues):
            return True, hdr_fail, codes, [], None, []
        f = nm_factor(normalize_units(meta.units))
        wl, fw, bbl = list(meta.wavelength), meta.fwhm, meta.bbl
    else:  # trust whatever is declared, like common tooling
        codes, hdr_fail = frozenset(), False
        f = nm_factor(normalize_units(meta.units) or "nm")
        n = len(meta.wavelength) if meta.bands is None else min(len(meta.wavelength), meta.bands)
        wl = list(meta.wavelength[:n])
        fw = meta.fwhm if meta.fwhm is not None and len(meta.fwhm) == n else None
        bbl = meta.bbl if meta.bbl is not None and len(meta.bbl) == n else None
        if not wl:
            return True, False, codes, [], None, []
    centers = [x * f for x in wl]
    fwhm = [x * f for x in fw] if fw is not None else None
    valid = [(bbl is None or bbl[i] != 0) and i not in set(meta.bad_bands) for i in range(len(centers))]
    return False, hdr_fail, codes, centers, fwhm, valid


def support_for(kind: str, centers, fwhm, valid):
    vc = [c for c, ok in zip(centers, valid) if ok]
    if not vc:
        return []
    if kind == "envelope":  # naive first/last envelope of all declared bands
        return [(min(centers), max(centers))]
    if kind == "bridge":  # linear interpolation across deleted bands / absorption windows
        return [(min(vc), max(vc))]
    if kind == "no_tol":
        return build_support(centers, fwhm, valid, tol=0.0)
    if kind == "step_only":
        return build_support(centers, None, valid)
    return build_support(centers, fwhm, valid)


def verdict(rule: str, cov, shift, width) -> str:
    """Decision rules compared in the M3 ablation."""
    if cov is None or cov <= 0 or shift is None:
        return FAIL
    rel = abs(shift) / width
    if rule == "graded":  # upgraded M3 (shipped)
        return decide(cov, shift, width, AuditConfig())[0]
    if rule == "coverage":  # M3 removed: coverage thresholds only
        c = AuditConfig()
        return PASS if cov >= c.pass_coverage else FAIL if cov < c.fail_coverage else WARN
    cv = PASS if cov >= V1["pass_coverage"] else WARN if cov >= V1["fail_coverage"] else FAIL
    sv = PASS if rel <= V1["warn_shift"] else WARN if rel <= V1["fail_shift"] else FAIL
    if rule == "or_v1":  # pre-upgrade joint rule: worst of coverage grade and shift grade
        return max(cv, sv, key=[PASS, WARN, FAIL].index)
    if rule == "shift":
        return sv
    raise ValueError(rule)

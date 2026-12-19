"""Header consistency and physical-unit checks (innovation module M1)."""

from __future__ import annotations

import math

from .model import FAIL, INFO, WARN, Issue, SourceMeta
from .units import PLAUSIBLE_NM, normalize_units, to_nm_factor


def _where(idx: list[int], wl: list[float], limit: int = 4) -> str:
    parts = [f"band {i + 1}->{i + 2}: {wl[i]:g} -> {wl[i + 1]:g}" for i in idx[:limit]]
    more = f" (+{len(idx) - limit} more)" if len(idx) > limit else ""
    return "; ".join(parts) + more


def check_header(meta: SourceMeta) -> list[Issue]:
    issues: list[Issue] = []
    wl = meta.wavelength or []
    if not wl:
        return [Issue("NO_WAVELENGTH", FAIL, "no wavelength values declared", True)]

    for name, arr in (("wavelength", wl), ("fwhm", meta.fwhm), ("bbl", meta.bbl)):
        if arr and any(not math.isfinite(x) for x in arr):
            issues.append(Issue("NONFINITE", FAIL, f"{name} contains NaN/Inf", True))

    n_ref = meta.bands if meta.bands is not None else len(wl)
    if meta.bands is None and meta.origin.lower().endswith(".hdr"):
        issues.append(Issue("BANDS_MISSING", WARN, "header has no 'bands' field; lengths checked against wavelength"))
    if len(wl) != n_ref:
        issues.append(Issue("LEN_WAVELENGTH", FAIL,
                            f"bands = {n_ref} but wavelength has {len(wl)} values", True))
    for name, arr in (("fwhm", meta.fwhm), ("bbl", meta.bbl)):
        if arr is not None and len(arr) != n_ref:
            issues.append(Issue(f"LEN_{name.upper()}", FAIL,
                                f"bands = {n_ref} but {name} has {len(arr)} values", True))

    units = normalize_units(meta.units)
    if meta.units is None or not str(meta.units).strip():
        issues.append(Issue("UNITS_MISSING", FAIL, "wavelength units not declared; refusing to guess", True))
    elif units is None:
        issues.append(Issue("UNITS_UNKNOWN", FAIL, f"wavelength units {meta.units!r} not recognised (nm or um)", True))
    else:
        f = to_nm_factor(units)
        lo, hi = min(wl) * f, max(wl) * f
        if lo < PLAUSIBLE_NM[0] or hi > PLAUSIBLE_NM[1]:
            alt = "um" if units == "nm" else "nm"
            g = to_nm_factor(alt)
            hint = ""
            if PLAUSIBLE_NM[0] <= min(wl) * g and max(wl) * g <= PLAUSIBLE_NM[1]:
                hint = f"; the values are consistent with '{alt}'"
            issues.append(Issue("UNITS_MAGNITUDE", FAIL,
                                f"declared '{meta.units}' but values span {min(wl):g}-{max(wl):g} "
                                f"({lo:g}-{hi:g} nm), outside {PLAUSIBLE_NM[0]:g}-{PLAUSIBLE_NM[1]:g} nm{hint}",
                                True))

    dup = [i for i in range(len(wl) - 1) if wl[i + 1] == wl[i]]
    inv = [i for i in range(len(wl) - 1) if wl[i + 1] < wl[i]]
    if dup:
        issues.append(Issue("DUPLICATE_WAVELENGTH", FAIL, "repeated wavelength at " + _where(dup, wl)))
    if inv:
        issues.append(Issue("ORDER_INVERSION", FAIL,
                            "wavelength decreases (detector junction or unsorted table) at " + _where(inv, wl)))

    if meta.fwhm is not None and any(x <= 0 for x in meta.fwhm if math.isfinite(x)):
        issues.append(Issue("FWHM_NONPOSITIVE", FAIL, "fwhm contains values <= 0", True))
    if meta.bbl is not None and any(x not in (0.0, 1.0) for x in meta.bbl if math.isfinite(x)):
        issues.append(Issue("BBL_VALUE", FAIL, "bbl must contain only 0 or 1", True))
    bad_user = [i for i in meta.bad_bands if not 0 <= i < len(wl)]
    if bad_user:
        issues.append(Issue("BAD_BAND_INDEX", FAIL, f"--bad-bands refers to missing bands {[i + 1 for i in bad_user]}",
                            True))
    if meta.fwhm is None:
        issues.append(Issue("NO_FWHM", INFO, "no fwhm: support built from the local sampling step"))
    return issues


def blocking(issues: list[Issue]) -> bool:
    return any(i.blocking for i in issues)

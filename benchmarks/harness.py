"""Fault injection, naive resampling and ground-truth error labels.

A *case* is one source instrument + the metadata file that describes it (possibly
broken). The naive pipeline reads the declared metadata exactly like common tooling does
(drop bbl bands, ``np.interp`` with flat extrapolation, SRF-weighted average) and its
result is compared with the true target-band reflectance (true spectrum x target SRF).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from spectra import WL

from banddoctor import SourceMeta, TargetBand, load_sensor, sensor_ids
from banddoctor.core import nm_factor, normalize_units

WATER = [(1340.0, 1460.0), (1790.0, 1960.0)]
FAULTS = [
    "healthy",
    "narrow_fwhm",
    "water_gap",
    "deleted_gap",
    "edge_truncation",
    "random_dropout",
    "unit_mismatch",
    "missing_units",
    "length_desync",
    "order_inversion",
    "duplicate_wavelength",
]
HEADER_FAULTS = {"unit_mismatch", "missing_units", "length_desync", "order_inversion", "duplicate_wavelength"}
COVERAGE_FAULTS = ["healthy", "narrow_fwhm", "water_gap", "deleted_gap", "edge_truncation", "random_dropout"]
ROOT_CAUSE = {
    "unit_mismatch": {"UNITS_MAGNITUDE"},
    "missing_units": {"UNITS_MISSING"},
    "length_desync": {"LEN_WAVELENGTH", "LEN_FWHM", "LEN_BBL"},
    "order_inversion": {"ORDER_INVERSION"},
    "duplicate_wavelength": {"DUPLICATE_WAVELENGTH"},
}
TAU = 0.005  # reflectance units: a band is distorted when P95 |naive - truth| exceeds this


@dataclass
class Case:
    fault: str
    meta: SourceMeta  # what the file declares
    data_centers: np.ndarray  # physical centers of the bands actually stored, nm
    data_fwhm: np.ndarray
    ref_centers: np.ndarray  # the same instrument without the fault (clean reference pipeline)
    ref_fwhm: np.ndarray
    info: dict = field(default_factory=dict)
    data_gain: np.ndarray | None = None  # radiometric error of detector-edge bands


def regular_grid(rng: np.random.Generator, ratio: tuple[float, float] = (1.0, 1.3)) -> tuple[np.ndarray, np.ndarray]:
    step = rng.uniform(6.0, 12.0)
    lo = rng.uniform(370.0, 400.0)
    hi = rng.uniform(2480.0, 2520.0)
    c = np.arange(lo, hi, step)
    f = np.full_like(c, step) * rng.uniform(*ratio)
    return np.round(c, 3), np.round(f, 3)


def _in_windows(c: np.ndarray, windows: list[tuple[float, float]]) -> np.ndarray:
    m = np.zeros(c.shape, bool)
    for a, b in windows:
        m |= (c >= a) & (c <= b)
    return m


def _jitter_windows(rng: np.random.Generator) -> list[tuple[float, float]]:
    return [(a + rng.uniform(-20, 20), b + rng.uniform(-20, 20)) for a, b in WATER]


def make_case(fault: str, rng: np.random.Generator) -> Case:
    c, f = regular_grid(rng, (0.75, 0.95) if fault == "narrow_fwhm" else (1.0, 1.3))
    n = len(c)
    meta = SourceMeta(wavelength=c.tolist(), fwhm=f.tolist(), bbl=[1.0] * n, units="nm", bands=n, origin=fault)
    case = Case(fault, meta, c, f, c, f)
    if fault in ("healthy", "narrow_fwhm"):
        return case
    if fault == "water_gap":
        bad = _in_windows(c, _jitter_windows(rng))
        meta.bbl = (~bad).astype(float).tolist()
    elif fault == "deleted_gap":
        keep = ~_in_windows(c, _jitter_windows(rng))
        no_fwhm = rng.random() < 0.5
        case = Case(
            fault,
            SourceMeta(
                wavelength=c[keep].tolist(),
                fwhm=None if no_fwhm else f[keep].tolist(),
                bbl=None,
                units="nm",
                bands=int(keep.sum()),
                origin=fault,
            ),
            c[keep],
            f[keep],
            c,
            f,
            {"no_fwhm": no_fwhm},
        )
    elif fault == "edge_truncation":
        lo, hi = rng.uniform(430, 520), rng.uniform(2100, 2400)
        keep = (c >= lo) & (c <= hi)
        k = int(keep.sum())
        case = Case(
            fault,
            SourceMeta(
                wavelength=c[keep].tolist(), fwhm=f[keep].tolist(), bbl=[1.0] * k, units="nm", bands=k, origin=fault
            ),
            c[keep],
            f[keep],
            c,
            f,
        )
    elif fault == "random_dropout":
        bad = np.zeros(n, bool)
        for _ in range(rng.integers(1, 5)):
            k = int(rng.integers(0, n - 10))
            bad[k : k + int(rng.integers(2, 9))] = True
        meta.bbl = (~bad).astype(float).tolist()
    elif fault == "unit_mismatch":
        if rng.random() < 0.5:
            meta.wavelength = np.round(c / 1000, 6).tolist()
            meta.fwhm = np.round(f / 1000, 6).tolist()
            case.info["kind"] = "um values, nm declared"
        else:
            meta.units = "um"
            case.info["kind"] = "nm values, um declared"
    elif fault == "missing_units":
        meta.units = None
        if rng.random() < 0.5:
            meta.wavelength = np.round(c / 1000, 6).tolist()
            meta.fwhm = np.round(f / 1000, 6).tolist()
            case.info["kind"] = "um values"
    elif fault == "length_desync":
        keep = ~_in_windows(c, _jitter_windows(rng))
        meta.bands = int(keep.sum())
        meta.bbl = keep.astype(float).tolist()
        case.data_centers, case.data_fwhm = c[keep], f[keep]
    elif fault == "order_inversion":
        vnir_end = rng.uniform(1010, 1080)
        swir_start = rng.uniform(900, 990)
        v = c[c <= vnir_end]
        s = np.arange(swir_start, c[-1], c[1] - c[0])
        c2 = np.round(np.concatenate([v, s]), 3)
        f2 = np.full_like(c2, f[0])
        edge = np.concatenate([np.zeros(len(v), bool), s <= v[-1]])  # SWIR detector-edge overlap bands
        ref = np.round(np.concatenate([v, s[s > v[-1]]]), 3)
        case = Case(
            fault,
            SourceMeta(
                wavelength=c2.tolist(), fwhm=f2.tolist(), bbl=[1.0] * len(c2), units="nm", bands=len(c2), origin=fault
            ),
            c2,
            f2,
            ref,
            np.full_like(ref, f[0]),
        )
        case.data_gain = np.where(edge, 1 + rng.choice([-1, 1]) * rng.uniform(0.04, 0.10, len(c2)), 1.0)
    elif fault == "duplicate_wavelength":
        k = int(rng.integers(5, n - 6))
        wl = c.tolist()
        wl[k + 1] = wl[k]  # table typo: band k+1 is declared at band k's wavelength
        meta.wavelength = wl
        case.info["index"] = k + 1
    else:
        raise ValueError(fault)
    return case


# ----------------------------------------------------------------------------- physics
def gaussian_matrix(centers: np.ndarray, fwhm: np.ndarray) -> np.ndarray:
    sig = fwhm[:, None] / 2.3548
    g = np.exp(-0.5 * ((WL[None, :] - centers[:, None]) / sig) ** 2)
    return g / g.sum(1, keepdims=True)


def srf_matrix(bands: list[TargetBand]) -> np.ndarray:
    m = np.zeros((len(bands), len(WL)))
    for i, b in enumerate(bands):
        m[i] = np.interp(WL, b.wavelength, b.response, left=0, right=0)
    return m / m.sum(1, keepdims=True)


def naive_view(meta: SourceMeta, n_data: int) -> tuple[np.ndarray, np.ndarray]:
    """Declared centers (nm) and validity the naive pipeline pairs with the stored bands."""
    units = normalize_units(meta.units) or "nm"
    wl = np.asarray(meta.wavelength, float) * nm_factor(units)
    m = min(n_data, len(wl))
    valid = np.ones(m, bool)
    if meta.bbl is not None:
        bbl = np.asarray(meta.bbl[:m])
        valid[: len(bbl)] &= bbl != 0
    for i in meta.bad_bands:
        if i < m:
            valid[i] = False
    return wl[:m], valid


def naive_resample(xp: np.ndarray, values: np.ndarray, srf_m: np.ndarray) -> np.ndarray:
    """values: (n_spectra x n_src). Returns (n_spectra x n_target)."""
    out = np.empty((values.shape[0], srf_m.shape[0]))
    support = srf_m > 0
    for t in range(srf_m.shape[0]):
        x = WL[support[t]]
        w = srf_m[t, support[t]]
        for s in range(values.shape[0]):
            out[s, t] = np.dot(np.interp(x, xp, values[s]), w) / w.sum()
    return out


def naive_resample_fast(xp: np.ndarray, values: np.ndarray, srf_m: np.ndarray) -> np.ndarray:
    """Same as :func:`naive_resample`, vectorised through an interpolation matrix.

    ``np.interp`` semantics are reproduced exactly (including unsorted ``xp``) by
    interpolating unit vectors.
    """
    eye = np.eye(len(xp))
    a = np.stack([np.interp(WL, xp, eye[k]) for k in range(len(xp))], axis=1)  # (n_wl x n_src)
    return values @ (srf_m @ a).T


@dataclass
class Labels:
    err_p95: np.ndarray  # per target band
    clean_p95: np.ndarray
    distorted: np.ndarray  # bool
    resolvable: np.ndarray  # clean pipeline within tolerance


def label_case(case: Case, lib: np.ndarray, srf_m: np.ndarray, truth: np.ndarray) -> Labels:
    vals = lib @ gaussian_matrix(case.data_centers, case.data_fwhm).T  # (n_spec x n_data)
    if case.data_gain is not None:
        vals = vals * case.data_gain
    xp, valid = naive_view(case.meta, len(case.data_centers))
    est = (
        naive_resample_fast(xp[valid], vals[:, : len(xp)][:, valid], srf_m)
        if valid.any()
        else np.full_like(truth, np.nan)
    )
    ref_vals = lib @ gaussian_matrix(case.ref_centers, case.ref_fwhm).T
    clean = naive_resample_fast(case.ref_centers, ref_vals, srf_m)
    err = np.nan_to_num(np.abs(est - truth), nan=1.0)
    clean_err = np.abs(clean - truth)
    e95 = np.percentile(err, 95, axis=0)
    c95 = np.percentile(clean_err, 95, axis=0)
    return Labels(e95, c95, e95 > TAU, c95 <= TAU)


def targets() -> dict[str, tuple[str, list[TargetBand]]]:
    return {k: load_sensor(k) for k in sensor_ids()}

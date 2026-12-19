"""Old-vs-new equivalence tests: refactored engine vs frozen reference (benchmarks/reference/)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
sys.path.insert(0, str(ROOT / "benchmarks" / "reference"))

import banddoctor_ref as ref  # noqa: E402
from exact import exact_coverage  # noqa: E402
from harness import FAULTS, make_case  # noqa: E402

import banddoctor as new  # noqa: E402

EXAMPLES = sorted((ROOT / "examples" / "healthy").glob("*")) + sorted((ROOT / "examples" / "broken").glob("*"))
SENSORS = new.sensor_ids()


def _compare_reports(r_ref, r_new, bands_new, tol_cov: float = 4e-3, tol_shift: float = 0.15):
    assert r_new.mode == r_ref.mode
    assert r_new.units == r_ref.units
    assert r_new.n_bands == r_ref.n_bands
    assert r_new.n_valid == r_ref.n_valid
    assert [(i.code, i.severity, i.blocking) for i in r_new.issues] == [
        (i.code, i.severity, i.blocking) for i in r_ref.issues
    ]
    assert len(r_new.support) == len(r_ref.support)
    for (a1, b1), (a2, b2) in zip(r_new.support, r_ref.support):
        assert a1 == pytest.approx(a2, abs=1e-12)
        assert b1 == pytest.approx(b2, abs=1e-12)
    assert len(r_new.bands) == len(r_ref.bands)
    for b, old_b, new_b in zip(bands_new, r_ref.bands, r_new.bands):
        assert new_b.name == old_b.name
        if r_new.mode == "blocked":
            assert new_b.coverage is None and old_b.coverage is None
            assert new_b.verdict == old_b.verdict == "FAIL"
            continue
        assert new_b.coverage is not None and old_b.coverage is not None
        assert abs(new_b.coverage - old_b.coverage) <= tol_cov
        if old_b.shift is None or new_b.shift is None:
            # Disagreement can happen only if quadrature error rounds tiny coverage to/from 0
            assert new_b.coverage < tol_cov and old_b.coverage < tol_cov
        else:
            assert abs(new_b.shift - old_b.shift) <= tol_shift
        # Verify refactored matches exact rational integral whenever verdicts could sit near boundary
        if new_b.verdict != old_b.verdict:
            ex_cov, ex_shift = exact_coverage(b.wavelength, b.response, r_new.support)
            assert new_b.coverage == pytest.approx(ex_cov, abs=1e-12)
            assert new_b.verdict == new.decide(ex_cov, ex_shift, b.width)[0]


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: f"{p.parent.name}/{p.name}")
@pytest.mark.parametrize("sensor", ["sentinel2a", "landsat8", "enmap"])
def test_examples_equivalent_to_frozen_reference(path: Path, sensor: str):
    meta_ref, issues_ref = ref.load_source(path)
    meta_new, issues_new = new.load_source(path)
    n_ref, b_ref = ref.load_sensor(sensor)
    n_new, b_new = new.load_sensor(sensor)
    r_ref = ref.audit(meta_ref, n_ref, b_ref, parse_issues=issues_ref)
    r_new = new.audit(meta_new, n_new, b_new, parse_issues=issues_new)
    _compare_reports(r_ref, r_new, b_new)


@pytest.mark.parametrize("fault", FAULTS)
def test_benchmark_faults_equivalent_to_frozen_reference(fault: str):
    rng = np.random.default_rng([99, FAULTS.index(fault)])
    case = make_case(fault, rng)
    ref_meta = ref.SourceMeta(
        wavelength=case.meta.wavelength,
        fwhm=case.meta.fwhm,
        bbl=case.meta.bbl,
        units=case.meta.units,
        bands=case.meta.bands,
        origin=case.meta.origin,
        bad_bands=list(case.meta.bad_bands),
    )
    for sensor in SENSORS:
        n_ref, b_ref = ref.load_sensor(sensor)
        n_new, b_new = new.load_sensor(sensor)
        _compare_reports(ref.audit(ref_meta, n_ref, b_ref), new.audit(case.meta, n_new, b_new), b_new)


@settings(max_examples=60, deadline=None)
@given(
    n=st.integers(min_value=10, max_value=45),
    step=st.floats(min_value=6.0, max_value=18.0, allow_nan=False, allow_infinity=False),
    fwhm_ratio=st.floats(min_value=0.75, max_value=1.35, allow_nan=False, allow_infinity=False),
    drop_idx=st.lists(st.integers(min_value=0, max_value=44), max_size=8, unique=True),
    use_fwhm=st.booleans(),
    units=st.sampled_from(["nm", "um"]),
)
def test_random_uniform_fwhm_equivalent_to_reference(
    n: int, step: float, fwhm_ratio: float, drop_idx: list[int], use_fwhm: bool, units: str
):
    """On uniform-FWHM spectra (where the reference engine's mixed-width monotonicity bug cannot fire),
    the refactored engine matches the reference support identically and integration within quadrature error."""
    scale = 1.0 if units == "nm" else 1e-3
    wl = [(420.0 + i * step) * scale for i in range(n)]
    fw = [step * fwhm_ratio * scale] * n if use_fwhm else None
    bbl = [0.0 if i in drop_idx else 1.0 for i in range(n)]
    m_new = new.SourceMeta(wl, fw, bbl, units, n, "random")
    m_ref = ref.SourceMeta(wl, fw, bbl, units, n, "random")
    n_ref, b_ref = ref.load_sensor("sentinel2a")
    n_new, b_new = new.load_sensor("sentinel2a")
    _compare_reports(ref.audit(m_ref, n_ref, b_ref), new.audit(m_new, n_new, b_new), b_new)

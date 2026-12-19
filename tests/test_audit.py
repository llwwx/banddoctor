import json
from pathlib import Path

import pytest

from banddoctor import SourceMeta, TargetBand, audit, check_header, load_sensor, load_source, load_srf_file

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = json.loads((ROOT / "examples" / "expected.json").read_text(encoding="utf-8"))


def run(src, sensor="sentinel2a"):
    meta, issues = src if isinstance(src, tuple) else (src, [])
    name, bands = load_sensor(sensor)
    return audit(meta, name, bands, parse_issues=issues)


@pytest.mark.parametrize("rel", sorted(EXPECTED))
def test_examples_match_expected(rel):
    exp = EXPECTED[rel]
    rep = run(load_source(ROOT / "examples" / rel), sensor=exp["sensor"])
    assert rep.verdict == exp["verdict"]
    assert sorted({i.code for i in rep.issues if i.severity in ("FAIL", "WARN")}) == exp["issues"]
    assert [b.name for b in rep.bands if b.verdict == "FAIL"] == exp["fail"]
    assert [b.name for b in rep.bands if b.verdict == "WARN"] == exp["warn"]


def test_water_gap_edge_numbers():
    rep = run(load_source(ROOT / "examples/broken/water_gap_edge_truncation.hdr"))
    b = {x.name: x for x in rep.bands}
    assert b["B1"].coverage == pytest.approx(0.389, abs=2e-3)
    assert b["B1"].shift > 0  # only the long-wavelength half of B1 is observed
    assert b["B10"].coverage == 0 and b["B10"].shift is None
    assert b["B12"].coverage == pytest.approx(0.803, abs=2e-3) and b["B12"].shift < 0
    assert b["B12"].gaps[-1].hi > 2255


def test_unit_invariance_nm_vs_um():
    a = run(load_source(ROOT / "examples/healthy/full_range_nm.hdr"))
    b = run(load_source(ROOT / "examples/healthy/full_range_um.json"))
    assert [x.verdict for x in a.bands] == [x.verdict for x in b.bands]
    assert [x.coverage for x in a.bands] == pytest.approx([x.coverage for x in b.bands], abs=1e-12)


def meta(**kw):
    base = dict(wavelength=[400.0, 410, 420, 430], units="nm", bands=4)
    base.update(kw)
    return SourceMeta(**base)


@pytest.mark.parametrize("kw, code", [
    (dict(wavelength=[]), "NO_WAVELENGTH"),
    (dict(bands=5), "LEN_WAVELENGTH"),
    (dict(fwhm=[10.0] * 3), "LEN_FWHM"),
    (dict(bbl=[1.0] * 5), "LEN_BBL"),
    (dict(units=None), "UNITS_MISSING"),
    (dict(units="furlongs"), "UNITS_UNKNOWN"),
    (dict(units="nm", wavelength=[0.4, 0.41, 0.42, 0.43]), "UNITS_MAGNITUDE"),
    (dict(units="um"), "UNITS_MAGNITUDE"),
    (dict(wavelength=[400.0, 410, 410, 430]), "DUPLICATE_WAVELENGTH"),
    (dict(wavelength=[400.0, 420, 410, 430]), "ORDER_INVERSION"),
    (dict(fwhm=[10.0, 0, 10, 10]), "FWHM_NONPOSITIVE"),
    (dict(bbl=[1.0, 2, 1, 1]), "BBL_VALUE"),
    (dict(wavelength=[400.0, float("nan"), 420, 430]), "NONFINITE"),
    (dict(bad_bands=[7]), "BAD_BAND_INDEX"),
])
def test_header_codes(kw, code):
    assert code in {i.code for i in check_header(meta(**kw))}


def test_healthy_header_has_no_fail():
    assert not [i for i in check_header(meta(fwhm=[10.0] * 4)) if i.severity == "FAIL"]


def test_micrometer_alias_spellings():
    for u in ("um", "\u00b5m", "\u03bcm", "Micrometers", "microns"):
        assert not [i for i in check_header(meta(units=u, wavelength=[0.4, 0.41, 0.42, 0.43])) if i.blocking]


def test_bad_bands_open_a_gap():
    wl = [400.0 + 10 * i for i in range(40)]
    band = TargetBand("t", [540.0, 550, 560, 570, 580], [0, 1, 1, 1, 0])
    full = audit(SourceMeta(wl, fwhm=[10.0] * 40, units="nm"), "x", [band])
    cut = audit(SourceMeta(wl, fwhm=[10.0] * 40, units="nm", bad_bands=[15, 16]), "x", [band])
    assert full.bands[0].coverage == pytest.approx(1)
    assert cut.bands[0].coverage < 0.6 and cut.bands[0].verdict == "FAIL"


def test_overlapping_bands_not_double_counted():
    wl = [500.0, 501, 502, 503, 504, 505]
    rep = audit(SourceMeta(wl, fwhm=[40.0] * 6, units="nm"), "x", [TargetBand("t", [480.0, 500, 520], [0, 1, 0])])
    assert rep.bands[0].coverage == pytest.approx(1.0, abs=1e-9)


def test_custom_srf_csv_and_json(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text("wavelength_um,A,B\n0.40,0,0\n0.45,1,0\n0.50,0,1\n0.55,0,0\n", encoding="utf-8")
    name, bands = load_srf_file(p)
    assert [b.name for b in bands] == ["A", "B"] and bands[0].wavelength[0] == pytest.approx(400)
    q = tmp_path / "s.json"
    q.write_text(json.dumps({"name": "X", "units": "nm", "bands": [
        {"name": "A", "wavelength": [400, 450, 500], "response": [0, 2, 0]}]}), encoding="utf-8")
    name, bands = load_srf_file(q)
    assert name == "X" and max(bands[0].response) == 1


def test_custom_srf_requires_units(tmp_path):
    from banddoctor import ParseError
    p = tmp_path / "s.csv"
    p.write_text("wavelength,A\n400,0\n450,1\n500,0\n", encoding="utf-8")
    with pytest.raises(ParseError):
        load_srf_file(p)


@pytest.mark.parametrize("sensor, n", [("sentinel2a", 13), ("sentinel2b", 13), ("landsat8", 9), ("landsat9", 9),
                                       ("enmap", 224)])
def test_builtin_sensors(sensor, n):
    name, bands = load_sensor(sensor)
    assert len(bands) == n and all(max(b.response) == 1 for b in bands)

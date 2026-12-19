import pytest

from banddoctor import ParseError, parse_band_spec, parse_csv, parse_envi_header, parse_json, parse_list

HDR = """ENVI
description = {
  multi-line = description, with {nothing} special }
Bands   =  4
Wavelength Units = Micrometers
; a comment line = ignored
wavelength = { 0.40, 0.41,
   0.42 ,
0.43 }
FWHM = {0.01,0.01,0.01,0.01}
bbl = { 1, 1, 0, 1 }
"""


def test_envi_multiline_case_whitespace():
    meta, issues = parse_envi_header(HDR, "x.hdr")
    assert issues == []
    assert meta.bands == 4
    assert meta.wavelength == [0.40, 0.41, 0.42, 0.43]
    assert meta.fwhm == [0.01] * 4
    assert meta.bbl == [1, 1, 0, 1]
    assert meta.units == "Micrometers"


def test_envi_underscore_key_variant():
    meta, _ = parse_envi_header("ENVI\nbands=2\nwavelength_units = nm\nwavelength={400,410}\n")
    assert meta.units == "nm" and meta.wavelength == [400, 410]


def test_envi_requires_magic():
    with pytest.raises(ParseError):
        parse_envi_header("bands = 3\n")


def test_envi_unterminated_brace():
    with pytest.raises(ParseError):
        parse_envi_header("ENVI\nwavelength = {400, 410\n")


def test_envi_nonnumeric_is_blocking_issue():
    _, issues = parse_envi_header("ENVI\nbands = 2\nwavelength units = nm\nwavelength = {400, abc}\n")
    assert [i.code for i in issues] == ["NONNUMERIC"] and issues[0].blocking


def test_csv_header_units_and_semicolon():
    meta, _ = parse_csv("Wavelength (um);FWHM;BBL\n0.4;0.01;1\n0.41;0.01;0\n")
    assert meta.units == "um" and meta.bbl == [1, 0] and meta.fwhm == [0.01, 0.01]


def test_csv_comment_units_and_headerless():
    meta, _ = parse_csv("# wavelength units: nm\n400,10\n410,10\n")
    assert meta.units == "nm" and meta.wavelength == [400, 410] and meta.fwhm == [10, 10]


def test_csv_without_wavelength_column():
    with pytest.raises(ParseError):
        parse_csv("foo,bar\n1,2\n")


def test_json_key_variants():
    meta, _ = parse_json('{"Wavelength Units": "nm", "Wavelengths": [400, 410], "bands": 2}')
    assert meta.units == "nm" and meta.wavelength == [400, 410] and meta.bands == 2


def test_json_requires_wavelength():
    with pytest.raises(ParseError):
        parse_json('{"fwhm": [1]}')


def test_parse_list_and_ranges():
    assert parse_list("400:430:10") == [400, 410, 420, 430]
    assert parse_list("1, 2,3") == [1, 2, 3]
    assert parse_band_spec("1-3,10") == [0, 1, 2, 9]
    with pytest.raises(ParseError):
        parse_band_spec("0-2")

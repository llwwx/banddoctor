"""CLI contract: exit 0 = no FAIL, 1 = FAIL found, 2 = usage/input error."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from banddoctor.cli import main

EX = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.parametrize(
    "rel, code",
    [
        ("healthy/full_range_nm.hdr", 0),
        ("healthy/full_range_um.json", 0),
        ("broken/unit_nm_declared_um_values.hdr", 1),
        ("broken/water_gap_edge_truncation.hdr", 1),
        ("broken/vnir_swir_inversion.hdr", 1),
    ],
)
def test_exit_codes(rel, code, capsys):
    assert main(["audit", str(EX / rel)]) == code
    assert "summary:" in capsys.readouterr().out


def test_usage_errors_exit_2(tmp_path, capsys):
    assert main(["audit", str(tmp_path / "missing.hdr")]) == 2
    bad = tmp_path / "x.txt"
    bad.write_text("not,a,table\n", encoding="utf-8")
    assert main(["audit", str(bad)]) == 2
    assert main(["audit", str(EX / "healthy/full_range_nm.hdr"), "--sensor", "nope"]) == 2
    assert main(["audit"]) == 2
    capsys.readouterr()


def test_json_report_and_exit(capsys):
    code = main(["audit", str(EX / "broken/water_gap_edge_truncation.hdr"), "--json", "-s", "landsat8"])
    rep = json.loads(capsys.readouterr().out)
    assert code == 1 and rep["verdict"] == "FAIL" and rep["sensor"] == "Landsat 8 OLI"
    assert {"bands", "issues", "support", "counts"} <= set(rep)
    assert rep["counts"]["FAIL"] == sum(b["verdict"] == "FAIL" for b in rep["bands"])


def test_svg_is_wellformed(tmp_path, capsys):
    out = tmp_path / "o.svg"
    main(["audit", str(EX / "broken/water_gap_edge_truncation.hdr"), "--svg", str(out)])
    root = ET.fromstring(out.read_text(encoding="utf-8"))
    assert root.tag.endswith("svg") and len(root) > 20
    capsys.readouterr()


def test_inline_lists_units_override_and_bad_bands(capsys):
    args = ["audit", "--wavelengths", "0.4:2.5:0.01", "--fwhm", ",".join(["0.01"] * 211), "--units", "um"]
    assert main(args) == 0
    assert main(args + ["--bad-bands", "1-10"]) == 1  # removes the B1 region
    capsys.readouterr()


def test_sensors_listing(capsys):
    assert main(["sensors"]) == 0
    out = capsys.readouterr().out
    for k in ("sentinel2a", "sentinel2b", "landsat8", "landsat9", "enmap"):
        assert k in out


@pytest.mark.parametrize(
    "thresholds",
    [
        ["--fail-coverage", "0.9", "--pass-coverage", "0.8"],
        ["--pass-coverage", "nan"],
        ["--fail-coverage", "-0.1"],
        ["--pass-coverage", "1.1"],
    ],
)
def test_invalid_thresholds_rejected(thresholds, capsys):
    assert main(["audit", str(EX / "healthy/full_range_nm.hdr"), *thresholds]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "coverage thresholds" in captured.err


def test_svg_write_error_is_usage_error(tmp_path, capsys):
    assert main(["audit", str(EX / "healthy/full_range_nm.hdr"), "--svg", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "cannot write SVG" in captured.err

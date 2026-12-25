"""CLI and boundary checks for response coverage."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from banddoctor import decide
from banddoctor.cli import main

EX = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.parametrize(
    ("coverage", "shift", "expected"),
    [(0.98, 100.0, "PASS"), (0.60, 2.0, "WARN"), (0.60, -2.0001, "FAIL"), (0.59999, 0.0, "FAIL"), (0.0, None, "FAIL")],
)
def test_coverage_and_shift_boundary(coverage, shift, expected):
    assert decide(coverage, shift, 10.0)[0] == expected


@pytest.mark.parametrize("target", ["source", "response"])
def test_svg_cannot_replace_header_or_response(tmp_path, target, capsys):
    src = tmp_path / "source.hdr"
    srf = tmp_path / "response.csv"
    src.write_bytes((EX / "healthy/full_range_nm.hdr").read_bytes())
    srf.write_bytes(b"wavelength_nm,blue\n450,0\n460,1\n470,0\n")
    path = src if target == "source" else srf
    before = path.read_bytes()
    assert main(["audit", str(src), "--srf", str(srf), "--svg", str(path)]) == 2
    assert "overwrite" in capsys.readouterr().err
    assert path.read_bytes() == before


def test_demo_three_distinct_failure_modes(capsys):
    path = EX / "broken/water_gap_edge_truncation.hdr"
    assert main(["audit", str(path), "--sensor", "sentinel2a", "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    rows = {r["name"]: r for r in report["bands"]}
    assert report["n_valid"] == 149
    assert rows["B10"]["coverage"] == 0
    assert rows["B1"]["coverage"] == pytest.approx(0.389, abs=0.0005)
    assert rows["B12"]["verdict"] == "WARN"

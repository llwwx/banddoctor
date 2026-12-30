"""Python-vs-JavaScript equivalence tests (Node.js) for space/engine.js."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))

from harness import FAULTS, make_case  # noqa: E402

import banddoctor as bd  # noqa: E402
from banddoctor.render import render_svg  # noqa: E402

NODE = shutil.which("node")
SPACE = ROOT / "space"
EXAMPLES = sorted((ROOT / "examples" / "healthy").glob("*")) + sorted((ROOT / "examples" / "broken").glob("*"))
SENSORS = bd.sensor_ids()

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js runtime not found")


def _run_node(js_script: str, payload: dict) -> dict:
    proc = subprocess.run(
        [NODE, "-e", js_script],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        cwd=str(ROOT),
        check=True,
        encoding="utf-8",
    )
    return json.loads(proc.stdout)


NODE_RUNNER = r"""
const fs = require('fs');
const BD = require('./space/engine.js');
const DATA = require('./space/data.js');

const req = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = { examples: [], faults: [], random_support: [], svg_check: null };

for (const ex of req.examples) {
  const [meta, pIssues] = BD.loadSourceText(ex.text, ex.ext, ex.origin);
  const [name, bands] = BD.loadSensorFromLibrary(DATA.sensors, ex.sensor);
  const rep = BD.audit(meta, name, bands, null, pIssues);
  out.examples.push(rep);
  if (ex.want_svg) out.svg_check = BD.renderSvg(rep, bands);
}

for (const fc of req.faults) {
  const [name, bands] = BD.loadSensorFromLibrary(DATA.sensors, fc.sensor);
  const rep = BD.audit(fc.meta, name, bands);
  out.faults.push(rep);
}

for (const rc of req.random_support) {
  const sup = BD.buildSupport(rc.centers, rc.fwhm, rc.valid, rc.tol);
  const band = new BD.TargetBand('T', rc.band_wl, rc.band_r);
  const meas = BD.measure(band, sup);
  out.random_support.push({ support: sup, meas });
}

process.stdout.write(JSON.stringify(out));
"""


def _assert_reports_match(py_rep: bd.Report, js_rep: dict) -> None:
    assert js_rep["verdict"] == py_rep.verdict
    assert js_rep["mode"] == py_rep.mode
    assert js_rep["units"] == py_rep.units
    assert js_rep["n_bands"] == py_rep.n_bands
    assert js_rep["n_valid"] == py_rep.n_valid
    assert [(i["code"], i["severity"], i["blocking"]) for i in js_rep["issues"]] == [
        (i.code, i.severity, i.blocking) for i in py_rep.issues
    ]
    assert len(js_rep["support"]) == len(py_rep.support)
    for (a_py, b_py), (a_js, b_js) in zip(py_rep.support, js_rep["support"]):
        assert a_js == pytest.approx(a_py, abs=1e-12)
        assert b_js == pytest.approx(b_py, abs=1e-12)
    assert len(js_rep["bands"]) == len(py_rep.bands)
    for b_py, b_js in zip(py_rep.bands, js_rep["bands"]):
        assert b_js["name"] == b_py.name
        assert b_js["verdict"] == b_py.verdict
        assert b_js["center"] == pytest.approx(b_py.center, abs=1e-12)
        assert b_js["width"] == pytest.approx(b_py.width, abs=1e-12)
        if b_py.coverage is None:
            assert b_js["coverage"] is None
        else:
            assert b_js["coverage"] == pytest.approx(b_py.coverage, abs=1e-14)
        if b_py.shift is None:
            assert b_js["shift"] is None
        else:
            assert b_js["shift"] == pytest.approx(b_py.shift, abs=1e-11)
        assert len(b_js["gaps"]) == len(b_py.gaps)
        for g_py, g_js in zip(b_py.gaps, b_js["gaps"]):
            assert g_js["lo"] == pytest.approx(g_py.lo, abs=1e-12)
            assert g_js["hi"] == pytest.approx(g_py.hi, abs=1e-12)
            assert g_js["lost"] == pytest.approx(g_py.lost, abs=1e-14)


def test_python_vs_js_full_equivalence():
    ex_req, py_ex = [], []
    for idx, p in enumerate(EXAMPLES):
        text = p.read_text(encoding="utf-8")
        meta, p_issues = bd.load_source(p)
        for sensor in SENSORS:
            name, bands = bd.load_sensor(sensor)
            py_ex.append(bd.audit(meta, name, bands, parse_issues=p_issues))
            ex_req.append(
                {
                    "text": text,
                    "ext": p.suffix.lower(),
                    "origin": str(p),
                    "sensor": sensor,
                    "want_svg": idx == 0 and sensor == "sentinel2a",
                }
            )

    fault_req, py_faults = [], []
    for fault in FAULTS:
        for inst in range(2):
            case = make_case(fault, np.random.default_rng([7, FAULTS.index(fault), inst]))
            meta_dict = {
                "wavelength": case.meta.wavelength,
                "fwhm": case.meta.fwhm,
                "bbl": case.meta.bbl,
                "units": case.meta.units,
                "bands": case.meta.bands,
                "origin": case.meta.origin,
                "bad_bands": list(case.meta.bad_bands),
            }
            for sensor in ("sentinel2a", "landsat8", "enmap"):
                name, bands = bd.load_sensor(sensor)
                py_faults.append(bd.audit(case.meta, name, bands))
                fault_req.append({"meta": meta_dict, "sensor": sensor})

    # Include minimal 3-band monotonicity counterexample + 100 random support/measure inputs
    rng = random.Random(2026)
    rand_req, py_rand = [], []
    cases_rs = [
        ([100.0, 107.0, 114.0], [10.0, 1.0, 10.0], [True, True, True], 0.5, [95.0, 107.0, 119.0], [0.0, 1.0, 0.0]),
        ([100.0, 107.0, 114.0], [10.0, 1.0, 10.0], [True, False, True], 0.5, [95.0, 107.0, 119.0], [0.0, 1.0, 0.0]),
    ]
    for _ in range(100):
        n = rng.randint(1, 16)
        cs = [round(rng.uniform(400.0, 600.0), 3) for _ in range(n)]
        ws = None if rng.random() < 0.25 else [rng.choice([0.5, 1.0, 3.0, 10.0, 25.0]) for _ in range(n)]
        ok = [rng.random() > 0.25 for _ in range(n)]
        tol = rng.choice([0.0, 0.25, 0.5, 1.0])
        b_wl = [420.0, 460.0, 500.0, 540.0, 580.0]
        b_r = [0.0, 0.6, 1.0, 0.4, 0.0]
        cases_rs.append((cs, ws, ok, tol, b_wl, b_r))
    for cs, ws, ok, tol, b_wl, b_r in cases_rs:
        sup = bd.build_support(cs, ws, ok, tol=tol)
        meas = bd.measure(bd.TargetBand("T", b_wl, b_r), sup)
        py_rand.append((sup, meas))
        rand_req.append({"centers": cs, "fwhm": ws, "valid": ok, "tol": tol, "band_wl": b_wl, "band_r": b_r})

    js_out = _run_node(NODE_RUNNER, {"examples": ex_req, "faults": fault_req, "random_support": rand_req})

    for py_r, js_r in zip(py_ex, js_out["examples"]):
        _assert_reports_match(py_r, js_r)
    for py_r, js_r in zip(py_faults, js_out["faults"]):
        _assert_reports_match(py_r, js_r)
    for (py_sup, py_m), js_item in zip(py_rand, js_out["random_support"]):
        assert len(js_item["support"]) == len(py_sup)
        for (a1, b1), (a2, b2) in zip(py_sup, js_item["support"]):
            assert a2 == pytest.approx(a1, abs=1e-12)
            assert b2 == pytest.approx(b1, abs=1e-12)
        assert js_item["meas"]["coverage"] == pytest.approx(py_m[2], abs=1e-14)
        if py_m[3] is None:
            assert js_item["meas"]["shift"] is None
        else:
            assert js_item["meas"]["shift"] == pytest.approx(py_m[3], abs=1e-11)

    # Verify JS SVG renderer produces well-formed SVG matching Python's structure
    py_svg = render_svg(py_ex[0], bd.load_sensor("sentinel2a")[1])
    assert js_out["svg_check"].startswith("<svg ") and js_out["svg_check"].endswith("</svg>\n")
    assert py_svg.count("<polyline") == js_out["svg_check"].count("<polyline")


@pytest.mark.parametrize("spec", ["1-10,3", "95-111", "1-99999999999"])
def test_mask_impact_parity(spec):
    from dataclasses import replace

    from banddoctor.impact import compare

    source = ROOT / "examples/healthy/full_range_nm.hdr"
    meta, issues = bd.load_source(source)
    name, bands = bd.load_sensor("sentinel2a")
    masked = replace(meta, bad_bands=bd.parse_band_spec(spec, size=len(meta.wavelength)))
    expected = compare(
        bd.audit(meta, name, bands, parse_issues=issues), bd.audit(masked, name, bands, parse_issues=issues)
    )
    actual = _run_node(
        """
        const bd = require('./space/engine.js'), data = require('./space/data.js');
        const {text, spec} = JSON.parse(require('fs').readFileSync(0, 'utf8'));
        const [meta, issues] = bd.loadSourceText(text, '.hdr', 'test');
        const [sensor, bands] = bd.loadSensorFromLibrary(data.sensors, 'sentinel2a');
        const audit = () => bd.audit(meta, sensor, bands, null, issues);
        const original = audit();
        meta.bad_bands = bd.parseBandSpec(spec, meta.wavelength.length);
        console.log(JSON.stringify(bd.maskImpact(original, audit())));
        """,
        {"text": source.read_text(encoding="utf-8"), "spec": spec},
    )
    assert actual == expected

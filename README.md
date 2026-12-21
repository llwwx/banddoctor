# banddoctor

**Catch spectral coverage failures before resampling hyperspectral data.**

[![CI](https://github.com/llwwx/banddoctor/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/llwwx/banddoctor/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-238636)](LICENSE)
[![Runtime](https://img.shields.io/badge/Runtime-stdlib-only-0A7E8C)](pyproject.toml)

**English** · [简体中文](README.zh-CN.md)

[Experiment report](docs/experiment_report.md) · [Browser demo](space/index.html)

Wrong wavelength units, deleted absorption windows and truncated spectral edges can silently corrupt interpolation. Audit ENVI/CSV/JSON metadata and target spectral response functions (SRFs) before resampling. Generate deterministic text, JSON and standalone SVG without altering source data.

## Install and verify

~~~bash
git clone https://github.com/llwwx/banddoctor.git
cd banddoctor
python -m pip install .
~~~
~~~bash
banddoctor audit examples/healthy/full_range_nm.hdr --sensor sentinel2a
banddoctor audit examples/broken/water_gap_edge_truncation.hdr --sensor sentinel2a
~~~

~~~text
summary: 13 PASS, 0 WARN, 0 FAIL -> PASS
summary: 10 PASS, 1 WARN, 2 FAIL -> FAIL
~~~

Actual summary lines above. The second command intentionally returns exit code 1, identifying under-covered B1 and B10.

![SRF coverage diagnostic](assets/figures/fig1_diagnostic_mechanism.png)

## CLI and Python API

Audit an ENVI header, CSV, or JSON metadata file against a built-in target sensor (`sentinel2a`, `sentinel2b`, `landsat8`, `landsat9`, `enmap`):

```bash
banddoctor audit examples/broken/water_gap_edge_truncation.hdr --sensor sentinel2a
```

```text
banddoctor  examples\broken\water_gap_edge_truncation.hdr  ->  Sentinel-2A MSI
source: 181 bands (149 valid), units nm, support from fwhm, 3 interval(s)
support: 445.0-1335.0, 1465.0-1785.0, 1975.0-2255.0 nm
band  center_nm  width_nm  coverage  shift_nm  gaps_nm (lost)    verdict
----  ---------  --------  --------  --------  ----------------  -------
B1        442.7      20.7     38.9%     +6.59  427-445 (61%)     FAIL
B2        492.4      65.1    100.0%     +0.00  443-445 (<1%)     PASS
B3        559.8      35.5    100.0%     +0.00  -                 PASS
B4        664.6      30.6    100.0%     +0.00  -                 PASS
B5        704.1      14.8    100.0%     +0.00  -                 PASS
B6        740.5      14.8    100.0%     +0.00  -                 PASS
B7        782.8      19.7    100.0%     +0.00  -                 PASS
B8        832.8     104.5    100.0%     +0.00  -                 PASS
B8A       864.7      20.7    100.0%     +0.00  -                 PASS
B9        945.1      19.7    100.0%     +0.00  -                 PASS
B10      1373.5      30.6      0.0%         -  1350-1397 (100%)  FAIL
B11      1613.7      89.7    100.0%     +0.00  -                 PASS
B12      2202.4     172.6     80.3%    -17.96  2255-2331 (20%)   WARN
summary: 10 PASS, 1 WARN, 2 FAIL -> FAIL
```

### Common CLI Workflows

```bash
# Machine-readable JSON report and single-file SVG overlay diagnostic
banddoctor audit cube.hdr --sensor sentinel2a --json --svg diagnostic.svg

# Audit inline wavelength grid with extra bad bands (1-based ranges)
banddoctor audit --wavelengths 0.4:2.5:0.01 --units um --bad-bands 95-108,140-158 --sensor landsat8

# Load official tabulated SRFs from CSV (wavelength_nm, B1, B2, ...) or JSON
banddoctor audit cube.hdr --srf official_s2a_srf.csv

# List built-in target sensors
banddoctor sensors
```

Exit codes are CI-ready: `0` = no `FAIL`, `1` = `FAIL` found, `2` = usage or parse error.

### Python API

```python
from banddoctor import audit, load_sensor, load_source

meta, parse_issues = load_source("examples/broken/water_gap_edge_truncation.hdr")
sensor_name, bands = load_sensor("sentinel2a")
report = audit(meta, sensor_name, bands, parse_issues=parse_issues)

print(report.verdict, report.mode)
for b in report.bands:
    if b.verdict != "PASS":
        print(b.name, b.coverage, b.shift, b.verdict)
```

## Architecture: Three Orthogonal Mechanisms

1. **M1 — Strict Header & Unit Constraints (`check_header`):** refuses to guess missing or unknown units (`UNITS_MISSING`, `UNITS_UNKNOWN`), detects nm/µm scale mismatches (`UNITS_MAGNITUDE`), catches `bands` vs array length desync (`LEN_*`), non-finite values (`NONFINITE`), non-positive FWHM (`FWHM_NONPOSITIVE`), invalid BBL flags (`BBL_VALUE`), duplicate wavelengths (`DUPLICATE_WAVELENGTH`), and detector-junction ordering inversions (`ORDER_INVERSION`). Blocking defects halt resampling before numeric integration.
2. **M2 — Pairwise Gap-Aware Valid Support (`build_support`):** builds valid support from valid band half-maximum intervals (FWHM when declared, robust local median sampling step otherwise) and bridges a gap between two valid bands $A < C$ iff $C_{\text{lo}} - A_{\text{hi}} \le \text{tol} \cdot \min(w_A, w_C)$ (`tol = 0.5`). Bridges tight Gaussian tails without bridging deleted windows, and preserves subset monotonicity.
3. **M3 — Exact SRF Overlay & Graded Decision (`measure`, `decide`):** evaluates covered response fraction and equivalent center shift in closed form from cached relative prefix moments. Coverage gates `PASS` ($\ge 98\%$); below that, coverage ($< 60\%$) or large relative center shift ($|\text{shift}| / \text{width} > 20\%$) escalates `WARN` to `FAIL`.

## Empirical Proof

![Full factorial and replacement ablation](assets/figures/fig2_ablation_factorial.png)

| Configuration | Band recall % | Band FAR % | Held-out FAIL prec. % | Held-out FAIL F1 % | Header detect % | Root cause % | Silent distorted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 33.2 ± 2.5 | 0.4 ± 0.0 | 89.9 ± 2.4 | 46.2 ± 3.7 | 44.7 ± 5.5 | 0.0 ± 0.0 | 460.4 |
| +M1 | 33.2 ± 2.5 | 0.4 ± 0.0 | 89.9 ± 2.4 | 46.2 ± 3.7 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 |
| +M2 | 100.0 ± 0.0 | 1.4 ± 0.2 | 94.2 ± 1.0 | 94.6 ± 0.6 | 47.7 ± 5.2 | 0.0 ± 0.0 | 452.6 |
| **Full (M1+M2+M3)** | **100.0 ± 0.0** | **1.4 ± 0.2** | **93.7 ± 1.0** | **95.1 ± 0.7** | **100.0 ± 0.0** | **100.0 ± 0.0** | **0.0** |
| M2 → bridge gaps | 33.2 ± 2.5 | 0.4 ± 0.0 | 89.5 ± 2.4 | 46.1 ± 3.7 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 |
| M2 → no gap tol. | 100.0 ± 0.0 | 19.5 ± 0.2 | 93.6 ± 1.1 | 95.1 ± 0.7 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 |
| M3 → v1 OR rule | 100.0 ± 0.0 | 1.5 ± 0.2 | 88.7 ± 0.8 | 93.8 ± 0.6 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 |

![Refactor speed, accuracy, footprint, and monotonicity proof](assets/figures/fig4_refactor_proof.png)

Full tables, slice-wise heatmaps, and the formal monotonicity proof are in [docs/experiment_report.md](docs/experiment_report.md).

## Static Browser Demo (`space/`)

`space/` is a self-contained static web app (no build step, no server upload):

```bash
python -m http.server 8000 -d space
```

Or open `space/index.html` directly in a browser to inspect built-in examples, drop local `.hdr` / `.csv` / `.json` headers, upload custom SRFs, edit headers live, and export SVG or JSON reports.

## Reproducing Benchmarks, Figures, and Tests

```bash
pytest                                   # unit, CLI, Hypothesis property, ref-vs-new, Python-vs-JS, repo checks
ruff check .                             # lint
python benchmarks/run_ablation.py        # 5-seed factorial + replacement ablation (88,440 band rows)
python benchmarks/run_perf.py            # speed, memory, and exact-Q accuracy vs frozen reference
python scripts/sync_space.py             # sync sensors.json + examples into space/data.js
python scripts/make_figures.py           # export 800 dpi PNG + vector EPS to assets/figures/
```


## Scope & troubleshooting

Metadata-supported SRF coverage is not ground-truth reflectance or sensor calibration. The synthetic evidence below applies to the perturbations and seeds in the experiment report. Explicitly declare confirmed units; thresholds must satisfy 0 ≤ fail ≤ pass ≤ 1. SVG write errors return 2.

## Contributing

Include a minimal header or custom SRF when reporting a surprising decision. Install `python -m pip install ".[dev]"` before running the tests above; preserve Python/JS parity for core changes.

[Report an issue](https://github.com/llwwx/banddoctor/issues) · [MIT License](LICENSE)

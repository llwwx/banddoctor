# banddoctor Experiment & Verification Report

This report documents the empirical ablation benchmark, mechanism upgrade, extreme refactor verification, formal monotonicity invariant proof, and cross-runtime equivalence checks for `banddoctor`.

## 1. Benchmark Setup & Ground-Truth Distortion Labeling

The evaluation harness ([benchmarks/harness.py](../benchmarks/harness.py), [benchmarks/spectra.py](../benchmarks/spectra.py)) measures real radiometric distortion produced by a naive resampling pipeline (`np.interp` with flat edge extrapolation and linear bridging across deleted/flagged bands, followed by SRF-weighted integration) against true target-band reflectance:

- **Spectral library:** 9 parametric surface classes (`vegetation`, `dry_vegetation`, `soil`, `water`, `snow`, `asphalt`, `concrete`, `kaolinite`, `calcite`), 6 jittered realizations per class (54 spectra per seed) on a 1 nm grid spanning 350–2600 nm.
- **Target sensors (5):** Sentinel-2A MSI (13 bands), Sentinel-2B MSI (13), Landsat 8 OLI (9), Landsat 9 OLI-2 (9), and EnMAP HSI (224) — 268 target bands per source instance.
- **Fault slices (11):**
  - *Coverage slices (6, band-level evaluation):* `healthy`, `narrow_fwhm` (FWHM 0.75–0.95× sampling step), `water_gap` (BBL-flagged 1340–1460 / 1790–1960 nm windows), `deleted_gap` (deleted water-vapour rows, 50% without FWHM), `edge_truncation` (start 430–520 nm, end 2100–2400 nm), and `random_dropout` (1–4 random bad-band blocks of 2–8 bands).
  - *Header-defect slices (5, file-level + silent-band evaluation):* `unit_mismatch` (nm/µm swapped), `missing_units`, `length_desync` (`bands` updated after deletion while arrays remain un-trimmed), `order_inversion` (unsorted VNIR/SWIR detector concatenation with 4–10% detector-edge gain error), and `duplicate_wavelength`.
- **Scale & split:** 5 seeds (0–4) × 11 faults × 6 instances = **330 source cases** and **88,440 target-band rows**. A resolvable target band is labeled *distorted* iff its 95th-percentile absolute reflectance error exceeds $\tau = 0.005$. Seeds `0–2` calibrate M3 decision thresholds; seeds `3–4` are strictly held out for validation.

## 2. Full Factorial & Replacement Ablation

Reproduced by `python benchmarks/run_ablation.py` on the shipped refactored engine ([benchmarks/results/ablation.json](../benchmarks/results/ablation.json), [benchmarks/results/ablation.md](../benchmarks/results/ablation.md)).

### 2.1 All Seeds (0–4, 88,440 band rows)

| Config | Band recall % | Band FAR % | FAIL prec. % | FAIL F1 % | Missed distorted | Header detect % | Root cause % | Silent distorted | Clean-file FAIL % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 33.2 ± 2.5 | 0.4 ± 0.0 | 92.7 ± 3.1 | 48.4 ± 3.1 | 417.8 | 44.7 ± 5.5 | 0.0 ± 0.0 | 460.4 | 0.0 ± 0.0 |
| +M1 | 33.2 ± 2.5 | 0.4 ± 0.0 | 92.7 ± 3.1 | 48.4 ± 3.1 | 417.8 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 | 0.0 ± 0.0 |
| +M2 | 100.0 ± 0.0 | 1.4 ± 0.2 | 94.1 ± 1.7 | 94.8 ± 1.2 | 0.0 | 47.7 ± 5.2 | 0.0 ± 0.0 | 452.6 | 0.0 ± 0.0 |
| +M3 | 33.2 ± 2.5 | 0.4 ± 0.0 | 92.2 ± 3.1 | 48.4 ± 3.0 | 417.8 | 45.1 ± 6.0 | 0.0 ± 0.0 | 460.4 | 0.0 ± 0.0 |
| +M1+M2 | 100.0 ± 0.0 | 1.4 ± 0.2 | 94.1 ± 1.7 | 94.8 ± 1.2 | 0.0 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 | 0.0 ± 0.0 |
| +M1+M3 | 33.2 ± 2.5 | 0.4 ± 0.0 | 92.2 ± 3.1 | 48.4 ± 3.0 | 417.8 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 | 0.0 ± 0.0 |
| +M2+M3 | 100.0 ± 0.0 | 1.4 ± 0.2 | 93.6 ± 1.7 | 95.1 ± 1.1 | 0.0 | 48.3 ± 5.8 | 0.0 ± 0.0 | 452.6 | 0.0 ± 0.0 |
| **Full (M1+M2+M3)** | **100.0 ± 0.0** | **1.4 ± 0.2** | **93.6 ± 1.7** | **95.1 ± 1.1** | **0.0** | **100.0 ± 0.0** | **100.0 ± 0.0** | **0.0** | **0.0 ± 0.0** |
| M2 → bridge gaps | 33.2 ± 2.5 | 0.4 ± 0.0 | 92.2 ± 3.1 | 48.4 ± 3.0 | 417.8 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 | 0.0 ± 0.0 |
| M2 → no gap tol. | 100.0 ± 0.0 | 19.5 ± 0.2 | 93.6 ± 1.7 | 95.1 ± 1.1 | 0.0 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 | 0.3 ± 0.7 |
| M2 → step only | 100.0 ± 0.0 | 1.4 ± 0.2 | 93.0 ± 1.8 | 95.1 ± 1.2 | 0.0 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 | 0.0 ± 0.0 |
| M3 → v1 OR rule | 100.0 ± 0.0 | 1.5 ± 0.2 | 88.4 ± 1.8 | 93.6 ± 1.1 | 0.0 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 | 0.0 ± 0.0 |
| M3 → shift only | 99.8 ± 0.2 | 1.3 ± 0.2 | 90.1 ± 1.8 | 94.1 ± 1.1 | 1.0 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 | 0.0 ± 0.0 |

### 2.2 Held-Out Validation (Seeds 3–4)

| Config | Band recall % | Band FAR % | FAIL prec. % | FAIL F1 % | Header detect % | Root cause % | Clean-file FAIL % |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 31.5 ± 3.0 | 0.4 ± 0.0 | 89.9 ± 2.4 | 46.2 ± 3.7 | 39.7 ± 4.3 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| +M1+M2 | 100.0 ± 0.0 | 1.3 ± 0.2 | 94.2 ± 1.0 | 94.6 ± 0.6 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 ± 0.0 |
| **Full (M1+M2+M3)** | **100.0 ± 0.0** | **1.3 ± 0.2** | **93.7 ± 1.0** | **95.1 ± 0.7** | **100.0 ± 0.0** | **100.0 ± 0.0** | **0.0 ± 0.0** |
| M2 → no gap tol. | 100.0 ± 0.0 | 19.6 ± 0.1 | 93.6 ± 1.1 | 95.1 ± 0.7 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.8 ± 0.8 |
| M3 → v1 OR rule | 100.0 ± 0.0 | 1.4 ± 0.3 | 88.7 ± 0.8 | 93.8 ± 0.6 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 ± 0.0 |
| M3 → shift only | 99.7 ± 0.3 | 1.3 ± 0.2 | 89.8 ± 0.6 | 94.0 ± 0.5 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 ± 0.0 |

![Per-fault slice recall, false-alarm, and header detection heatmaps](../assets/figures/fig3_slice_heatmap.png)

### 2.3 Key Findings & Mechanism Upgrade

1. **M2 carries all internal-gap detection, and gap tolerance is load-bearing:** replacing the naive `[min, max]` envelope with gap-aware support raises coverage-fault recall from **33.2% to 100.0%** (0 missed distorted bands across all 5 seeds). Removing the `0.5 × min(width)` gap tolerance explodes false alarms on clean narrow-FWHM spectra (`narrow_fwhm` slice FAR jumps from **0.0% to 99.9%**, overall band FAR from **1.4% to 19.5%**).
2. **M1 carries all metadata-fault detection and root-cause isolation:** without M1, `order_inversion` and `duplicate_wavelength` go undetected (**0%** baseline detection), half of `missing_units` pass silently, and **460.4** bands per seed suffer silent distortion. M1 brings faulty-file detection and root-cause accuracy to **100.0%** with **0** silently distorted bands.
3. **Ablation-driven M3 upgrade:** the v1 joint rule (`max(coverage_grade, shift_grade)`) proved redundant with coverage-only grading on `PASS` while over-escalating clean partial bands to `FAIL` (`88.7%` held-out FAIL precision). Restructuring M3 so coverage gates `PASS` ($\ge 98\%$) while relative center shift grades `WARN` vs `FAIL` ($|\text{shift}| / \text{width} > 20\%$ within $60\% \le \text{coverage} < 98\%$) lifted held-out FAIL precision from **88.7% to 93.7%** (+5.0 pp) and held-out FAIL F1 from **93.8% to 95.1%** (+1.3 pp) with **100.0%** recall preserved (visualized in [Fig. 1b](../assets/figures/fig1_diagnostic_mechanism.png)).

## 3. Extreme Refactor Verification (Refactored vs. Frozen Reference)

The post-ablation engine was frozen intact at `benchmarks/reference/banddoctor_ref/` (12 modules, 974 lines, 770 logical SLOC, 0.05 nm midpoint quadrature). The refactored engine (`src/banddoctor/`) replaces numerical quadrature with cached relative-origin piecewise-linear prefix moments, replaces adjacent-only interval merging with a monotone pairwise gap-fill algorithm with an $O(n)$ ascending fast path, and uses C-level Python standard-library scans in header validation.

Measured by `python benchmarks/run_perf.py` over seed-0 cases (66 cases × 5 sensors = 330 audits, 12,864 non-blocked target bands) against exact rational integration ([benchmarks/exact.py](../benchmarks/exact.py), `fractions.Fraction`):

| Metric | Frozen reference | Refactored (`src/banddoctor`) | Improvement |
|---|---:|---:|---:|
| Audit latency (ms / audit) | 9.373 | **0.0659** | **142.3× faster** |
| End-to-end latency incl. SRF load (ms / audit) | 10.017 | **0.0678** | **147.8× faster** |
| Peak traced memory per audit (bytes) | 111,218 | **62,072** | **1.79× smaller (-44.2%)** |
| Max coverage abs. error vs exact $\mathbb{Q}$ | $3.14 \times 10^{-3}$ | **$1.11 \times 10^{-15}$** | **$2.83 \times 10^{12}$-fold** |
| Mean coverage abs. error vs exact $\mathbb{Q}$ | $1.39 \times 10^{-5}$ | **$2.80 \times 10^{-18}$** | **$4.97 \times 10^{12}$-fold** |
| Max center-shift abs. error vs exact $\mathbb{Q}$ (nm) | $1.16 \times 10^{-1}$ | **$2.25 \times 10^{-10}$** | **$5.14 \times 10^{8}$-fold** |
| Package modules | 12 | **6** | **-50.0%** |
| Physical lines / Logical SLOC | 974 / 770 | **835 / 677** | **-14.3% / -12.1%** |

## 4. Formal Invariant Audit & Minimal Counterexample

### Subset Monotonicity of Valid Support

**Invariant:** For fixed source centers $C$ and widths $W$, if valid mask $V' \subseteq V$ (some valid bands are marked bad), then $\text{support}(C, W, V') \subseteq \text{support}(C, W, V)$, and therefore $\text{coverage}(B, V') \le \text{coverage}(B, V)$ for every nonnegative target SRF $B$.

**Reference failure (minimal 3-band counterexample):** Let $A = (100\text{ nm}, \text{FWHM}=10)$, $B = (107\text{ nm}, \text{FWHM}=1)$, $C = (114\text{ nm}, \text{FWHM}=10)$, $\text{tol} = 0.5$, and triangular target SRF $M$ on $[95, 119]\text{ nm}$ peaking at $107\text{ nm}$:

- Band intervals: $I_A = [95, 105]$, $I_B = [106.5, 107.5]$, $I_C = [109, 119]$.
- With all three bands valid (`[1, 1, 1]`): the frozen reference sweeps adjacent pairs only. Gap $(I_A, I_B) = 1.5 > 0.5 \cdot \min(10, 1) = 0.5$ and gap $(I_B, I_C) = 1.5 > 0.5$, leaving two gaps $[105, 106.5]$ and $[107.5, 109]$. Coverage = **0.776**.
- Marking middle band $B$ bad (`[1, 0, 1]`): $A$ and $C$ become adjacent, with gap $109 - 105 = 4.0 \le 0.5 \cdot \min(10, 10) = 5.0$, so the reference merges them into $[95, 119]$. Coverage jumps to **1.000** (**+0.224 violation**).

**Pairwise gap-fill fix & proof:** Define the valid support as the union of all valid intervals $I_i$ and all bridge intervals $[I_{i,\text{hi}}, I_{j,\text{lo}}]$ for every unordered pair of valid bands $i, j$ satisfying $I_{i,\text{hi}} < I_{j,\text{lo}}$ and $I_{j,\text{lo}} - I_{i,\text{hi}} \le \text{tol} \cdot \min(w_i, w_j)$. Because every valid interval and every qualifying pair present under $V'$ is also present under $V \supseteq V'$, the union under $V'$ is strictly a subset of the union under $V$. Since every SRF satisfies $r(\lambda) \ge 0$, integration over a subset cannot exceed integration over a superset.

The fast two-pass algorithm in `build_support` is verified against the $O(n^2)$ brute-force definition on 20,000 randomized stress inputs and continuously via Hypothesis property tests ([tests/test_properties.py](../tests/test_properties.py)), alongside gap-loss conservation ($\text{coverage} + \sum_g g_{\text{lost}} = 1$), permutation invariance, translation equivariance, and nm/µm scaling invariance.

## 5. Cross-Runtime Equivalence (Python vs. JavaScript)

`tests/test_js_equivalence.py` executes `space/engine.js` under Node.js and compares every field against Python `banddoctor` across:

- All 11 built-in examples × all 5 built-in sensors (55 full audits)
- All 11 benchmark fault types × 2 instances × 3 sensors (66 full audits)
- The 3-band monotonicity counterexample + 100 randomized `build_support` / `measure` cases
- SVG diagnostic output structure

All comparisons pass with zero verdict or issue-code discrepancies, support parity within $10^{-12}\text{ nm}$, coverage parity within $10^{-14}$, and shift parity within $10^{-11}\text{ nm}$.

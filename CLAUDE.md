# banddoctor Agent Guidelines

Mechanical rules (zero runtime dependencies, shared palette, `space/data.js` sync, 800 dpi PNG+EPS pairs, example coverage, disclosure isolation, frozen reference integrity, Python-vs-JS parity, and Hypothesis invariants) are enforced by `pytest` (`tests/test_repo_rules.py`, `tests/test_properties.py`, `tests/test_equivalence.py`, `tests/test_js_equivalence.py`) and `ruff check .`. Only judgment-level design tradeoffs live here.

## Domain & Architecture Tradeoffs

1. **Transcribe, never guess or silently repair:** `readers.py` records exactly what a file declares. Missing or conflicting wavelength units (`UNITS_MISSING`, `UNITS_MAGNITUDE`), length desynchronisation (`LEN_*`), and non-finite entries must block numeric integration in `check_header`. Never add heuristic unit guessing or auto-sorting of inverted VNIR/SWIR tables.
2. **Subset-monotone valid support (`build_support`):** Marking any source band bad must never expand valid support or raise target coverage. Keep the pairwise gap-fill rule ($C_{\text{lo}} - A_{\text{hi}} \le \text{tol} \cdot \min(w_A, w_C)$); do not revert to adjacent-only interval merging.
3. **Closed-form exact SRF integration (`TargetBand`, `measure`):** Target SRFs are piecewise linear; evaluate moments analytically via cached prefix sums shifted to `wavelength[0]` to avoid cancellation at SWIR wavelengths. Do not reintroduce fixed-step quadrature.
4. **M3 decision hierarchy:** Coverage alone gates `PASS` ($\ge 0.98$); relative center shift only escalates `WARN` to `FAIL` ($|\text{shift}| / \text{width} > 0.20$). Keep degraded ablation switches in `benchmarks/variants.py`, never in `src/banddoctor/`.
5. **Cross-runtime parity (`space/`):** Any change to `core.py`, `readers.py`, or `render.py` must be mirrored with matching arithmetic order in `space/engine.js`. After changing `src/banddoctor/data/sensors.json` or `examples/`, run `python scripts/sync_space.py`.
6. **Frozen oracle:** Never modify `benchmarks/reference/banddoctor_ref/`; it is the frozen post-ablation baseline for `benchmarks/run_perf.py` and `tests/test_equivalence.py`.

## Verification

```bash
pytest && ruff check .
```

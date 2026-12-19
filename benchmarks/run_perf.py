"""Speed, memory and integration accuracy: refactored engine vs the frozen reference.

    python benchmarks/run_perf.py

Workload: every benchmark fault case of seed 0 (11 slices x 6 instances) against all five
built-in sensors. Accuracy is measured against the exact rational integral
(benchmarks/exact.py) on each engine's own support.
"""

from __future__ import annotations

import json
import sys
import time
import tracemalloc
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "reference")]

import banddoctor_ref as ref  # noqa: E402
from exact import exact_coverage  # noqa: E402
from harness import FAULTS, make_case  # noqa: E402

import banddoctor as new  # noqa: E402

SENSORS = new.sensor_ids()


def workload(seed: int = 0, instances: int = 6):
    return [make_case(f, np.random.default_rng([seed, FAULTS.index(f), i])).meta
            for f in FAULTS for i in range(instances)]


def timed(engine, metas, bands_by_sensor, reps: int) -> float:
    t0 = time.perf_counter()
    for _ in range(reps):
        for m in metas:
            for name, bands in bands_by_sensor:
                engine.audit(m, name, bands)
    return (time.perf_counter() - t0) / reps / (len(metas) * len(bands_by_sensor))


def end_to_end(engine, metas, reps: int) -> float:
    t0 = time.perf_counter()
    for _ in range(reps):
        for m in metas:
            for s in SENSORS:
                engine.audit(m, *engine.load_sensor(s))
    return (time.perf_counter() - t0) / reps / (len(metas) * len(SENSORS))


def peak_memory(engine, metas, bands_by_sensor) -> int:
    peak = 0
    for m in metas:
        for name, bands in bands_by_sensor:
            tracemalloc.start()
            engine.audit(m, name, bands)
            peak = max(peak, tracemalloc.get_traced_memory()[1])
            tracemalloc.stop()
    return peak


def accuracy(engine, metas, bands_by_sensor) -> dict:
    cov_err, shift_err, n = [], [], 0
    for m in metas:
        for name, bands in bands_by_sensor:
            rep = engine.audit(m, name, bands)
            if rep.mode == "blocked":
                continue
            for b, r in zip(bands, rep.bands):
                cov, shift = exact_coverage(b.wavelength, b.response, rep.support)
                cov_err.append(abs(r.coverage - cov))
                if shift is not None and r.shift is not None:
                    shift_err.append(abs(r.shift - shift))
                n += 1
    return {"bands": n, "coverage_max_abs_err": max(cov_err), "coverage_mean_abs_err": float(np.mean(cov_err)),
            "shift_max_abs_err_nm": max(shift_err), "shift_mean_abs_err_nm": float(np.mean(shift_err))}


def main() -> None:
    metas = workload()
    out = {}
    for label, eng in (("reference", ref), ("refactored", new)):
        bands = [eng.load_sensor(s) for s in SENSORS]
        timed(eng, metas[:5], bands, 1)  # warm-up
        reps = 1 if label == "reference" else 20
        out[label] = {"sec_per_audit": timed(eng, metas, bands, reps),
                      "sec_per_audit_incl_srf_load": end_to_end(eng, metas, reps),
                      "peak_bytes_per_audit": peak_memory(eng, metas, bands),
                      **accuracy(eng, metas, bands)}
        print(label, out[label], flush=True)
    r, n = out["reference"], out["refactored"]
    out["ratios"] = {
        "speedup_audit": r["sec_per_audit"] / n["sec_per_audit"],
        "speedup_incl_srf_load": r["sec_per_audit_incl_srf_load"] / n["sec_per_audit_incl_srf_load"],
        "memory_reduction": r["peak_bytes_per_audit"] / n["peak_bytes_per_audit"],
        "coverage_error_reduction_max": r["coverage_max_abs_err"] / max(n["coverage_max_abs_err"], 1e-17),
        "coverage_error_reduction_mean": r["coverage_mean_abs_err"] / max(n["coverage_mean_abs_err"], 1e-17),
        "shift_error_reduction_max": r["shift_max_abs_err_nm"] / max(n["shift_max_abs_err_nm"], 1e-17),
    }
    out["workload"] = {"cases": len(metas), "sensors": SENSORS, "audits": len(metas) * len(SENSORS)}
    print(json.dumps(out["ratios"], indent=1))
    (HERE / "results" / "perf.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

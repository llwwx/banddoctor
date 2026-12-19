"""Factorial + replacement ablation of the three banddoctor mechanisms.

    python benchmarks/run_ablation.py [--seeds 5] [--instances 6] [--workers 16] [--reuse]

M1 header & unit hard constraints, M2 gap-aware valid support, M3 coverage-gated /
shift-graded decision. Writes benchmarks/results/ablation.{json,md}; per-band rows are
cached in benchmarks/results/cache/ (git-ignored). Thresholds were calibrated on seeds
0-2; the held-out table uses seeds 3-4 only.
"""

from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from harness import COVERAGE_FAULTS, FAULTS, HEADER_FAULTS, ROOT_CAUSE, label_case, make_case, srf_matrix, targets  # noqa: E402
from spectra import library  # noqa: E402
from variants import SUPPORTS, prepare, support_for, verdict  # noqa: E402

from banddoctor.core import FAIL, PASS, measure  # noqa: E402

RESULTS = HERE / "results"


@lru_cache(maxsize=8)
def _lib(seed: int) -> np.ndarray:
    return library(seed)[0]


@lru_cache(maxsize=1)
def _targets():
    return {k: (name, bands, srf_matrix(bands)) for k, (name, bands) in targets().items()}


def run_task(task: tuple[int, str, int]) -> list[dict]:
    seed, fault, inst = task
    case = make_case(fault, np.random.default_rng([seed, FAULTS.index(fault), inst]))
    lib = _lib(seed)
    rows = []
    for tk, (_, bands, srf_m) in _targets().items():
        lab = label_case(case, lib, srf_m, lib @ srf_m.T)
        meas = {}
        for m1 in (True, False):
            blocked, hdr_fail, codes, centers, fwhm, valid = prepare(case.meta, m1)
            for kind in SUPPORTS:
                sup = [] if blocked else support_for(kind, centers, fwhm, valid)
                vals = [measure(b, sup) for b in bands]
                meas[f"{int(m1)}|{kind}"] = (vals, blocked, hdr_fail, codes)
        for j, b in enumerate(bands):
            row = dict(seed=seed, fault=fault, inst=inst, target=tk, band=b.name, err=float(lab.err_p95[j]),
                       distorted=bool(lab.distorted[j]), resolvable=bool(lab.resolvable[j]))
            for key, (vals, blocked, hdr_fail, codes) in meas.items():
                _, width, cov, shift, _ = vals[j]
                row[key] = (None if blocked else cov, shift, width, blocked, hdr_fail, codes if j == 0 else None)
            rows.append(row)
    return rows


def band_verdict(cell: tuple, rule: str) -> str:
    cov, shift, width, blocked, hdr_fail = cell[:5]
    if blocked or hdr_fail:
        return FAIL
    return verdict(rule, cov, shift, width)


def metrics(rows: list[dict], key: str, rule: str) -> dict:
    """Band-level metrics on coverage-fault slices; file-level metrics on header-fault slices."""
    c = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "ftp": 0, "ffp": 0, "ffn": 0}
    missed_err: list[float] = []
    per_fault = {f: [0, 0, 0, 0] for f in COVERAGE_FAULTS}
    files: dict[tuple, dict] = {}
    for r in rows:
        v = band_verdict(r[key], rule)
        fk = (r["fault"], r["inst"], r["target"])
        f = files.setdefault(fk, {"fail": False, "codes": frozenset(), "silent": 0})
        f["fail"] |= v == FAIL
        if r[key][5] is not None:
            f["codes"] = r[key][5]
        if not r["resolvable"]:
            continue
        d, flagged = r["distorted"], v != PASS
        if r["fault"] in HEADER_FAULTS:
            f["silent"] += d and not flagged
            continue
        k = 0 if d and flagged else 2 if d else 1 if flagged else 3
        per_fault[r["fault"]][k] += 1
        c[("tp", "fp", "fn", "tn")[k]] += 1
        if k == 2:
            missed_err.append(r["err"])
        if v == FAIL:
            c["ftp" if d else "ffp"] += 1
        elif d:
            c["ffn"] += 1
    hdr = [(fk, f) for fk, f in files.items() if fk[0] in HEADER_FAULTS]
    clean = [f for fk, f in files.items() if fk[0] in ("healthy", "narrow_fwhm")]
    rec = c["tp"] / max(c["tp"] + c["fn"], 1)
    prec = c["tp"] / max(c["tp"] + c["fp"], 1)
    fprec = c["ftp"] / max(c["ftp"] + c["ffp"], 1)
    frec = c["ftp"] / max(c["ftp"] + c["ffn"], 1)
    return {
        "recall": rec, "far": c["fp"] / max(c["fp"] + c["tn"], 1), "f1": 2 * prec * rec / max(prec + rec, 1e-12),
        "fail_precision": fprec, "fail_recall": frec, "fail_f1": 2 * fprec * frec / max(fprec + frec, 1e-12),
        "missed_err_max": max(missed_err, default=0.0), "missed": c["fn"],
        "file_detect": sum(f["fail"] for _, f in hdr) / max(len(hdr), 1),
        "root_cause": sum(bool(f["codes"] & ROOT_CAUSE[fk[0]]) for fk, f in hdr) / max(len(hdr), 1),
        "silent_hdr_bands": sum(f["silent"] for _, f in hdr),
        "clean_file_far": sum(f["fail"] for f in clean) / max(len(clean), 1),
        "per_fault_recall": {f: v[0] / max(v[0] + v[2], 1) for f, v in per_fault.items()},
        "per_fault_far": {f: v[1] / max(v[1] + v[3], 1) for f, v in per_fault.items()},
        "per_header_detect": {h: float(np.mean([f["fail"] for fk, f in hdr if fk[0] == h] or [0]))
                              for h in sorted(HEADER_FAULTS)},
    }


CONFIGS = {
    # full factorial over M1 x M2 x M3
    "Baseline": ("0|envelope", "coverage"),
    "+M1": ("1|envelope", "coverage"),
    "+M2": ("0|gap_aware", "coverage"),
    "+M3": ("0|envelope", "graded"),
    "+M1+M2": ("1|gap_aware", "coverage"),
    "+M1+M3": ("1|envelope", "graded"),
    "+M2+M3": ("0|gap_aware", "graded"),
    "Full (M1+M2+M3)": ("1|gap_aware", "graded"),
    # replacement ablations of the full model
    "M2 -> bridge across gaps": ("1|bridge", "graded"),
    "M2 -> no gap tolerance": ("1|no_tol", "graded"),
    "M2 -> sampling step only": ("1|step_only", "graded"),
    "M3 -> v1 OR rule (pre-upgrade)": ("1|gap_aware", "or_v1"),
    "M3 -> center shift only": ("1|gap_aware", "shift"),
}
SCALARS = ("recall", "far", "f1", "fail_precision", "fail_recall", "fail_f1", "file_detect", "root_cause",
           "silent_hdr_bands", "clean_file_far", "missed_err_max", "missed")


def aggregate(rows: list[dict], seeds: list[int]) -> dict:
    out = {}
    for name, (key, rule) in CONFIGS.items():
        per = [metrics([r for r in rows if r["seed"] == s], key, rule) for s in seeds]
        agg = {m: [float(np.mean([p[m] for p in per])), float(np.std([p[m] for p in per]))] for m in SCALARS}
        for m in ("per_fault_recall", "per_fault_far", "per_header_detect"):
            agg[m] = {f: float(np.mean([p[m][f] for p in per])) for f in per[0][m]}
        out[name] = agg
    sel = [r for r in rows if r["seed"] in seeds]
    out["_meta"] = {"seeds": seeds, "band_rows": len(sel), "resolvable": sum(r["resolvable"] for r in sel),
                    "distorted": sum(r["distorted"] and r["resolvable"] for r in sel)}
    return out


def to_markdown(agg: dict, title: str) -> str:
    pm = lambda v: f"{v[0] * 100:.1f} ± {v[1] * 100:.1f}"  # noqa: E731
    names = [n for n in agg if not n.startswith("_")]
    lines = [f"### {title}", "",
             "| Config | Band recall % | Band false-alarm % | FAIL precision % | FAIL F1 % | Missed distorted bands "
             "| Header-defect file detection % | Root-cause diagnosis % | Silent distorted bands | Clean-file FAIL % |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for n in names:
        a = agg[n]
        lines.append(f"| {n} | {pm(a['recall'])} | {pm(a['far'])} | {pm(a['fail_precision'])} | {pm(a['fail_f1'])} | "
                     f"{a['missed'][0]:.1f} | {pm(a['file_detect'])} | {pm(a['root_cause'])} | "
                     f"{a['silent_hdr_bands'][0]:.1f} | {pm(a['clean_file_far'])} |")
    for sub, key in (("band recall %", "per_fault_recall"), ("band false-alarm %", "per_fault_far"),
                     ("header-defect file detection %", "per_header_detect")):
        cols = list(agg[names[0]][key])
        lines += ["", f"Per-slice {sub}:", "", "| Config | " + " | ".join(cols) + " |", "|---|" + "---:|" * len(cols)]
        lines += [f"| {n} | " + " | ".join(f"{agg[n][key][c] * 100:.1f}" for c in cols) + " |" for n in names]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--instances", type=int, default=6)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--reuse", action="store_true", help="aggregate cached rows only")
    ns = ap.parse_args()
    cache = RESULTS / "cache" / "rows.pkl"
    cache.parent.mkdir(parents=True, exist_ok=True)
    if ns.reuse and cache.exists():
        rows = pickle.loads(cache.read_bytes())
    else:
        tasks = [(s, f, i) for s in range(ns.seeds) for f in FAULTS for i in range(ns.instances)]
        t0 = time.time()
        with Pool(ns.workers) as pool:
            rows = [r for chunk in pool.imap_unordered(run_task, tasks, chunksize=2) for r in chunk]
        print(f"{len(tasks)} cases, {len(rows)} band rows in {time.time() - t0:.0f}s")
        cache.write_bytes(pickle.dumps(rows))
    seeds = sorted({r["seed"] for r in rows})
    full, held = aggregate(rows, seeds), aggregate(rows, [s for s in seeds if s >= 3])
    (RESULTS / "ablation.json").write_text(json.dumps({"all_seeds": full, "held_out": held}, indent=1),
                                           encoding="utf-8")
    md = to_markdown(full, f"All seeds {seeds}") + "\n" + to_markdown(held, "Held-out seeds (3, 4)")
    (RESULTS / "ablation.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()

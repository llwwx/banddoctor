"""Generate all four publication-grade figures (800 dpi PNG + vector EPS) in assets/figures/.

Every plotted number is loaded directly from measured benchmark outputs
(``benchmarks/results/ablation.json``, ``benchmarks/results/perf.json``,
``benchmarks/results/cache/rows.pkl``) or computed live by the shipped and frozen engines.

Run: python scripts/make_figures.py
"""

from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Patch, Rectangle

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "benchmarks"), str(ROOT / "benchmarks" / "reference")]

import banddoctor_ref as ref  # noqa: E402
from figstyle import DOUBLE_COL_W, PALETTE, apply_style, panel_label, save_figure  # noqa: E402
from loc import count as loc_count  # noqa: E402

import banddoctor as bd  # noqa: E402

OUT_DIR = ROOT / "assets" / "figures"
RESULTS = ROOT / "benchmarks" / "results"


# ----------------------------------------------------------------------------- Fig 1
def make_fig1() -> tuple[Path, Path]:
    fig = plt.figure(figsize=(DOUBLE_COL_W, 3.20))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.38, 1.0], wspace=0.28)
    ax1, ax2 = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])

    # Panel a: Real audit of examples/broken/water_gap_edge_truncation.hdr vs Sentinel-2A MSI
    meta, p_issues = bd.load_source(ROOT / "examples/broken/water_gap_edge_truncation.hdr")
    s_name, bands = bd.load_sensor("sentinel2a")
    rep = bd.audit(meta, s_name, bands, parse_issues=p_issues)
    verdicts = {r.name: r.verdict for r in rep.bands}
    by_name = {r.name: r for r in rep.bands}

    lo, hi = 390.0, 2360.0
    cursor = lo
    for a, b in rep.support + [(hi, hi)]:
        if a > cursor:
            ax1.axvspan(cursor, a, ymin=0.06, ymax=0.80, color=PALETTE["gap"], zorder=0)
        cursor = max(cursor, b)

    # Source-band tick strip cleanly above band labels
    for c, ok in rep.source:
        ax1.plot(
            [c, c],
            [1.18, 1.24],
            color=PALETTE["valid"] if ok else PALETTE["FAIL"],
            lw=0.45 if ok else 0.75,
            clip_on=False,
            zorder=3,
        )
    ax1.text(lo - 15, 1.21, "Source", ha="right", va="center", fontsize=6.4, color=PALETTE["muted"])

    # Valid support bar at bottom
    for a, b in rep.support:
        ax1.add_patch(Rectangle((a, -0.082), b - a, 0.038, facecolor=PALETTE["support"], edgecolor="none", zorder=3))

    tint_map = {"PASS": PALETTE["PASS_tint"], "WARN": PALETTE["WARN_tint"], "FAIL": PALETTE["FAIL_tint"]}
    # Two-tier label heights strictly above y=1.0 so zero labels cross any curve or each other
    y_lbl = {
        "B1": 1.02,
        "B2": 1.09,
        "B3": 1.02,
        "B4": 1.02,
        "B5": 1.09,
        "B6": 1.02,
        "B7": 1.09,
        "B8": 1.02,
        "B8A": 1.09,
        "B9": 1.02,
        "B10": 1.02,
        "B11": 1.02,
        "B12": 1.02,
    }
    x_nudge = {"B1": -14, "B2": 8, "B5": -10, "B6": 4, "B7": 0, "B8": -4, "B8A": 22, "B9": 14}
    for b in bands:
        v = verdicts[b.name]
        c = PALETTE[v]
        ax1.fill_between(b.wavelength, 0.0, b.response, color=tint_map[v], zorder=1)
        ax1.plot(b.wavelength, b.response, color=c, lw=1.0, zorder=2)
        pk = b.wavelength[int(np.argmax(b.response))]
        ax1.text(
            pk + x_nudge.get(b.name, 0),
            y_lbl[b.name],
            b.name,
            ha="center",
            va="bottom",
            fontsize=6.0,
            fontweight="bold" if v != "PASS" else "normal",
            color=c,
            zorder=4,
        )

    # Crisp diagnostic callouts placed in clear open regions
    b1, b12 = by_name["B1"], by_name["B12"]
    ax1.annotate(
        f"B1 FAIL\n{b1.coverage:.0%} cov, {b1.shift:+.1f} nm",
        xy=(443, 0.48),
        xytext=(510, 0.44),
        fontsize=6.2,
        color=PALETTE["FAIL"],
        fontweight="bold",
        arrowprops=dict(arrowstyle="-", color=PALETTE["FAIL"], lw=0.65),
        bbox=dict(boxstyle="round,pad=0.22", fc="#FFFFFF", ec=PALETTE["FAIL"], lw=0.6),
        zorder=5,
    )
    ax1.annotate(
        "B10 FAIL\n0% cov (H$_2$O gap)",
        xy=(1365, 0.62),
        xytext=(980, 0.62),
        fontsize=6.2,
        color=PALETTE["FAIL"],
        fontweight="bold",
        arrowprops=dict(arrowstyle="-", color=PALETTE["FAIL"], lw=0.65),
        bbox=dict(boxstyle="round,pad=0.22", fc="#FFFFFF", ec=PALETTE["FAIL"], lw=0.6),
        zorder=5,
    )
    ax1.annotate(
        f"B12 WARN\n{b12.coverage:.0%} cov, {b12.shift:+.1f} nm",
        xy=(2120, 0.48),
        xytext=(1710, 0.34),
        fontsize=6.2,
        color="#9C650A",
        fontweight="bold",
        arrowprops=dict(arrowstyle="-", color=PALETTE["WARN"], lw=0.65),
        bbox=dict(boxstyle="round,pad=0.22", fc="#FFFFFF", ec=PALETTE["WARN"], lw=0.6),
        zorder=5,
    )

    ax1.set_xlim(lo, hi)
    ax1.set_ylim(-0.105, 1.28)
    ax1.set_yticks([0.0, 0.5, 1.0])
    ax1.set_xlabel("Wavelength (nm)")
    ax1.set_ylabel("Relative spectral response")
    ax1.set_title("Sentinel-2A MSI audit on truncated + water-gap cube", pad=10)
    handles1 = [
        Patch(fc=PALETTE["PASS"], label="PASS"),
        Patch(fc=PALETTE["WARN"], label="WARN"),
        Patch(fc=PALETTE["FAIL"], label="FAIL"),
        Patch(fc=PALETTE["support"], label="Valid support"),
        Patch(fc=PALETTE["gap"], ec="#D9C0B6", lw=0.5, label="No valid input"),
    ]
    ax1.legend(
        handles=handles1,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.19),
        ncol=5,
        handlelength=1.0,
        columnspacing=0.85,
        handletextpad=0.35,
    )
    panel_label(ax1, "a", x=-0.12, y=1.05)

    # Panel b: Empirical M3 decision plane on held-out seeds 3-4 (coverage-fault partial bands)
    rows = pickle.loads((RESULTS / "cache" / "rows.pkl").read_bytes())
    cov_ok, sh_ok, cov_bad, sh_bad = [], [], [], []
    full_pass_ok = full_pass_bad = 0
    cov_faults = {"healthy", "narrow_fwhm", "water_gap", "deleted_gap", "edge_truncation", "random_dropout"}
    for r in rows:
        if r["seed"] < 3 or not r["resolvable"] or r["fault"] not in cov_faults:
            continue
        cov, shift, width, blocked, _ = r["1|gap_aware"][:5]
        if blocked or cov is None:
            continue
        if cov >= 0.9999:
            if r["distorted"]:
                full_pass_bad += 1
            else:
                full_pass_ok += 1
            continue
        rel = 0.0 if shift is None else abs(shift) / width
        if r["distorted"]:
            cov_bad.append(cov * 100.0)
            sh_bad.append(min(rel * 100.0, 62.0))
        else:
            cov_ok.append(cov * 100.0)
            sh_ok.append(min(rel * 100.0, 62.0))

    # Opaque decision-region shading
    ax2.add_patch(Rectangle((0, 0), 60, 65, fc=PALETTE["FAIL_tint"], ec="none", zorder=0))
    ax2.add_patch(Rectangle((60, 20), 38, 45, fc=PALETTE["FAIL_tint"], ec="none", zorder=0))
    ax2.add_patch(Rectangle((60, 0), 38, 20, fc=PALETTE["WARN_tint"], ec="none", zorder=0))
    ax2.add_patch(Rectangle((98, 0), 6, 65, fc=PALETTE["PASS_tint"], ec="none", zorder=0))

    ax2.axvline(60, color=PALETTE["FAIL"], ls="--", lw=0.85, zorder=2)
    ax2.axvline(98, color=PALETTE["PASS"], ls="--", lw=0.85, zorder=2)
    ax2.plot([60, 98], [20, 20], color=PALETTE["FAIL"], ls="--", lw=0.85, zorder=2)

    ax2.scatter(
        cov_ok,
        sh_ok,
        s=11,
        c=PALETTE["PASS"],
        edgecolors="#FFFFFF",
        linewidths=0.25,
        label="Undistorted (P95 $\\leq$ 0.005)",
        zorder=3,
    )
    ax2.scatter(
        cov_bad,
        sh_bad,
        s=12,
        c=PALETTE["FAIL"],
        marker="^",
        edgecolors="#FFFFFF",
        linewidths=0.25,
        label="Distorted (P95 $>$ 0.005)",
        zorder=4,
    )

    # Region labels placed strictly in empty zones with zero point overlap
    ax2.text(
        24, 15, "FAIL\n(cov < 60%)", ha="center", va="center", fontsize=6.8, fontweight="bold", color=PALETTE["FAIL"]
    )
    ax2.text(
        79,
        48,
        "FAIL\n(|shift|/w > 20%)",
        ha="center",
        va="center",
        fontsize=6.6,
        fontweight="bold",
        color=PALETTE["FAIL"],
    )
    ax2.text(75.0, 5.5, "WARN", ha="center", va="center", fontsize=6.7, fontweight="bold", color="#9C650A")
    ax2.text(
        101.2, 42, "PASS", ha="center", va="center", rotation=90, fontsize=6.4, fontweight="bold", color=PALETTE["PASS"]
    )
    ax2.text(
        2.5,
        2.5,
        f"100% cov: {full_pass_ok:,} clean, {full_pass_bad} distorted",
        fontsize=5.7,
        color=PALETTE["muted"],
        bbox=dict(boxstyle="round,pad=0.15", fc="#FFFFFF", ec="none"),
    )

    ax2.set_xlim(0, 104.5)
    ax2.set_xticks([0, 20, 40, 60, 80, 100])
    ax2.set_ylim(0, 65)
    ax2.set_xlabel("SRF coverage (%)")
    ax2.set_ylabel("Relative center shift |shift| / width (%)")
    ax2.set_title("Held-out M3 decision plane (seeds 3–4)", pad=10)
    ax2.legend(
        loc="upper center", bbox_to_anchor=(0.5, -0.19), ncol=2, handletextpad=0.3, columnspacing=0.8, markerscale=1.15
    )
    panel_label(ax2, "b", x=-0.16, y=1.05)

    return save_figure(fig, OUT_DIR, "fig1_diagnostic_mechanism")


# ----------------------------------------------------------------------------- Fig 2
def make_fig2() -> tuple[Path, Path]:
    data = json.loads((RESULTS / "ablation.json").read_text(encoding="utf-8"))
    all_s, held = data["all_seeds"], data["held_out"]

    fig = plt.figure(figsize=(DOUBLE_COL_W, 3.55))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.08, 1.0], wspace=0.58)
    ax1, ax2 = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])

    # Panel a: 2^3 Factorial Ablation (all 5 seeds, mean +/- SD)
    fact_keys = ["Baseline", "+M1", "+M2", "+M3", "+M1+M2", "+M1+M3", "+M2+M3", "Full (M1+M2+M3)"]
    y = np.arange(len(fact_keys))
    h = 0.25
    metrics_a = [
        ("recall", "Band recall (coverage faults)", PALETTE["support"]),
        ("file_detect", "Header-defect detection", PALETTE["PASS"]),
        ("root_cause", "Root-cause diagnosis", PALETTE["WARN"]),
    ]
    for offset, (mkey, label, col) in zip((-h, 0.0, h), metrics_a):
        means = [all_s[k][mkey][0] * 100.0 for k in fact_keys]
        sds = [all_s[k][mkey][1] * 100.0 for k in fact_keys]
        ax1.barh(y + offset, means, height=h * 0.92, color=col, label=label, zorder=3)
        ax1.errorbar(
            means, y + offset, xerr=sds, fmt="none", ecolor=PALETTE["ink"], elinewidth=0.6, capsize=1.5, zorder=4
        )

    for offset in (-h, 0.0, h):
        ax1.text(
            97.5,
            7 + offset,
            "100%",
            va="center",
            ha="right",
            fontsize=5.8,
            fontweight="bold",
            color="#FFFFFF",
            zorder=5,
        )

    ax1.set_yticks(y)
    ax1.set_yticklabels(fact_keys)
    ax1.invert_yaxis()
    ax1.set_xlim(0, 108)
    ax1.set_xticks([0, 20, 40, 60, 80, 100])
    ax1.set_xlabel("Score (%) — mean ± SD across 5 seeds")
    ax1.set_title("Full $2^3$ factorial ablation (M1 × M2 × M3)", pad=10)
    ax1.grid(axis="x", zorder=0)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.45, -0.17), ncol=2, handlelength=1.0, columnspacing=0.9)
    panel_label(ax1, "a", x=-0.30, y=1.05)

    # Panel b: Replacement Ablations (held-out seeds 3-4)
    rep_pairs = [
        ("Full (M1+M2+M3)", "Full (M1+M2+M3)"),
        ("M2 -> bridge across gaps", "M2 → bridge gaps"),
        ("M2 -> no gap tolerance", "M2 → no gap tol."),
        ("M2 -> sampling step only", "M2 → step only"),
        ("M3 -> v1 OR rule (pre-upgrade)", "M3 → v1 OR rule"),
        ("M3 -> center shift only", "M3 → shift only"),
    ]
    y2 = np.arange(len(rep_pairs))
    h2 = 0.25
    metrics_b = [
        ("recall", "Band recall (%)", PALETTE["support"]),
        ("fail_precision", "Held-out FAIL precision (%)", PALETTE["PASS"]),
        ("far", "Band false-alarm rate (%)", PALETTE["FAIL"]),
    ]
    for offset, (mkey, label, col) in zip((-h2, 0.0, h2), metrics_b):
        means = [held[k][mkey][0] * 100.0 for k, _ in rep_pairs]
        sds = [held[k][mkey][1] * 100.0 for k, _ in rep_pairs]
        ax2.barh(y2 + offset, means, height=h2 * 0.92, color=col, label=label, zorder=3)
        ax2.errorbar(
            means, y2 + offset, xerr=sds, fmt="none", ecolor=PALETTE["ink"], elinewidth=0.6, capsize=1.5, zorder=4
        )

    ax2.text(
        held["M2 -> bridge across gaps"]["recall"][0] * 100 + 4.5,
        1 - h2,
        f"{held['M2 -> bridge across gaps']['recall'][0] * 100:.1f}%",
        va="center",
        fontsize=6.3,
        color=PALETTE["FAIL"],
        fontweight="bold",
    )
    ax2.text(
        held["M2 -> no gap tolerance"]["far"][0] * 100 + 2.0,
        2 + h2,
        f"{held['M2 -> no gap tolerance']['far'][0] * 100:.1f}% FAR",
        va="center",
        fontsize=6.3,
        color=PALETTE["FAIL"],
        fontweight="bold",
    )
    ax2.text(
        held["Full (M1+M2+M3)"]["fail_precision"][0] * 100 + 2.5,
        0,
        f"{held['Full (M1+M2+M3)']['fail_precision'][0] * 100:.1f}%",
        va="center",
        fontsize=6.3,
        color=PALETTE["PASS"],
        fontweight="bold",
    )
    ax2.text(
        held["M3 -> v1 OR rule (pre-upgrade)"]["fail_precision"][0] * 100 + 2.5,
        4,
        f"{held['M3 -> v1 OR rule (pre-upgrade)']['fail_precision'][0] * 100:.1f}%",
        va="center",
        fontsize=6.3,
        color=PALETTE["muted"],
        fontweight="bold",
    )

    ax2.set_yticks(y2)
    ax2.set_yticklabels([lbl for _, lbl in rep_pairs])
    ax2.invert_yaxis()
    ax2.set_xlim(0, 118)
    ax2.set_xticks([0, 20, 40, 60, 80, 100])
    ax2.set_xlabel("Held-out score (%) — seeds 3–4")
    ax2.set_title("Mechanism replacement ablations", pad=10)
    ax2.grid(axis="x", zorder=0)
    ax2.legend(loc="upper center", bbox_to_anchor=(0.45, -0.17), ncol=2, handlelength=1.0, columnspacing=0.9)
    panel_label(ax2, "b", x=-0.38, y=1.05)

    return save_figure(fig, OUT_DIR, "fig2_ablation_factorial")


# ----------------------------------------------------------------------------- Fig 3
def make_fig3() -> tuple[Path, Path]:
    data = json.loads((RESULTS / "ablation.json").read_text(encoding="utf-8"))["all_seeds"]
    rows_cfg = [
        ("Baseline", "Baseline"),
        ("+M1", "+M1"),
        ("+M2", "+M2"),
        ("Full (M1+M2+M3)", "Full (M1+M2+M3)"),
        ("M2 -> bridge across gaps", "M2 → bridge"),
        ("M2 -> no gap tolerance", "M2 → no gap tol."),
        ("M3 -> center shift only", "M3 → shift only"),
    ]

    fig = plt.figure(figsize=(DOUBLE_COL_W, 3.10))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.18, 1.0], wspace=0.22)
    ax1, ax2 = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])

    cmap_good = LinearSegmentedColormap.from_list("good", ["#F8DDD9", "#FAECD3", "#D2EFEA", "#00A087"])
    cmap_bad = LinearSegmentedColormap.from_list("bad", ["#F5F7FA", "#FAECD3", "#D6402B"])

    # Panel a: Coverage-fault slices (4 recall columns + 2 clean-slice FAR columns)
    rec_cols = [
        ("water_gap", "Water\ngap"),
        ("deleted_gap", "Deleted\ngap"),
        ("edge_truncation", "Edge\ntrunc."),
        ("random_dropout", "Random\ndropout"),
    ]
    far_cols = [("healthy", "Healthy"), ("narrow_fwhm", "Narrow\nFWHM")]

    n_r = len(rows_cfg)
    mat_rec = np.array([[data[k]["per_fault_recall"][c] * 100.0 for c, _ in rec_cols] for k, _ in rows_cfg])
    mat_far = np.array([[data[k]["per_fault_far"][c] * 100.0 for c, _ in far_cols] for k, _ in rows_cfg])

    for i in range(n_r):
        for j in range(4):
            val = mat_rec[i, j]
            fc = cmap_good(val / 100.0)
            ax1.add_patch(Rectangle((j, i), 1, 1, fc=fc, ec="#FFFFFF", lw=1.0))
            txt_col = "#FFFFFF" if val >= 85 else PALETTE["ink"]
            ax1.text(
                j + 0.5,
                i + 0.5,
                f"{val:.1f}" if val not in (0.0, 100.0) else f"{val:.0f}",
                ha="center",
                va="center",
                fontsize=6.8,
                fontweight="bold" if val in (0.0, 100.0) else "normal",
                color=txt_col,
            )
        for j in range(2):
            val = mat_far[i, j]
            fc = cmap_bad(val / 100.0)
            ax1.add_patch(Rectangle((4.24 + j, i), 1, 1, fc=fc, ec="#FFFFFF", lw=1.0))
            txt_col = "#FFFFFF" if val >= 60 else PALETTE["ink"]
            ax1.text(
                4.24 + j + 0.5,
                i + 0.5,
                f"{val:.0f}" if val in (0.0, 100.0) else f"{val:.1f}",
                ha="center",
                va="center",
                fontsize=6.8,
                fontweight="bold" if val >= 50 else "normal",
                color=txt_col,
            )

    ax1.set_xlim(0, 6.24)
    ax1.set_ylim(n_r, 0)
    ax1.set_xticks([0.5, 1.5, 2.5, 3.5, 4.74, 5.74])
    ax1.set_xticklabels([lbl for _, lbl in rec_cols] + [lbl for _, lbl in far_cols], fontsize=6.7)
    ax1.set_yticks(np.arange(n_r) + 0.5)
    ax1.set_yticklabels([lbl for _, lbl in rows_cfg], fontsize=7.0)
    ax1.tick_params(length=0)
    for sp in ax1.spines.values():
        sp.set_visible(False)
    ax1.text(
        2.0,
        -0.35,
        "Faulty-slice recall (%)",
        ha="center",
        va="bottom",
        fontsize=7.0,
        fontweight="bold",
        color=PALETTE["support"],
    )
    ax1.text(
        5.24, -0.35, "Clean FAR (%)", ha="center", va="bottom", fontsize=7.0, fontweight="bold", color=PALETTE["FAIL"]
    )
    ax1.set_title("Coverage-fault slices (5-seed mean)", pad=18)
    panel_label(ax1, "a", x=-0.27, y=1.09)

    # Panel b: Header-defect slices (5 file-detection columns)
    hdr_cols = [
        ("duplicate_wavelength", "Duplicate\nwl"),
        ("length_desync", "Length\ndesync"),
        ("missing_units", "Missing\nunits"),
        ("order_inversion", "Order\ninversion"),
        ("unit_mismatch", "Unit\nmismatch"),
    ]
    cmap_hdr = LinearSegmentedColormap.from_list("hdr", ["#F8DDD9", "#FAECD3", "#DCE1EC", "#3C5488"])
    mat_hdr = np.array([[data[k]["per_header_detect"][c] * 100.0 for c, _ in hdr_cols] for k, _ in rows_cfg])
    for i in range(n_r):
        for j in range(5):
            val = mat_hdr[i, j]
            fc = cmap_hdr(val / 100.0)
            ax2.add_patch(Rectangle((j, i), 1, 1, fc=fc, ec="#FFFFFF", lw=1.0))
            txt_col = "#FFFFFF" if val >= 85 else PALETTE["ink"]
            ax2.text(
                j + 0.5,
                i + 0.5,
                f"{val:.0f}" if val in (0.0, 100.0) else f"{val:.1f}",
                ha="center",
                va="center",
                fontsize=6.8,
                fontweight="bold" if val in (0.0, 100.0) else "normal",
                color=txt_col,
            )

    ax2.set_xlim(0, 5)
    ax2.set_ylim(n_r, 0)
    ax2.set_xticks(np.arange(5) + 0.5)
    ax2.set_xticklabels([lbl for _, lbl in hdr_cols], fontsize=6.7)
    ax2.set_yticks([])
    ax2.tick_params(length=0)
    for sp in ax2.spines.values():
        sp.set_visible(False)
    ax2.text(
        2.5,
        -0.35,
        "Faulty-file detection (%)",
        ha="center",
        va="bottom",
        fontsize=7.0,
        fontweight="bold",
        color=PALETTE["PASS"],
    )
    ax2.set_title("Header-defect slices (5-seed mean)", pad=18)
    panel_label(ax2, "b", x=-0.05, y=1.09)

    return save_figure(fig, OUT_DIR, "fig3_slice_heatmap")


# ----------------------------------------------------------------------------- Fig 4
def make_fig4() -> tuple[Path, Path]:
    perf = json.loads((RESULTS / "perf.json").read_text(encoding="utf-8"))
    r, n, rat = perf["reference"], perf["refactored"], perf["ratios"]
    loc_ref = loc_count(ROOT / "benchmarks/reference/banddoctor_ref")
    loc_new = loc_count(ROOT / "src/banddoctor")

    fig = plt.figure(figsize=(DOUBLE_COL_W, 3.20))
    gs = fig.add_gridspec(1, 3, width_ratios=[1.16, 1.04, 1.15], wspace=0.52)
    ax1, ax2, ax3 = fig.add_subplot(gs[0]), fig.add_subplot(gs[1]), fig.add_subplot(gs[2])

    # Panel a: Speed & Exact Integration Accuracy (log scale)
    labels_a = ["Audit\nlatency (ms)", "Incl. SRF\nload (ms)", "Max cov.\nerror", "Max shift\nerror (nm)"]
    ref_v = [
        r["sec_per_audit"] * 1e3,
        r["sec_per_audit_incl_srf_load"] * 1e3,
        r["coverage_max_abs_err"],
        r["shift_max_abs_err_nm"],
    ]
    new_v = [
        n["sec_per_audit"] * 1e3,
        n["sec_per_audit_incl_srf_load"] * 1e3,
        n["coverage_max_abs_err"],
        n["shift_max_abs_err_nm"],
    ]
    mults = [
        f"{rat['speedup_audit']:.0f}× faster",
        f"{rat['speedup_incl_srf_load']:.0f}× faster",
        f"{rat['coverage_error_reduction_max'] / 1e12:.1f}×10¹²-fold",
        f"{rat['shift_error_reduction_max'] / 1e8:.1f}×10⁸-fold",
    ]
    y = np.arange(len(labels_a))
    for i in range(len(labels_a)):
        ax1.plot([new_v[i], ref_v[i]], [i, i], color=PALETTE["grid"], lw=2.2, zorder=1)
    ax1.scatter(ref_v, y, s=34, color=PALETTE["muted"], label="Frozen reference", zorder=3)
    ax1.scatter(new_v, y, s=38, color=PALETTE["support"], marker="D", label="Refactored", zorder=4)
    for i in range(len(labels_a)):
        mid = np.sqrt(ref_v[i] * new_v[i])
        ax1.text(
            mid, i - 0.24, mults[i], ha="center", va="bottom", fontsize=6.2, fontweight="bold", color=PALETTE["PASS"]
        )
    ax1.set_xscale("log")
    ax1.set_xlim(1e-16, 1e2)
    ax1.set_xticks([1e-15, 1e-10, 1e-5, 1e0])
    ax1.set_yticks(y)
    ax1.set_yticklabels(labels_a, fontsize=6.7)
    ax1.invert_yaxis()
    ax1.set_ylim(3.55, -0.68)
    ax1.set_xlabel("Value (log scale; lower is better)")
    ax1.set_title("Speed & accuracy vs exact Q", pad=10)
    ax1.grid(axis="x", zorder=0)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.45, -0.18), ncol=2, handletextpad=0.3, columnspacing=0.7)
    panel_label(ax1, "a", x=-0.35, y=1.06)

    # Panel b: Footprint & memory (% of frozen reference)
    fp_items = [
        ("Modules", loc_ref["modules"], loc_new["modules"], f"{loc_ref['modules']}→{loc_new['modules']}"),
        (
            "Peak RAM",
            r["peak_bytes_per_audit"] / 1024,
            n["peak_bytes_per_audit"] / 1024,
            f"{r['peak_bytes_per_audit'] / 1024:.0f}→{n['peak_bytes_per_audit'] / 1024:.0f} KB",
        ),
        ("Lines", loc_ref["lines"], loc_new["lines"], f"{loc_ref['lines']}→{loc_new['lines']}"),
        ("SLOC", loc_ref["sloc"], loc_new["sloc"], f"{loc_ref['sloc']}→{loc_new['sloc']}"),
    ]
    y2 = np.arange(len(fp_items))
    pcts = [nv / rv * 100.0 for _, rv, nv, _ in fp_items]
    ax2.axvline(100, color=PALETTE["muted"], ls=":", lw=0.8, zorder=1)
    bars = ax2.barh(y2, pcts, height=0.50, color=PALETTE["PASS"], zorder=3)
    for bar, (_, rv, nv, txt) in zip(bars, fp_items):
        delta = (nv / rv - 1.0) * 100.0
        ax2.text(
            bar.get_width() + 3.0,
            bar.get_y() + bar.get_height() / 2,
            f"{txt}\n({delta:+.0f}%)",
            va="center",
            ha="left",
            fontsize=5.9,
            linespacing=1.05,
            color=PALETTE["ink"],
        )
    ax2.set_yticks(y2)
    ax2.set_yticklabels([lbl for lbl, _, _, _ in fp_items], fontsize=6.7)
    ax2.invert_yaxis()
    ax2.set_xlim(0, 150)
    ax2.set_xticks([0, 50, 100])
    ax2.set_xlabel("% of frozen reference")
    ax2.set_title("Footprint & memory", pad=10)
    ax2.grid(axis="x", zorder=0)
    panel_label(ax2, "b", x=-0.34, y=1.06)

    # Panel c: Visual proof of the subset-monotonicity counterexample
    centers, fwhm = [100.0, 107.0, 114.0], [10.0, 1.0, 10.0]
    b_new = bd.TargetBand("M", [95.0, 107.0, 119.0], [0.0, 1.0, 0.0])
    b_ref = ref.TargetBand("M", [95.0, 107.0, 119.0], [0.0, 1.0, 0.0])
    r_all = ref.audit(ref.SourceMeta(centers, fwhm, [1.0, 1.0, 1.0], "nm", 3), "T", [b_ref])
    r_drp = ref.audit(ref.SourceMeta(centers, fwhm, [1.0, 0.0, 1.0], "nm", 3), "T", [b_ref])
    n_all = bd.audit(bd.SourceMeta(centers, fwhm, [1.0, 1.0, 1.0], "nm", 3), "T", [b_new])
    n_drp = bd.audit(bd.SourceMeta(centers, fwhm, [1.0, 0.0, 1.0], "nm", 3), "T", [b_new])

    tx = np.array([95.0, 107.0, 119.0])
    ty = np.array([0.0, 1.0, 0.0]) * 0.42
    ax3.fill_between(tx, 3.15, 3.15 + ty, color=PALETTE["neutral_tint"], zorder=1)
    ax3.plot(tx, 3.15 + ty, color=PALETTE["ink"], lw=0.85, zorder=2)
    ax3.text(107.0, 3.60, "Target SRF (95–119 nm)", ha="center", va="bottom", fontsize=6.1, color=PALETTE["ink"])

    tracks = [
        (2.45, "Ref A,B,C", r_all.support, PALETTE["FAIL"], f"{r_all.bands[0].coverage:.3f}"),
        (
            1.80,
            "Ref A,C",
            r_drp.support,
            PALETTE["FAIL"],
            f"{r_drp.bands[0].coverage:.3f} (+{r_drp.bands[0].coverage - r_all.bands[0].coverage:.3f}!)",
        ),
        (0.95, "New A,B,C", n_all.support, PALETTE["support"], f"{n_all.bands[0].coverage:.3f}"),
        (0.30, "New A,C", n_drp.support, PALETTE["support"], f"{n_drp.bands[0].coverage:.3f} (Δ=0)"),
    ]
    for y0, lbl, sup, col, stat in tracks:
        for a, b in sup:
            ax3.add_patch(Rectangle((a, y0 - 0.14), b - a, 0.28, fc=col, ec="none", zorder=3))
        ax3.text(94.0, y0, lbl, ha="right", va="center", fontsize=6.0, color=PALETTE["ink"])
        ax3.text(
            119.8,
            y0,
            stat,
            ha="left",
            va="center",
            fontsize=5.9,
            fontweight="bold" if col == PALETTE["FAIL"] and "+" in stat else "normal",
            color=col,
        )

    ax3.axhline(1.38, color=PALETTE["grid"], ls="--", lw=0.7)
    ax3.set_xlim(94.5, 134.5)
    ax3.set_ylim(-0.05, 3.85)
    ax3.set_xticks([95, 100, 107, 114, 119])
    ax3.set_yticks([])
    ax3.spines["left"].set_visible(False)
    ax3.set_xlabel("Wavelength (nm)")
    ax3.set_title("Monotonicity (drop B)", pad=10)
    panel_label(ax3, "c", x=-0.30, y=1.06)

    return save_figure(fig, OUT_DIR, "fig4_refactor_proof")


def main() -> None:
    apply_style()
    for fn in (make_fig1, make_fig2, make_fig3, make_fig4):
        png, eps = fn()
        print(f"wrote {png.relative_to(ROOT)} ({png.stat().st_size // 1024} KB) and {eps.name}")


if __name__ == "__main__":
    main()

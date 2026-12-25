"""Unified publication figure styling (Nature-family aesthetic, 800 dpi PNG + vector EPS).

Shares the exact color palette with ``src/banddoctor/render.py`` and ``space/style.css``.
All fill tints are pre-blended opaque hex colors so EPS output stays 100% vector with
zero PostScript transparency warnings.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt

# Exact palette shared with src/banddoctor/render.py and space/style.css
PALETTE = {
    "PASS": "#3C5488",
    "WARN": "#E39B2D",
    "FAIL": "#D6402B",
    "support": "#00A087",
    "gap": "#F6E4DD",
    "ink": "#1F1F1F",
    "muted": "#6E6E6E",
    "grid": "#E6E6E6",
    "valid": "#7A7A7A",
    # Opaque pre-blended tints (for EPS without alpha warnings)
    "PASS_tint": "#DCE1EC",
    "WARN_tint": "#FAECD3",
    "FAIL_tint": "#F8DDD9",
    "support_tint": "#D2EFEA",
    "neutral_tint": "#F2F4F7",
}

MM_TO_IN = 1.0 / 25.4
DOUBLE_COL_W = 183.0 * MM_TO_IN  # Nature full-width 183 mm


def apply_style() -> None:
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "font.size": 8.0,
            "axes.titlesize": 8.5,
            "axes.titleweight": "bold",
            "axes.labelsize": 8.0,
            "axes.labelcolor": PALETTE["ink"],
            "axes.edgecolor": PALETTE["ink"],
            "axes.linewidth": 0.7,
            "xtick.labelsize": 7.2,
            "ytick.labelsize": 7.2,
            "xtick.color": PALETTE["ink"],
            "ytick.color": PALETTE["ink"],
            "xtick.major.width": 0.65,
            "ytick.major.width": 0.65,
            "xtick.major.size": 3.0,
            "ytick.major.size": 3.0,
            "xtick.direction": "out",
            "ytick.direction": "out",
            "legend.fontsize": 7.0,
            "legend.frameon": False,
            "grid.color": PALETTE["grid"],
            "grid.linewidth": 0.55,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFFFF",
            "savefig.facecolor": "#FFFFFF",
            "ps.fonttype": 42,
            "pdf.fonttype": 42,
            "svg.fonttype": "none",
        }
    )


def panel_label(ax: plt.Axes, letter: str, x: float = -0.10, y: float = 1.07) -> None:
    ax.text(
        x,
        y,
        letter,
        transform=ax.transAxes,
        fontsize=10.5,
        fontweight="bold",
        color=PALETTE["ink"],
        va="bottom",
        ha="left",
    )


def save_figure(fig: plt.Figure, out_dir: Path, stem: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / f"{stem}.png"
    eps = out_dir / f"{stem}.eps"
    fig.savefig(png, dpi=800, bbox_inches="tight", pad_inches=0.05)
    fig.savefig(eps, format="eps", bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return png, eps

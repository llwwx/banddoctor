"""Synthetic analytic reflectance library (1 nm, 350-2600 nm) for eight surface classes.

Each class is a parametric model of the diagnostic shape of that surface (chlorophyll and
red edge, leaf-water, cellulose/lignin, iron-oxide and clay, ice, Al-OH and carbonate
absorptions). Parameters are jittered per seed so that the library spans realistic shape
variation without relying on downloaded spectral libraries.
"""

from __future__ import annotations

import numpy as np

WL = np.arange(350.0, 2601.0, 1.0)
CLASSES = ["vegetation", "dry_vegetation", "soil", "water", "snow", "asphalt", "concrete", "kaolinite", "calcite"]


def _g(c: float, w: float) -> np.ndarray:
    return np.exp(-0.5 * ((WL - c) / w) ** 2)


def _s(c: float, w: float) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-(WL - c) / w))


def _leaf_water(depth: float) -> np.ndarray:
    a = 0.04 * _g(970, 22) + 0.12 * _g(1190, 35) + 1.1 * _g(1450, 55) + 1.9 * _g(1940, 70) + 0.9 * _s(1880, 40)
    return np.exp(-depth * a)


def spectrum(kind: str, rng: np.random.Generator) -> np.ndarray:
    j = lambda x, f=0.15: x * (1 + f * rng.uniform(-1, 1))  # noqa: E731
    p = lambda x, d=6.0: x + rng.uniform(-d, d)  # noqa: E731
    if kind == "vegetation":
        vis = 0.03 + j(0.05) * _g(p(550), 28) - 0.02 * _g(p(670), 20)
        nir = j(0.45) * _s(p(715, 4), j(11, 0.1)) * _leaf_water(j(1.0, 0.3))
        r = vis + nir * (1 - 0.15 * _s(1300, 120))
    elif kind == "dry_vegetation":
        r = j(0.12) + j(0.28) * _s(p(700), 140)
        r = r * (1 - j(0.18) * _g(p(2100), 35) - j(0.12) * _g(p(2300), 30)) * _leaf_water(j(0.25, 0.4))
    elif kind == "soil":
        r = j(0.07) + j(0.33) * (1 - np.exp(-(WL - 350) / j(550)))
        r = r * (
            1
            - j(0.10) * _g(p(900), 70)
            - j(0.10) * _g(1415, 20)
            - j(0.14) * _g(1915, 30)
            - j(0.12) * _g(p(2205, 4), 22)
        )
    elif kind == "water":
        r = j(0.05) * _g(p(500), 70) + j(0.012) * _g(p(690), 15) + 0.01 * np.exp(-(WL - 350) / 120)
        r = r + 0.002 * _s(2000, 200)
    elif kind == "snow":
        r = j(0.95, 0.05) - 0.12 * _s(800, 150)
        r = r * (1 - j(0.25) * _g(p(1030), 40) - j(0.45) * _g(p(1260), 50) - 0.85 * _s(1420, 30))
        r = r + j(0.22) * _g(1800, 80) + j(0.14) * _g(2240, 90)
    elif kind == "asphalt":
        r = j(0.05) + j(0.12) * (WL - 350) / 2250 - 0.01 * _g(1730, 20) - 0.015 * _g(2310, 30)
    elif kind == "concrete":
        r = j(0.22) + j(0.16) * _s(p(500), 80) - j(0.05) * _g(1900, 40) - j(0.06) * _g(p(2330), 30)
    elif kind == "kaolinite":
        r = j(0.55) + j(0.2) * _s(500, 100)
        r = r * (
            1
            - j(0.12) * _g(1395, 8)
            - j(0.14) * _g(1414, 9)
            - j(0.28) * _g(2165, 12)
            - j(0.38) * _g(2207, 14)
            - 0.08 * _g(1915, 25)
        )
    elif kind == "calcite":
        r = j(0.45) + j(0.25) * _s(500, 120)
        r = r * (1 - j(0.40) * _g(p(2340, 3), 28) - j(0.12) * _g(1995, 25) - 0.1 * _g(1880, 30))
    else:
        raise ValueError(kind)
    tilt = 1 + 0.05 * rng.uniform(-1, 1) * (WL - 1475) / 1125
    return np.clip(r * tilt, 0.0, 1.0)


def library(seed: int, per_class: int = 6) -> tuple[np.ndarray, list[str]]:
    """Return (n_spectra x len(WL)) reflectance and class labels."""
    rng = np.random.default_rng(seed)
    rows, labels = [], []
    for k in CLASSES:
        for _ in range(per_class):
            rows.append(spectrum(k, rng))
            labels.append(k)
    return np.vstack(rows), labels

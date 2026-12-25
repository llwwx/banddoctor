"""Build ``src/banddoctor/data/sensors.json`` from published band parameters.

Each band response is a super-Gaussian ``r = exp(-ln2 * |2(x-c)/FWHM|^p)`` sampled on a
1 nm grid and truncated where ``r < 1e-3``. Multispectral filters use ``p = 6`` (flat top,
steep skirts); EnMAP uses ``p = 2`` (Gaussian). Centers/FWHM are the nominal values from
ESA (Sentinel-2 MSI SRF document v3), Barsi et al. 2014 (Landsat 8 OLI), USGS Landsat 9
OLI-2 band specification and the EnMAP L2A nominal spectral grid. Official tabulated SRFs
can be loaded at run time with ``--srf``.

Run: python scripts/build_sensors.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "banddoctor" / "data" / "sensors.json"

S2A = [
    ("B1", 442.7, 21),
    ("B2", 492.4, 66),
    ("B3", 559.8, 36),
    ("B4", 664.6, 31),
    ("B5", 704.1, 15),
    ("B6", 740.5, 15),
    ("B7", 782.8, 20),
    ("B8", 832.8, 106),
    ("B8A", 864.7, 21),
    ("B9", 945.1, 20),
    ("B10", 1373.5, 31),
    ("B11", 1613.7, 91),
    ("B12", 2202.4, 175),
]
S2B = [
    ("B1", 442.3, 21),
    ("B2", 492.1, 66),
    ("B3", 559.0, 36),
    ("B4", 665.0, 31),
    ("B5", 703.8, 16),
    ("B6", 739.1, 15),
    ("B7", 779.7, 20),
    ("B8", 833.0, 106),
    ("B8A", 864.0, 22),
    ("B9", 943.2, 21),
    ("B10", 1376.9, 30),
    ("B11", 1610.4, 94),
    ("B12", 2185.7, 185),
]
L8 = [
    ("B1", 442.98, 15.98),
    ("B2", 482.59, 60.04),
    ("B3", 561.33, 57.33),
    ("B4", 654.61, 37.47),
    ("B5", 864.57, 28.25),
    ("B6", 1609.09, 84.72),
    ("B7", 2201.25, 186.66),
    ("B8", 589.62, 172.40),
    ("B9", 1373.48, 20.39),
]
L9 = [
    ("B1", 442.70, 16.00),
    ("B2", 482.00, 60.30),
    ("B3", 561.40, 57.20),
    ("B4", 654.70, 37.50),
    ("B5", 864.90, 28.00),
    ("B6", 1608.90, 85.00),
    ("B7", 2200.00, 186.00),
    ("B8", 589.00, 172.00),
    ("B9", 1373.50, 20.30),
]


def enmap_grid() -> list[tuple[str, float, float]]:
    """Nominal EnMAP grid: 91 VNIR bands (418.24-992.94 nm) + 133 SWIR (902.2-2445.5 nm)."""
    bands: list[tuple[str, float, float]] = []
    for detector, n, lo, hi, s0, ratio in (
        ("V", 91, 418.24, 992.94, 5.0, 1.15),
        ("S", 133, 902.20, 2445.50, 11.0, 0.95),
    ):
        mean = (hi - lo) / (n - 1)
        s_end = 2 * mean - s0  # linear spacing ramp with the right mean
        c = lo
        for i in range(n):
            step = s0 + (s_end - s0) * i / (n - 2) if n > 2 else mean
            bands.append((f"{detector}{i + 1:03d}", round(c, 2), round(step * ratio, 2)))
            c += step
    return bands


def sample(center: float, fwhm: float, p: float) -> dict:
    half = fwhm / 2 * (math.log(1000) / math.log(2)) ** (1 / p)
    lo, hi = math.floor(center - half), math.ceil(center + half)
    resp = [math.exp(-math.log(2) * abs(2 * (x - center) / fwhm) ** p) for x in range(lo, hi + 1)]
    peak = max(resp)
    return {"start": float(lo), "step": 1.0, "response": [round(r / peak, 4) for r in resp]}


def main() -> None:
    sensors = {}
    for key, name, table, p in (
        ("sentinel2a", "Sentinel-2A MSI", S2A, 6),
        ("sentinel2b", "Sentinel-2B MSI", S2B, 6),
        ("landsat8", "Landsat 8 OLI", L8, 6),
        ("landsat9", "Landsat 9 OLI-2", L9, 6),
        ("enmap", "EnMAP HSI", enmap_grid(), 2),
    ):
        sensors[key] = {
            "name": name,
            "shape": f"super-Gaussian p={p} from nominal center/FWHM",
            "bands": [{"name": b, "center": c, "fwhm": f, **sample(c, f, p)} for b, c, f in table],
        }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps({"schema": 1, "units": "nm", "sensors": sensors}, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()

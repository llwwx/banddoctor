"""Regenerate the lightweight example metadata files in ``examples/``.

Run: python scripts/make_examples.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"
WATER = [(1340, 1460), (1790, 1970)]


def grid(lo: float, hi: float, step: float) -> list[float]:
    return [round(lo + i * step, 4) for i in range(int(round((hi - lo) / step)) + 1)]


def block(name: str, values: list[float], per_line: int = 8, fmt: str = "{:g}") -> str:
    rows = [", ".join(fmt.format(v) for v in values[i : i + per_line]) for i in range(0, len(values), per_line)]
    return f"{name} = {{\n " + ",\n ".join(rows) + "}\n"


def hdr(
    bands: int,
    wl: list[float],
    units: str | None,
    fwhm: list[float] | None = None,
    bbl: list[int] | None = None,
    description: str = "",
) -> str:
    out = "ENVI\n"
    out += f"description = {{\n  {description}}}\n"
    out += f"samples = 1\nlines = 1\nbands = {bands}\nheader offset = 0\nfile type = ENVI Standard\n"
    out += "data type = 4\ninterleave = bsq\nbyte order = 0\n"
    if units is not None:
        out += f"wavelength units = {units}\n"
    out += block("wavelength", wl)
    if fwhm is not None:
        out += block("fwhm", fwhm)
    if bbl is not None:
        out += block("bbl", bbl, per_line=20, fmt="{:d}")
    return out


def main() -> None:
    (EX / "healthy").mkdir(parents=True, exist_ok=True)
    (EX / "broken").mkdir(parents=True, exist_ok=True)
    wl = grid(400, 2500, 10)
    fw = [10.0] * len(wl)
    n = len(wl)
    files: dict[str, str] = {}

    files["healthy/full_range_nm.hdr"] = hdr(
        n, wl, "Nanometers", fw, [1] * n, "Healthy 400-2500 nm, 10 nm sampling, FWHM 10 nm"
    )
    files["healthy/full_range_um.json"] = json.dumps(
        {
            "wavelength_units": "micrometers",
            "bands": n,
            "wavelength": [round(x / 1000, 4) for x in wl],
            "fwhm": [round(x / 1000, 4) for x in fw],
            "bbl": [1] * n,
        },
        indent=1,
    )
    files["healthy/full_range.csv"] = "# units: nm\nwavelength,fwhm,bbl\n" + "".join(
        f"{w:g},{f:g},1\n" for w, f in zip(wl, fw)
    )

    files["broken/unit_nm_declared_um_values.hdr"] = hdr(
        n,
        [round(x / 1000, 4) for x in wl],
        "Nanometers",
        [round(x / 1000, 4) for x in fw],
        [1] * n,
        "Same spectrum as healthy/full_range_nm.hdr; values in micrometers but header says Nanometers",
    )
    files["broken/unit_um_declared_nm_values.hdr"] = hdr(
        n,
        wl,
        "Micrometers",
        fw,
        [1] * n,
        "Same spectrum as healthy/full_range_nm.hdr; values in nanometers but header says Micrometers",
    )

    bad = [any(a <= w <= b for a, b in WATER) for w in wl]
    files["broken/length_desync.hdr"] = hdr(
        n - sum(bad),
        wl,
        "Nanometers",
        fw,
        [0 if b else 1 for b in bad],
        "Water-vapour bands were deleted from the cube; wavelength/fwhm/bbl still list all 211",
    )

    vnir = grid(400, 1050, 10)
    swir = grid(1000, 2500, 10)
    files["broken/vnir_swir_inversion.hdr"] = hdr(
        len(vnir) + len(swir),
        vnir + swir,
        "Nanometers",
        [10.0] * (len(vnir) + len(swir)),
        [1] * (len(vnir) + len(swir)),
        "Two-detector table concatenated without sorting: VNIR ends at 1050 nm, SWIR restarts at 1000 nm",
    )

    wl2 = grid(450, 2250, 10)
    bbl2 = [0 if any(a <= w <= b for a, b in WATER) else 1 for w in wl2]
    files["broken/water_gap_edge_truncation.hdr"] = hdr(
        len(wl2),
        wl2,
        "Nanometers",
        [10.0] * len(wl2),
        bbl2,
        "Range cut to 450-2250 nm and water-vapour windows flagged bad: S2 B1/B12 only half covered, B10 empty",
    )

    files["broken/missing_units.hdr"] = hdr(n, wl, None, fw, [1] * n, "No wavelength units field")

    keep = [w for w, b in zip(wl, bad) if not b]
    files["broken/deleted_bands_no_fwhm.csv"] = "# units: nm\nwavelength\n" + "".join(f"{w:g}\n" for w in keep)

    dup = wl[:100] + [wl[99]] + wl[100:]
    files["broken/duplicate_wavelength.json"] = json.dumps(
        {"wavelength units": "nm", "bands": len(dup), "wavelength": dup, "fwhm": [10.0] * len(dup)}, indent=1
    )

    for rel, text in files.items():
        (EX / rel).write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(files)} example files")


if __name__ == "__main__":
    main()

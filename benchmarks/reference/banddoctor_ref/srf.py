"""Target sensor spectral response functions: built-in library and custom tables."""

from __future__ import annotations

import csv
import io
import json
import re
from functools import lru_cache
from importlib import resources
from pathlib import Path

from .model import TargetBand
from .parsers import ParseError
from .units import normalize_units, to_nm_factor


@lru_cache(maxsize=1)
def _library() -> dict:
    text = resources.files("banddoctor").joinpath("data/sensors.json").read_text(encoding="utf-8")
    return json.loads(text)


def sensor_ids() -> list[str]:
    return list(_library()["sensors"])


def sensor_name(sensor_id: str) -> str:
    return _library()["sensors"][sensor_id]["name"]


def _band_from_compact(b: dict, factor: float = 1.0) -> TargetBand:
    if "wavelength" in b:
        wl = [float(x) * factor for x in b["wavelength"]]
    else:
        wl = [(b["start"] + i * b["step"]) * factor for i in range(len(b["response"]))]
    return _clean(b["name"], wl, [float(r) for r in b["response"]])


def _clean(name: str, wl: list[float], resp: list[float]) -> TargetBand:
    if len(wl) != len(resp) or len(wl) < 2:
        raise ParseError(f"SRF band {name!r}: need >= 2 samples with matching lengths")
    if any(wl[i + 1] <= wl[i] for i in range(len(wl) - 1)):
        raise ParseError(f"SRF band {name!r}: wavelengths must be strictly increasing")
    if any(r < 0 for r in resp):
        raise ParseError(f"SRF band {name!r}: negative response")
    peak = max(resp)
    if peak <= 0:
        raise ParseError(f"SRF band {name!r}: response is zero everywhere")
    nz = [i for i, r in enumerate(resp) if r > 0]
    a, b = max(0, nz[0] - 1), min(len(wl), nz[-1] + 2)
    return TargetBand(name, wl[a:b], [r / peak for r in resp[a:b]])


def load_sensor(sensor_id: str) -> tuple[str, list[TargetBand]]:
    lib = _library()["sensors"]
    key = sensor_id.lower().replace("-", "").replace("_", "")
    if key not in lib:
        raise ParseError(f"unknown sensor {sensor_id!r}; choose from {', '.join(lib)}")
    s = lib[key]
    return s["name"], [_band_from_compact(b) for b in s["bands"]]


def load_srf_file(path: str | Path, units: str | None = None) -> tuple[str, list[TargetBand]]:
    """Load a custom SRF table (.csv: wavelength + one column per band; .json)."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json":
        obj = json.loads(text)
        u = normalize_units(units or obj.get("units"))
        if u is None:
            raise ParseError(f"{p}: SRF units missing or unknown; declare 'units' (nm or um)")
        return obj.get("name", p.stem), [_band_from_compact(b, to_nm_factor(u)) for b in obj["bands"]]
    rows: list[list[str]] = []
    file_units = None
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            m = re.match(r"#\s*units?\s*[:=]\s*(.+)$", s, re.I)
            if m:
                file_units = m.group(1).strip()
            continue
        rows.extend(csv.reader(io.StringIO(s)))
    if len(rows) < 3:
        raise ParseError(f"{p}: SRF table needs a header and at least two rows")
    header = [h.strip() for h in rows[0]]
    m = re.match(r"^\s*(?:wavelength|wl|lambda)[\s_(\[]*([a-z\u00b5\u03bc]+)?", header[0], re.I)
    if not m:
        raise ParseError(f"{p}: first column must be the wavelength")
    u = normalize_units(units or (m.group(1) if m.group(1) else None) or file_units)
    if u is None:
        raise ParseError(f"{p}: SRF units missing or unknown; name the column wavelength_nm/wavelength_um")
    f = to_nm_factor(u)
    try:
        data = [[float(x) if x.strip() else 0.0 for x in r] for r in rows[1:]]
    except ValueError as e:
        raise ParseError(f"{p}: non-numeric SRF value ({e})") from e
    wl = [r[0] * f for r in data]
    bands = [_clean(header[j], wl, [r[j] if j < len(r) else 0.0 for r in data]) for j in range(1, len(header))]
    return p.stem, bands

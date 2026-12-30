"""Strict readers for source metadata (ENVI .hdr, .csv, .json, CLI lists) and target SRFs.

Readers transcribe what a file declares; every interpretation is left to the engine.
"""

from __future__ import annotations

import csv
import json
import re
from functools import lru_cache
from importlib import resources
from pathlib import Path

from .core import FAIL, Issue, SourceMeta, TargetBand, nm_factor, normalize_units

ALIAS = {
    "wavelength": "wavelength",
    "wavelengths": "wavelength",
    "wl": "wavelength",
    "center": "wavelength",
    "centre": "wavelength",
    "lambda": "wavelength",
    "band center": "wavelength",
    "fwhm": "fwhm",
    "bandwidth": "fwhm",
    "bbl": "bbl",
    "good": "bbl",
    "valid": "bbl",
    "good band": "bbl",
}
UNIT_RE = re.compile(r"^(.*?)[\s_(\[]+([a-z\u00b5\u03bc]+)[)\]]?$")


class ParseError(ValueError):
    """The input cannot be read as spectral metadata at all."""


def _key(raw: str) -> str:
    return re.sub(r"[\s_]+", " ", str(raw).strip().lower())


def _numbers(items, name: str, issues: list[Issue]) -> list[float]:
    out = []
    for i, item in enumerate(str(v).strip() for v in items):
        try:
            out.append(float(item))
        except ValueError:
            issues.append(Issue("NONNUMERIC", FAIL, f"{name}[{i}] = {item!r} is not a number", True))
    return out


def parse_envi_header(text: str, origin: str = "<hdr>") -> tuple[SourceMeta, list[Issue]]:
    body = text.lstrip("\ufeff")
    if not body.lstrip().upper().startswith("ENVI"):
        raise ParseError(f"{origin}: not an ENVI header (first token must be 'ENVI')")
    fields, buf = {}, ""
    for line in body.splitlines(keepends=True):
        if not buf and ("=" not in line or line.lstrip().startswith(";")):
            continue
        buf += line
        if buf.count("{") > buf.count("}"):
            continue
        k, _, v = buf.partition("=")
        fields[_key(k)], buf = v.strip(), ""
    if buf:
        raise ParseError(f"{origin}: unterminated '{{' in field {buf.partition('=')[0].strip()!r}")
    issues: list[Issue] = []

    def arr(n: str) -> list[float] | None:
        if n not in fields:
            return None
        values = [s for s in fields[n].strip().strip("{}").split(",") if s.strip()]
        return _numbers(values, n, issues)

    bands = fields.get("bands")
    if bands is not None and not bands.strip().isdigit():
        issues.append(Issue("NONNUMERIC", FAIL, f"bands = {bands!r} is not an integer", True))
    units = fields.get("wavelength units")
    return SourceMeta(
        arr("wavelength"),
        arr("fwhm"),
        arr("bbl"),
        units.strip("{} ") if units else None,
        int(bands) if bands and bands.strip().isdigit() else None,
        origin,
    ), issues


def _table(text: str) -> tuple[list[list[str]], str | None]:
    """Rows of a comma/semicolon/tab table without comments, plus a '# units: x' comment."""
    units, lines = None, []
    for line in text.lstrip("\ufeff").splitlines():
        s = line.strip()
        m = re.match(r"#\s*(?:wavelength[\s_]*)?units?\s*[:=]\s*(.+)$", s, re.I)
        if m:
            units = m.group(1).strip()
        elif s and not s.startswith("#"):
            lines.append(s)
    sample = "\n".join(lines)
    delim = ";" if sample.count(";") > sample.count(",") else "\t" if "\t" in sample and "," not in sample else ","
    return list(csv.reader(lines, delimiter=delim)), units


def _column(name: str) -> tuple[str, str | None]:
    k = _key(name)
    m = UNIT_RE.match(k)
    if k not in ALIAS and m and m.group(1).strip() in ALIAS:
        return ALIAS[m.group(1).strip()], m.group(2)
    return ALIAS.get(k, k), None


def parse_csv(text: str, origin: str = "<csv>") -> tuple[SourceMeta, list[Issue]]:
    rows, units = _table(text)
    if not rows:
        raise ParseError(f"{origin}: no data rows")
    try:
        float(rows[0][0])
        names, data = ["wavelength", "fwhm", "bbl"][: len(rows[0])], rows
    except ValueError:
        cols = [_column(h) for h in rows[0]]
        names, data = [c for c, _ in cols], rows[1:]
        units = units or next((u for c, u in cols if c == "wavelength" and u), None)
    if "wavelength" not in names:
        raise ParseError(f"{origin}: no wavelength column (header: {rows[0]})")
    issues: list[Issue] = []

    def col(n: str) -> list[float] | None:
        if n not in names:
            return None
        j = names.index(n)
        return _numbers([r[j] for r in data if j < len(r) and r[j].strip()], n, issues)

    return SourceMeta(col("wavelength"), col("fwhm"), col("bbl"), units, None, origin), issues


def parse_json(text: str, origin: str = "<json>") -> tuple[SourceMeta, list[Issue]]:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as e:
        raise ParseError(f"{origin}: invalid JSON ({e})") from e
    if not isinstance(obj, dict):
        raise ParseError(f"{origin}: top level must be an object")
    d, issues = {_key(k): v for k, v in obj.items()}, []

    def arr(*names: str) -> list[float] | None:
        v = next((d[n] for n in names if d.get(n) is not None), None)
        if v is not None and not isinstance(v, list):
            raise ParseError(f"{origin}: '{names[0]}' must be a list")
        return None if v is None else _numbers(v, names[0], issues)

    wl = arr("wavelength", "wavelengths")
    if wl is None:
        raise ParseError(f"{origin}: missing 'wavelength'")
    units = next((str(d[k]) for k in ("wavelength units", "units") if d.get(k) is not None), None)
    bands = d.get("bands")
    if bands is not None and (not isinstance(bands, int) or isinstance(bands, bool)):
        issues.append(Issue("NONNUMERIC", FAIL, f"bands = {bands!r} is not an integer", True))
        bands = None
    return SourceMeta(wl, arr("fwhm"), arr("bbl"), units, bands, origin), issues


def parse_list(spec: str) -> list[float]:
    """``"400,410,420"`` or inclusive range ``"400:2500:10"``."""
    parts = spec.strip().split(":")
    try:
        if len(parts) == 3:
            a, b, s = map(float, parts)
            if s <= 0:
                raise ParseError("range step must be positive")
            return [round(a + i * s, 10) for i in range(int(round((b - a) / s)) + 1)]
        return [float(x) for x in spec.split(",") if x.strip()]
    except ValueError as e:
        raise ParseError(f"cannot parse list {spec!r}") from e


def parse_band_spec(spec: str, *, size: int | None = None) -> list[int]:
    """Convert 1-based ranges to indices. With a source size, retain one invalid
    index for the header diagnostic without expanding a huge invalid range.
    """
    out = []
    for part in filter(None, (p.strip() for p in spec.split(","))):
        a, dash, b = part.partition("-")
        if not re.fullmatch(r"[0-9]+", a.strip()) or (dash and not re.fullmatch(r"[0-9]+", b.strip())):
            raise ParseError(f"bad band range {part!r}")
        lo, hi = int(a), int(b or a)
        if lo < 1 or hi < lo:
            raise ParseError(f"bad band range {part!r}")
        if size is not None and hi > size:
            return [size]
        out.extend(range(lo - 1, hi))
    return out


def load_source(path: str | Path) -> tuple[SourceMeta, list[Issue]]:
    p = Path(path)
    ext = p.suffix.lower()
    reader = {".hdr": parse_envi_header, ".csv": parse_csv, ".txt": parse_csv, ".json": parse_json}.get(ext)
    if reader is None:
        raise ParseError(f"{p}: unsupported extension {p.suffix!r} (use .hdr, .csv or .json)")
    return reader(p.read_text(encoding="utf-8-sig", errors="replace"), str(p))


# ----------------------------------------------------------------------------- SRFs
def _band(name: str, wl: list[float], resp: list[float]) -> TargetBand:
    if len(wl) != len(resp) or len(wl) < 2:
        raise ParseError(f"SRF band {name!r}: need >= 2 samples with matching lengths")
    if any(b <= a for a, b in zip(wl, wl[1:])):
        raise ParseError(f"SRF band {name!r}: wavelengths must be strictly increasing")
    if min(resp) < 0 or max(resp) <= 0:
        raise ParseError(f"SRF band {name!r}: response must be >= 0 and not all zero")
    nz = [i for i, r in enumerate(resp) if r > 0]
    a, b, peak = max(0, nz[0] - 1), min(len(wl), nz[-1] + 2), max(resp)
    return TargetBand(name, wl[a:b], [r / peak for r in resp[a:b]])


def _bands(spec: list[dict], f: float) -> list[TargetBand]:
    return [
        _band(
            b["name"],
            [float(x) * f for x in b["wavelength"]]
            if "wavelength" in b
            else [(b["start"] + i * b["step"]) * f for i in range(len(b["response"]))],
            [float(r) for r in b["response"]],
        )
        for b in spec
    ]


@lru_cache(maxsize=1)
def library() -> dict:
    return json.loads(resources.files("banddoctor").joinpath("data/sensors.json").read_text(encoding="utf-8"))


def sensor_ids() -> list[str]:
    return list(library()["sensors"])


@lru_cache(maxsize=16)
def _sensor(key: str) -> tuple[str, tuple[TargetBand, ...]]:
    s = library()["sensors"][key]
    return s["name"], tuple(_bands(s["bands"], 1.0))


def load_sensor(sensor_id: str) -> tuple[str, list[TargetBand]]:
    key = sensor_id.lower().replace("-", "").replace("_", "")
    if key not in library()["sensors"]:
        raise ParseError(f"unknown sensor {sensor_id!r}; choose from {', '.join(sensor_ids())}")
    name, bands = _sensor(key)
    return name, list(bands)


def load_srf_file(path: str | Path, units: str | None = None) -> tuple[str, list[TargetBand]]:
    """Custom SRF: .json ({units, bands:[{name, wavelength, response}]}) or .csv (wavelength_nm, band...)."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json":
        obj = json.loads(text)
        u = normalize_units(units or obj.get("units"))
        if u is None:
            raise ParseError(f"{p}: SRF units missing or unknown; declare 'units' (nm or um)")
        return obj.get("name", p.stem), _bands(obj["bands"], nm_factor(u))
    rows, file_units = _table(text)
    if len(rows) < 3 or not re.match(r"\s*(wavelength|wl|lambda)", rows[0][0], re.I):
        raise ParseError(f"{p}: SRF table needs a wavelength column, a header and >= 2 rows")
    u = normalize_units(units or _column(rows[0][0])[1] or file_units)
    if u is None:
        raise ParseError(f"{p}: SRF units missing or unknown; name the column wavelength_nm or wavelength_um")
    try:
        data = [[float(x) if x.strip() else 0.0 for x in r] for r in rows[1:]]
    except ValueError as e:
        raise ParseError(f"{p}: non-numeric SRF value ({e})") from e
    wl = [r[0] * nm_factor(u) for r in data]
    return p.stem, [
        _band(h.strip(), wl, [r[j] if j < len(r) else 0.0 for r in data]) for j, h in enumerate(rows[0]) if j
    ]

"""Strict metadata readers: ENVI .hdr, .csv, .json and command-line lists.

Readers only transcribe what the file declares. Every interpretation (units, lengths,
ordering) is left to :mod:`banddoctor.checks`.
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

from .model import FAIL, Issue, SourceMeta


class ParseError(ValueError):
    """Raised when a file cannot be read as spectral metadata at all."""


def _key(raw: str) -> str:
    return re.sub(r"[\s_]+", " ", raw.strip().lower())


def _numbers(items: list[str], field: str, issues: list[Issue]) -> list[float]:
    out: list[float] = []
    for i, item in enumerate(items):
        item = item.strip()
        if not item:
            continue
        try:
            out.append(float(item))
        except ValueError:
            issues.append(Issue("NONNUMERIC", FAIL, f"{field}[{i}] = {item!r} is not a number", True))
    return out


# --------------------------------------------------------------------------- ENVI
def parse_envi_header(text: str, origin: str = "<hdr>") -> tuple[SourceMeta, list[Issue]]:
    issues: list[Issue] = []
    body = text.lstrip("\ufeff")
    if not body.lstrip().upper().startswith("ENVI"):
        raise ParseError(f"{origin}: not an ENVI header (first token must be 'ENVI')")
    fields: dict[str, str] = {}
    buf = ""
    depth = 0
    for line in body.splitlines(keepends=True):
        if not buf and ("=" not in line or line.lstrip().startswith(";")):
            continue
        buf += line
        depth = buf.count("{") - buf.count("}")
        if depth > 0:
            continue
        k, _, v = buf.partition("=")
        fields[_key(k)] = v.strip()
        buf, depth = "", 0
    if buf:
        raise ParseError(f"{origin}: unterminated '{{' in field {buf.partition('=')[0].strip()!r}")

    def arr(name: str) -> list[float] | None:
        if name not in fields:
            return None
        v = fields[name].strip()
        if v.startswith("{") and v.endswith("}"):
            v = v[1:-1]
        return _numbers(v.split(","), name, issues)

    bands = None
    if "bands" in fields:
        try:
            bands = int(fields["bands"].strip())
        except ValueError:
            issues.append(Issue("NONNUMERIC", FAIL, f"bands = {fields['bands']!r} is not an integer", True))
    units = fields.get("wavelength units")
    if units is not None:
        units = units.strip().strip("{}").strip()
    meta = SourceMeta(
        wavelength=arr("wavelength"), fwhm=arr("fwhm"), bbl=arr("bbl"),
        units=units, bands=bands, origin=origin,
    )
    return meta, issues


# --------------------------------------------------------------------------- CSV
_WL = {"wavelength", "wavelengths", "wl", "center", "centre", "lambda", "band center"}
_FW = {"fwhm", "bandwidth"}
_BB = {"bbl", "good", "valid", "good band"}
_UNIT_IN_NAME = re.compile(r"^(.*?)[\s_(\[]+([a-z\u00b5\u03bc]+)[)\]]?$")


def _split_name(name: str) -> tuple[str, str | None]:
    k = _key(name)
    if k in _WL | _FW | _BB:
        return k, None
    m = _UNIT_IN_NAME.match(k)
    if m and m.group(1).strip() in _WL | _FW:
        return m.group(1).strip(), m.group(2)
    return k, None


def parse_csv(text: str, origin: str = "<csv>") -> tuple[SourceMeta, list[Issue]]:
    issues: list[Issue] = []
    units: str | None = None
    rows: list[list[str]] = []
    sample = "\n".join(ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#"))
    delim = ";" if sample.count(";") > sample.count(",") else ("\t" if "\t" in sample and "," not in sample else ",")
    for line in text.lstrip("\ufeff").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            m = re.match(r"#\s*(?:wavelength[\s_]*)?units?\s*[:=]\s*(.+)$", s, re.I)
            if m:
                units = m.group(1).strip()
            continue
        rows.extend(csv.reader(io.StringIO(s), delimiter=delim))
    if not rows:
        raise ParseError(f"{origin}: no data rows")
    header = rows[0]
    try:
        float(header[0])
        names = ["wavelength", "fwhm", "bbl"][: len(header)]
        data = rows
    except ValueError:
        names = []
        for h in header:
            k, u = _split_name(h)
            if u and k in _WL:
                units = units or u
            names.append("wavelength" if k in _WL else "fwhm" if k in _FW else "bbl" if k in _BB else k)
        data = rows[1:]
    if "wavelength" not in names:
        raise ParseError(f"{origin}: no wavelength column (header: {header})")
    cols: dict[str, list[str]] = {n: [] for n in names}
    for r in data:
        for j, n in enumerate(names):
            cols[n].append(r[j] if j < len(r) else "")
    def col(n: str) -> list[float] | None:
        if n not in cols:
            return None
        vals = [v for v in cols[n] if v.strip()]
        return _numbers(vals, n, issues)
    wl = col("wavelength")
    return SourceMeta(wavelength=wl, fwhm=col("fwhm"), bbl=col("bbl"), units=units,
                      bands=None, origin=origin), issues


# --------------------------------------------------------------------------- JSON
def parse_json(text: str, origin: str = "<json>") -> tuple[SourceMeta, list[Issue]]:
    issues: list[Issue] = []
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as e:
        raise ParseError(f"{origin}: invalid JSON ({e})") from e
    if not isinstance(obj, dict):
        raise ParseError(f"{origin}: top level must be an object")
    d = {_key(k): v for k, v in obj.items()}

    def arr(*names: str) -> list[float] | None:
        for n in names:
            if n in d and d[n] is not None:
                v = d[n]
                if not isinstance(v, list):
                    raise ParseError(f"{origin}: '{n}' must be a list")
                return _numbers([str(x) for x in v], n, issues)
        return None

    wl = arr("wavelength", "wavelengths")
    if wl is None:
        raise ParseError(f"{origin}: missing 'wavelength'")
    units = next((str(d[k]) for k in ("wavelength units", "units") if d.get(k) is not None), None)
    bands = d.get("bands")
    if bands is not None and not isinstance(bands, int):
        issues.append(Issue("NONNUMERIC", FAIL, f"bands = {bands!r} is not an integer", True))
        bands = None
    return SourceMeta(wavelength=wl, fwhm=arr("fwhm"), bbl=arr("bbl"), units=units, bands=bands,
                      origin=origin), issues


# --------------------------------------------------------------------------- CLI
def parse_list(spec: str) -> list[float]:
    """``"400,410,420"`` or ``"400:2500:10"`` (inclusive stop)."""
    spec = spec.strip()
    if re.fullmatch(r"[-+0-9.eE]+:[-+0-9.eE]+:[-+0-9.eE]+", spec):
        a, b, s = (float(x) for x in spec.split(":"))
        if s <= 0:
            raise ParseError("range step must be positive")
        n = int(round((b - a) / s)) + 1
        return [round(a + i * s, 10) for i in range(n)]
    try:
        return [float(x) for x in spec.split(",") if x.strip()]
    except ValueError as e:
        raise ParseError(f"cannot parse list {spec!r}") from e


def parse_band_spec(spec: str) -> list[int]:
    """1-based band numbers ``"1-5,100"`` -> 0-based indices."""
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        a, _, b = part.partition("-")
        lo, hi = int(a), int(b) if b else int(a)
        if lo < 1 or hi < lo:
            raise ParseError(f"bad band range {part!r}")
        out.extend(range(lo - 1, hi))
    return out


def load_source(path: str | Path) -> tuple[SourceMeta, list[Issue]]:
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    ext = p.suffix.lower()
    if ext == ".hdr":
        return parse_envi_header(text, str(p))
    if ext == ".csv" or ext == ".txt":
        return parse_csv(text, str(p))
    if ext == ".json":
        return parse_json(text, str(p))
    raise ParseError(f"{p}: unsupported extension {ext!r} (use .hdr, .csv or .json)")

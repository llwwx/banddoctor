"""Wavelength unit normalisation. Units are never guessed."""

from __future__ import annotations

_NM = {"nm", "nanometer", "nanometers", "nanometre", "nanometres"}
_UM = {"um", "\u00b5m", "\u03bcm", "micrometer", "micrometers", "micrometre", "micrometres",
       "micron", "microns", "mum"}

#: Plausible optical wavelength range (UV to thermal IR), nm.
PLAUSIBLE_NM = (100.0, 20000.0)


def normalize_units(raw: str | None) -> str | None:
    """Return ``"nm"``, ``"um"`` or ``None`` (missing/unknown)."""
    if raw is None:
        return None
    key = raw.strip().strip("\"'").lower().replace(" ", "")
    if key in _NM:
        return "nm"
    if key in _UM:
        return "um"
    return None


def to_nm_factor(units: str) -> float:
    return 1.0 if units == "nm" else 1000.0

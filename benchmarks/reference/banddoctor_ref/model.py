"""Data model shared by parsers, checks, audit and renderers."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

PASS, WARN, FAIL, INFO = "PASS", "WARN", "FAIL", "INFO"
_RANK = {INFO: 0, PASS: 0, WARN: 1, FAIL: 2}


def worst(*verdicts: str) -> str:
    best = PASS
    for v in verdicts:
        if _RANK[v] > _RANK[best]:
            best = v
    return best


@dataclass
class SourceMeta:
    """Spectral metadata of the source data, exactly as declared (no unit conversion)."""

    wavelength: list[float] | None
    fwhm: list[float] | None = None
    bbl: list[float] | None = None
    units: str | None = None
    bands: int | None = None
    origin: str = "<memory>"
    bad_bands: list[int] = field(default_factory=list)  # 0-based indices flagged by the user


@dataclass
class Issue:
    code: str
    severity: str
    message: str
    blocking: bool = False


@dataclass
class TargetBand:
    name: str
    wavelength: list[float]  # nm, strictly increasing
    response: list[float]


@dataclass
class Gap:
    lo: float
    hi: float
    lost: float  # fraction of the band's response integral inside this gap


@dataclass
class BandResult:
    name: str
    center: float  # equivalent (response-weighted) center of the full SRF, nm
    width: float  # equivalent width = integral / peak, nm
    coverage: float | None  # fraction of response integral inside the valid support
    shift: float | None  # equivalent center of the covered part minus full center, nm
    gaps: list[Gap]
    verdict: str
    reasons: list[str]


@dataclass
class Report:
    origin: str
    sensor: str
    units: str | None
    n_bands: int | None
    n_valid: int
    issues: list[Issue]
    support: list[tuple[float, float]]
    bands: list[BandResult]
    verdict: str
    mode: str  # "fwhm" or "sampling" or "blocked"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["support"] = [list(iv) for iv in self.support]
        d["counts"] = {v: sum(b.verdict == v for b in self.bands) for v in (PASS, WARN, FAIL)}
        return d

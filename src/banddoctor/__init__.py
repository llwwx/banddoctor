"""banddoctor: pre-flight hyperspectral band & SRF coverage auditor."""

__version__ = "0.2.0"

from .core import (  # noqa: E402
    AuditConfig,
    BandResult,
    Gap,
    Issue,
    Report,
    SourceMeta,
    TargetBand,
    audit,
    build_support,
    check_header,
    decide,
    measure,
)
from .readers import (  # noqa: E402
    ParseError,
    load_sensor,
    load_source,
    load_srf_file,
    parse_band_spec,
    parse_csv,
    parse_envi_header,
    parse_json,
    parse_list,
    sensor_ids,
)

__all__ = [
    "AuditConfig",
    "BandResult",
    "Gap",
    "Issue",
    "ParseError",
    "Report",
    "SourceMeta",
    "TargetBand",
    "audit",
    "build_support",
    "check_header",
    "decide",
    "load_sensor",
    "load_source",
    "load_srf_file",
    "measure",
    "parse_band_spec",
    "parse_csv",
    "parse_envi_header",
    "parse_json",
    "parse_list",
    "sensor_ids",
    "__version__",
]

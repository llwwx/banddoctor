"""banddoctor: pre-flight hyperspectral band & SRF coverage auditor."""

__version__ = "0.1.0"

from .audit import AuditConfig, audit  # noqa: E402
from .model import BandResult, Issue, Report, SourceMeta, TargetBand  # noqa: E402
from .parsers import load_source  # noqa: E402
from .srf import load_sensor, load_srf_file  # noqa: E402

__all__ = ["AuditConfig", "BandResult", "Issue", "Report", "SourceMeta", "TargetBand", "audit",
           "load_sensor", "load_source", "load_srf_file", "__version__"]

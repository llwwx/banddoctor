"""Command-line interface. Exit codes: 0 = no FAIL, 1 = FAIL found, 2 = usage/input error."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .audit import AuditConfig, audit
from .model import FAIL, INFO, Issue, SourceMeta
from .parsers import ParseError, load_source, parse_band_spec, parse_list
from .report import render_json, render_text
from .srf import load_sensor, load_srf_file, sensor_ids, sensor_name
from .svg import render_svg

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="banddoctor", description="Pre-flight hyperspectral band & SRF coverage auditor")
    p.add_argument("--version", action="version", version=f"banddoctor {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="audit source metadata against a target sensor")
    a.add_argument("source", nargs="?", help=".hdr, .csv or .json with wavelength metadata")
    g = a.add_mutually_exclusive_group()
    g.add_argument("--sensor", "-s", default=None, help=f"built-in target sensor: {', '.join(sensor_ids())}")
    g.add_argument("--srf", help="custom SRF table (.csv: wavelength_nm,band1,...; or .json)")
    a.add_argument("--srf-units", help="units of the custom SRF wavelength column (nm|um)")
    a.add_argument("--wavelengths", help="source centers instead of a file: '400,410,...' or '400:2500:10'")
    a.add_argument("--fwhm", help="source FWHM list (same syntax)")
    a.add_argument("--bbl", help="source bad band list of 0/1 (same syntax)")
    a.add_argument("--units", help="declare source wavelength units (nm|um); overrides the file")
    a.add_argument("--bad-bands", help="extra bad bands, 1-based: '1-5,100'")
    a.add_argument("--pass-coverage", type=float, default=AuditConfig.pass_coverage)
    a.add_argument("--fail-coverage", type=float, default=AuditConfig.fail_coverage)
    a.add_argument("--json", action="store_true", help="print the JSON report")
    a.add_argument("--svg", type=Path, help="write the SRF overlay diagnostic figure")
    sub.add_parser("sensors", help="list built-in sensors")
    return p


def _source(ns: argparse.Namespace) -> tuple[SourceMeta, list[Issue]]:
    issues: list[Issue] = []
    if ns.source:
        meta, issues = load_source(ns.source)
    elif ns.wavelengths:
        meta = SourceMeta(wavelength=parse_list(ns.wavelengths), origin="<cli>")
    else:
        raise ParseError("give a source file or --wavelengths")
    if ns.wavelengths and ns.source:
        raise ParseError("--wavelengths cannot be combined with a source file")
    if ns.fwhm:
        meta.fwhm = parse_list(ns.fwhm)
    if ns.bbl:
        meta.bbl = parse_list(ns.bbl)
    if ns.units:
        if meta.units and meta.units.strip().lower() != ns.units.strip().lower():
            issues.append(Issue("UNITS_OVERRIDE", INFO, f"file declares {meta.units!r}; --units {ns.units!r} used"))
        meta.units = ns.units
    if ns.bad_bands:
        meta.bad_bands = parse_band_spec(ns.bad_bands)
    return meta, issues


def main(argv: list[str] | None = None) -> int:
    ns = _parser().parse_args(argv)
    if ns.cmd == "sensors":
        for k in sensor_ids():
            name, bands = load_sensor(k)
            print(f"{k:<12} {name:<18} {len(bands)} bands")
        return EXIT_OK
    try:
        meta, issues = _source(ns)
        if ns.srf:
            name, bands = load_srf_file(ns.srf, ns.srf_units)
        else:
            key = ns.sensor or "sentinel2a"
            name, bands = load_sensor(key)
            name = sensor_name(key.lower().replace("-", "").replace("_", ""))
    except (ParseError, OSError, KeyError, ValueError) as e:
        print(f"banddoctor: error: {e}", file=sys.stderr)
        return EXIT_USAGE
    cfg = AuditConfig(pass_coverage=ns.pass_coverage, fail_coverage=ns.fail_coverage)
    rep = audit(meta, name, bands, cfg, issues)
    print(render_json(rep) if ns.json else render_text(rep))
    if ns.svg:
        ns.svg.write_text(render_svg(rep, bands), encoding="utf-8")
    return EXIT_FAIL if rep.verdict == FAIL else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())

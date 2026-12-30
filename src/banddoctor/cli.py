"""Command-line interface. Exit codes: 0 = no FAIL, 1 = FAIL found, 2 = usage/input error."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
import sys
from pathlib import Path

from . import __version__
from .core import FAIL, INFO, AuditConfig, Issue, SourceMeta, audit
from .readers import ParseError, load_sensor, load_source, load_srf_file, parse_band_spec, parse_list, sensor_ids
from .render import render_json, render_svg, render_text

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="banddoctor", description="Pre-flight hyperspectral band & SRF coverage auditor")
    p.add_argument("--version", action="version", version=f"banddoctor {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="audit source metadata against a target sensor")
    a.add_argument("source", nargs="?", help=".hdr, .csv or .json with wavelength metadata")
    g = a.add_mutually_exclusive_group()
    g.add_argument("--sensor", "-s", default="sentinel2a", help=f"built-in target: {', '.join(sensor_ids())}")
    g.add_argument("--srf", help="custom SRF table (.csv: wavelength_nm,band1,...; or .json)")
    a.add_argument("--srf-units", help="units of the custom SRF wavelength column (nm|um)")
    for flag, what in (("--wavelengths", "source centers"), ("--fwhm", "source FWHM"), ("--bbl", "bad band list 0/1")):
        a.add_argument(flag, help=f"{what}: '400,410,...' or '400:2500:10'")
    a.add_argument("--units", help="declare source wavelength units (nm|um); overrides the file")
    a.add_argument("--bad-bands", help="extra bad bands, 1-based: '1-5,100'")
    a.add_argument("--show-impact", action="store_true", help="compare --bad-bands with the original source mask")
    a.add_argument("--pass-coverage", type=float, default=AuditConfig.pass_coverage)
    a.add_argument("--fail-coverage", type=float, default=AuditConfig.fail_coverage)
    a.add_argument("--json", action="store_true", help="print the JSON report")
    a.add_argument("--svg", type=Path, help="write the SRF overlay diagnostic figure")
    sub.add_parser("sensors", help="list built-in sensors")
    return p


def _source(ns: argparse.Namespace) -> tuple[SourceMeta, list[Issue]]:
    if ns.source and ns.wavelengths:
        raise ParseError("--wavelengths cannot be combined with a source file")
    if not (ns.source or ns.wavelengths):
        raise ParseError("give a source file or --wavelengths")
    meta, issues = load_source(ns.source) if ns.source else (SourceMeta(parse_list(ns.wavelengths), origin="<cli>"), [])
    meta.fwhm = parse_list(ns.fwhm) if ns.fwhm else meta.fwhm
    meta.bbl = parse_list(ns.bbl) if ns.bbl else meta.bbl
    if ns.units:
        if meta.units and meta.units.strip().lower() != ns.units.strip().lower():
            issues.append(Issue("UNITS_OVERRIDE", INFO, f"file declares {meta.units!r}; --units {ns.units!r} used"))
        meta.units = ns.units
    if ns.bad_bands is not None:
        meta.bad_bands = parse_band_spec(ns.bad_bands, size=len(meta.wavelength or []))
    if ns.show_impact and not meta.bad_bands:
        raise ParseError("--show-impact requires --bad-bands")
    return meta, issues


def main(argv: list[str] | None = None) -> int:
    ns = _parser().parse_args(argv)
    if ns.cmd == "sensors":
        for k in sensor_ids():
            name, bands = load_sensor(k)
            print(f"{k:<12} {name:<18} {len(bands)} bands")
        return EXIT_OK
    try:
        if not 0 <= ns.fail_coverage <= ns.pass_coverage <= 1:
            raise ValueError("coverage thresholds must satisfy 0 <= fail <= pass <= 1")
        if ns.svg and ns.svg.exists():
            for original in (ns.source, ns.srf):
                if original and ns.svg.samefile(original):
                    raise ValueError("SVG output would overwrite an input file")
        meta, issues = _source(ns)
        name, bands = load_srf_file(ns.srf, ns.srf_units) if ns.srf else load_sensor(ns.sensor)
    except (ParseError, OSError, KeyError, ValueError) as e:
        print(f"banddoctor: error: {e}", file=sys.stderr)
        return EXIT_USAGE
    cfg = AuditConfig(ns.pass_coverage, ns.fail_coverage)
    rep = audit(meta, name, bands, cfg, issues)
    if ns.svg:
        try:
            ns.svg.write_text(render_svg(rep, bands), encoding="utf-8")
        except OSError as e:
            print(f"banddoctor: error: cannot write SVG: {e}", file=sys.stderr)
            return EXIT_USAGE
    if ns.show_impact:
        from .impact import compare, render_impact

        original = audit(replace(meta, bad_bands=[]), name, bands, cfg, issues)
        impact = compare(original, rep)
        if ns.json:
            print(json.dumps({**rep.to_dict(), "mask_impact": impact}, indent=2, ensure_ascii=False))
        else:
            print(render_text(rep))
            print(render_impact(impact))
    else:
        print(render_json(rep) if ns.json else render_text(rep))
    return EXIT_FAIL if rep.verdict == FAIL else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
